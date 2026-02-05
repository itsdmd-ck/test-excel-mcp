"""Configuration module for Excel Chatbot.

This module provides configuration settings for AWS Bedrock, MCP server,
and other application settings. Sensitive values are loaded from environment
variables.
"""

import os
from dataclasses import dataclass
from typing import Optional
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


@dataclass
class BedrockConfig:
    """Configuration for AWS Bedrock service."""
    region: str = "us-east-1"
    model_id: str = "anthropic.claude-sonnet-4-5-20241022-v2:0"
    
    @classmethod
    def from_env(cls) -> "BedrockConfig":
        """Create config from environment variables."""
        return cls(
            region=os.getenv("AWS_REGION", "us-east-1"),
            model_id=os.getenv("BEDROCK_MODEL_ID", "anthropic.claude-sonnet-4-5-20241022-v2:0")
        )


@dataclass
class MCPConfig:
    """Configuration for MCP server connection."""
    server_command: str = "npx"
    server_args: tuple = ("-y", "excel-mcp-server")
    
    @classmethod
    def from_env(cls) -> "MCPConfig":
        """Create config from environment variables."""
        command = os.getenv("MCP_SERVER_COMMAND", "npx")
        args_str = os.getenv("MCP_SERVER_ARGS", "-y,excel-mcp-server")
        args = tuple(args_str.split(","))
        return cls(server_command=command, server_args=args)


@dataclass
class AppConfig:
    """Main application configuration."""
    bedrock: BedrockConfig
    mcp: MCPConfig
    max_retries: int = 3
    retry_delay: float = 1.0
    
    @classmethod
    def from_env(cls) -> "AppConfig":
        """Create full config from environment variables."""
        return cls(
            bedrock=BedrockConfig.from_env(),
            mcp=MCPConfig.from_env(),
            max_retries=int(os.getenv("MAX_RETRIES", "3")),
            retry_delay=float(os.getenv("RETRY_DELAY", "1.0"))
        )


# Default configuration instance
def get_config() -> AppConfig:
    """Get the application configuration."""
    return AppConfig.from_env()
