"""Bedrock client module for AWS Bedrock API interactions.

This module provides a client for communicating with Claude Sonnet 4.5
via AWS Bedrock, including error handling and retry logic.
"""

import json
import time
import random
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import boto3
from botocore.exceptions import ClientError, BotoCoreError

from src.config import BedrockConfig, get_config

logger = logging.getLogger(__name__)


@dataclass
class Message:
    """Represents a message in the conversation."""
    role: str  # "user" or "assistant"
    content: str


@dataclass
class Tool:
    """Represents a tool definition for the model."""
    name: str
    description: str
    input_schema: Dict[str, Any]


@dataclass
class ToolUse:
    """Represents a tool use request from the model."""
    id: str
    name: str
    input: Dict[str, Any]


@dataclass
class ModelResponse:
    """Response from the Bedrock model."""
    content: str
    tool_uses: Optional[List[ToolUse]] = None
    stop_reason: Optional[str] = None
    usage: Optional[Dict[str, int]] = None


class BedrockError(Exception):
    """Base exception for Bedrock client errors."""
    pass


class BedrockRateLimitError(BedrockError):
    """Raised when rate limited by Bedrock API."""
    pass


class BedrockServiceError(BedrockError):
    """Raised when Bedrock service is unavailable."""
    pass


class BedrockClient:
    """Client for AWS Bedrock API interactions with Claude and Nova models."""
    
    def __init__(
        self,
        region: Optional[str] = None,
        model_id: Optional[str] = None,
        max_retries: Optional[int] = None,
        retry_delay: Optional[float] = None
    ):
        """Initialize the Bedrock client.
        
        Args:
            region: AWS region for Bedrock. Defaults to config value.
            model_id: Model ID to use. Defaults to config value.
            max_retries: Maximum number of retry attempts. Defaults to config value.
            retry_delay: Base delay between retries in seconds. Defaults to config value.
        """
        config = get_config()
        self.region = region or config.bedrock.region
        self.model_id = model_id or config.bedrock.model_id
        self.max_retries = max_retries if max_retries is not None else config.max_retries
        self.retry_delay = retry_delay if retry_delay is not None else config.retry_delay
        
        logger.info(f"Initializing Bedrock client with region={self.region}, model={self.model_id}")
        self._client = None
    
    def _is_nova_model(self) -> bool:
        """Check if the current model is an Amazon Nova model."""
        return "nova" in self.model_id.lower() or "amazon" in self.model_id.lower()
    
    def _is_claude_model(self) -> bool:
        """Check if the current model is a Claude/Anthropic model."""
        return "anthropic" in self.model_id.lower() or "claude" in self.model_id.lower()
    
    @property
    def client(self):
        """Lazy initialization of Bedrock runtime client."""
        if self._client is None:
            try:
                logger.info(f"Creating boto3 bedrock-runtime client for region {self.region}")
                self._client = boto3.client(
                    "bedrock-runtime",
                    region_name=self.region
                )
                logger.info("Bedrock runtime client created successfully")
            except Exception as e:
                logger.error(f"Failed to create Bedrock client: {str(e)}", exc_info=True)
                raise BedrockError(f"Failed to initialize Bedrock client: {str(e)}")
        return self._client
    
    def _calculate_backoff(self, attempt: int) -> float:
        """Calculate exponential backoff with jitter.
        
        Args:
            attempt: Current retry attempt number (0-indexed).
            
        Returns:
            Delay in seconds before next retry.
        """
        # Exponential backoff: delay * 2^attempt
        base_delay = self.retry_delay * (2 ** attempt)
        # Add jitter: random value between 0 and base_delay
        jitter = random.uniform(0, base_delay)
        return base_delay + jitter
    
    def _build_request_body(
        self,
        messages: List[Message],
        tools: Optional[List[Tool]] = None,
        max_tokens: int = 4096,
        temperature: float = 0.0
    ) -> Dict[str, Any]:
        """Build the request body for the Bedrock API.
        
        Supports both Claude/Anthropic and Amazon Nova models.
        
        Args:
            messages: List of conversation messages.
            tools: Optional list of tools available to the model.
            max_tokens: Maximum tokens in response.
            temperature: Sampling temperature.
            
        Returns:
            Request body dictionary.
        """
        if self._is_nova_model():
            return self._build_nova_request_body(messages, tools, max_tokens, temperature)
        else:
            return self._build_claude_request_body(messages, tools, max_tokens, temperature)
    
    def _build_claude_request_body(
        self,
        messages: List[Message],
        tools: Optional[List[Tool]] = None,
        max_tokens: int = 4096,
        temperature: float = 0.0
    ) -> Dict[str, Any]:
        """Build request body for Claude/Anthropic models."""
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [
                {"role": msg.role, "content": msg.content}
                for msg in messages
            ]
        }
        
        if tools:
            body["tools"] = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.input_schema
                }
                for tool in tools
            ]
        
        return body
    
    def _build_nova_request_body(
        self,
        messages: List[Message],
        tools: Optional[List[Tool]] = None,
        max_tokens: int = 4096,
        temperature: float = 0.0
    ) -> Dict[str, Any]:
        """Build request body for Amazon Nova models."""
        # Nova uses a different format
        body = {
            "inferenceConfig": {
                "maxTokens": max_tokens,
                "temperature": temperature
            },
            "messages": [
                {
                    "role": msg.role,
                    "content": [{"text": msg.content}]
                }
                for msg in messages
            ]
        }
        
        if tools:
            body["toolConfig"] = {
                "tools": [
                    {
                        "toolSpec": {
                            "name": tool.name,
                            "description": tool.description,
                            "inputSchema": {
                                "json": tool.input_schema
                            }
                        }
                    }
                    for tool in tools
                ]
            }
        
        return body
    
    def _parse_response(self, response_body: Dict[str, Any]) -> ModelResponse:
        """Parse the response from Bedrock API.
        
        Supports both Claude/Anthropic and Amazon Nova response formats.
        
        Args:
            response_body: Raw response body from API.
            
        Returns:
            Parsed ModelResponse object.
        """
        if self._is_nova_model():
            return self._parse_nova_response(response_body)
        else:
            return self._parse_claude_response(response_body)
    
    def _parse_claude_response(self, response_body: Dict[str, Any]) -> ModelResponse:
        """Parse response from Claude/Anthropic models."""
        content_blocks = response_body.get("content", [])
        text_content = ""
        tool_uses = []
        
        for block in content_blocks:
            if block.get("type") == "text":
                text_content += block.get("text", "")
            elif block.get("type") == "tool_use":
                tool_uses.append(ToolUse(
                    id=block.get("id", ""),
                    name=block.get("name", ""),
                    input=block.get("input", {})
                ))
        
        return ModelResponse(
            content=text_content,
            tool_uses=tool_uses if tool_uses else None,
            stop_reason=response_body.get("stop_reason"),
            usage=response_body.get("usage")
        )
    
    def _parse_nova_response(self, response_body: Dict[str, Any]) -> ModelResponse:
        """Parse response from Amazon Nova models."""
        output = response_body.get("output", {})
        message = output.get("message", {})
        content_blocks = message.get("content", [])
        
        text_content = ""
        tool_uses = []
        
        for block in content_blocks:
            if "text" in block:
                text_content += block.get("text", "")
            elif "toolUse" in block:
                tool_use = block["toolUse"]
                tool_uses.append(ToolUse(
                    id=tool_use.get("toolUseId", ""),
                    name=tool_use.get("name", ""),
                    input=tool_use.get("input", {})
                ))
        
        return ModelResponse(
            content=text_content,
            tool_uses=tool_uses if tool_uses else None,
            stop_reason=response_body.get("stopReason"),
            usage=response_body.get("usage")
        )
    
    def _handle_error(self, error: ClientError, attempt: int) -> None:
        """Handle API errors and determine if retry is appropriate.
        
        Args:
            error: The ClientError from boto3.
            attempt: Current retry attempt number.
            
        Raises:
            BedrockRateLimitError: If rate limited and retries exhausted.
            BedrockServiceError: If service unavailable and retries exhausted.
            BedrockError: For other API errors.
        """
        error_code = error.response.get("Error", {}).get("Code", "")
        error_message = error.response.get("Error", {}).get("Message", str(error))
        
        # Rate limiting - can retry
        if error_code in ("ThrottlingException", "TooManyRequestsException") or \
           error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 429:
            if attempt >= self.max_retries:
                raise BedrockRateLimitError(
                    f"Rate limited after {self.max_retries} retries: {error_message}"
                )
            return  # Will retry
        
        # Service unavailable - can retry
        if error_code in ("ServiceUnavailableException", "InternalServerException") or \
           error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") in (500, 502, 503, 504):
            if attempt >= self.max_retries:
                raise BedrockServiceError(
                    f"Service unavailable after {self.max_retries} retries: {error_message}"
                )
            return  # Will retry
        
        # Other errors - don't retry
        raise BedrockError(f"Bedrock API error: {error_code} - {error_message}")
    
    def invoke_model(
        self,
        messages: List[Message],
        tools: Optional[List[Tool]] = None,
        max_tokens: int = 4096,
        temperature: float = 0.0
    ) -> ModelResponse:
        """Send messages to the model and return response.
        
        Supports both Claude/Anthropic and Amazon Nova models.
        
        Args:
            messages: List of conversation messages.
            tools: Optional list of tools available to the model.
            max_tokens: Maximum tokens in response. Defaults to 4096.
            temperature: Sampling temperature. Defaults to 0.0.
            
        Returns:
            ModelResponse containing the model's response.
            
        Raises:
            BedrockRateLimitError: If rate limited after all retries.
            BedrockServiceError: If service unavailable after all retries.
            BedrockError: For other API errors.
        """
        model_type = "Nova" if self._is_nova_model() else "Claude"
        logger.info(f"Invoking Bedrock model {self.model_id} ({model_type}) with {len(messages)} messages")
        logger.debug(f"Tools provided: {[t.name for t in tools] if tools else 'None'}")
        
        request_body = self._build_request_body(messages, tools, max_tokens, temperature)
        logger.debug(f"Request body keys: {list(request_body.keys())}")
        
        for attempt in range(self.max_retries + 1):
            try:
                logger.debug(f"Attempt {attempt + 1}/{self.max_retries + 1}")
                response = self.client.invoke_model(
                    modelId=self.model_id,
                    contentType="application/json",
                    accept="application/json",
                    body=json.dumps(request_body)
                )
                
                response_body = json.loads(response["body"].read())
                stop_reason = response_body.get("stopReason") or response_body.get("stop_reason")
                logger.info(f"Bedrock response received. Stop reason: {stop_reason}")
                logger.debug(f"Usage: {response_body.get('usage')}")
                
                return self._parse_response(response_body)
                
            except ClientError as e:
                logger.warning(f"ClientError on attempt {attempt + 1}: {str(e)}")
                self._handle_error(e, attempt)
                # If we get here, we should retry
                if attempt < self.max_retries:
                    delay = self._calculate_backoff(attempt)
                    logger.info(f"Retrying after {delay:.2f} seconds...")
                    time.sleep(delay)
                    
            except BotoCoreError as e:
                logger.warning(f"BotoCoreError on attempt {attempt + 1}: {str(e)}")
                # BotoCoreError covers connection issues, etc.
                if attempt >= self.max_retries:
                    logger.error(f"Connection error after {self.max_retries} retries", exc_info=True)
                    raise BedrockError(f"Connection error after {self.max_retries} retries: {str(e)}")
                delay = self._calculate_backoff(attempt)
                logger.info(f"Retrying after {delay:.2f} seconds...")
                time.sleep(delay)
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse Bedrock response: {str(e)}", exc_info=True)
                raise BedrockError(f"Failed to parse response: {str(e)}")
        
        # Should not reach here, but just in case
        logger.error("Exhausted all retries unexpectedly")
        raise BedrockError("Unexpected error: exhausted all retries")


def get_user_friendly_error(error: BedrockError) -> str:
    """Convert a BedrockError to a user-friendly message.
    
    Args:
        error: The BedrockError to convert.
        
    Returns:
        A user-friendly error message string.
    """
    if isinstance(error, BedrockRateLimitError):
        return "The AI service is currently busy. Please try again in a moment."
    elif isinstance(error, BedrockServiceError):
        return "The AI service is temporarily unavailable. Please try again later."
    else:
        return "An error occurred while processing your request. Please try again."
