"""
Data models for the Excel chatbot application.

This module defines the core data structures used throughout the application
for representing chat messages, agent state, Excel data, and query results.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional, TypedDict


@dataclass
class ChatMessage:
    """Represents a single message in the chat conversation.
    
    Attributes:
        role: The sender of the message - either 'user' or 'assistant'
        content: The text content of the message
        timestamp: When the message was created
    """
    role: Literal["user", "assistant"]
    content: str
    timestamp: datetime = field(default_factory=datetime.now)
    
    def __post_init__(self):
        """Validate message fields after initialization."""
        if self.role not in ("user", "assistant"):
            raise ValueError(f"Invalid role: {self.role}. Must be 'user' or 'assistant'")
        if not self.content or not self.content.strip():
            raise ValueError("Message content cannot be empty")


@dataclass
class SheetData:
    """Represents data from a single Excel sheet.
    
    Attributes:
        name: The name of the sheet
        columns: List of column names in the sheet
        row_count: Number of data rows in the sheet
        data: List of dictionaries, each representing a row with column:value pairs
    """
    name: str
    columns: List[str]
    row_count: int
    data: List[Dict[str, Any]]
    
    def __post_init__(self):
        """Validate sheet data after initialization."""
        if not self.name or not self.name.strip():
            raise ValueError("Sheet name cannot be empty")
        if self.row_count < 0:
            raise ValueError("Row count cannot be negative")
        if self.row_count != len(self.data):
            raise ValueError(f"Row count ({self.row_count}) does not match data length ({len(self.data)})")


@dataclass
class ExcelData:
    """Represents data from an entire Excel workbook.
    
    Attributes:
        file_path: Path to the Excel file
        sheets: Dictionary mapping sheet names to SheetData objects
    """
    file_path: str
    sheets: Dict[str, SheetData]
    
    def __post_init__(self):
        """Validate Excel data after initialization."""
        if not self.file_path or not self.file_path.strip():
            raise ValueError("File path cannot be empty")


class AgentState(TypedDict, total=False):
    """State maintained by the LangGraph agent across conversation turns.
    
    Attributes:
        messages: List of chat messages in the conversation
        current_file: Path to the currently loaded Excel file
        excel_context: Loaded Excel data for the current file
    """
    messages: List[ChatMessage]
    current_file: Optional[str]
    excel_context: Optional[ExcelData]


@dataclass
class ToolCall:
    """Represents a tool call made by the agent.
    
    Attributes:
        name: Name of the tool being called
        arguments: Dictionary of arguments passed to the tool
    """
    name: str
    arguments: Dict[str, Any]


@dataclass
class AgentResponse:
    """Response from the LangGraph agent.
    
    Attributes:
        content: The text response content
        tool_calls: Optional list of tool calls made during processing
        error: Optional error message if something went wrong
    """
    content: str
    tool_calls: Optional[List[ToolCall]] = None
    error: Optional[str] = None


@dataclass
class ConfigurationResult:
    """Result of a configuration lookup query.
    
    Attributes:
        config_id: The configuration ID that was queried
        sheet_name: Name of the sheet where the configuration was found
        components: List of component names for this configuration
        found: Whether the configuration was found in the data
    """
    config_id: str
    sheet_name: str
    components: List[str]
    found: bool
    
    def __post_init__(self):
        """Validate configuration result after initialization."""
        if not self.config_id or not self.config_id.strip():
            raise ValueError("Configuration ID cannot be empty")
        if self.found and not self.sheet_name:
            raise ValueError("Sheet name is required when configuration is found")
