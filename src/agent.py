"""LangGraph agent module for Excel chatbot.

This module provides the core conversational agent built with LangGraph
that orchestrates tool calls to the MCP server and generates responses
using AWS Bedrock.
"""

import os
import logging
from typing import Any, Dict, List, Literal, Optional, Annotated
from operator import add

from langgraph.graph import StateGraph, END
from langgraph.graph.state import CompiledStateGraph

from src.bedrock_client import (
    BedrockClient,
    BedrockError,
    Message,
    Tool,
    get_user_friendly_error as get_bedrock_error,
)
from src.mcp_client import (
    MCPError,
    SyncMCPClient,
    ExcelData,
    get_user_friendly_error as get_mcp_error,
)
from src.excel_query import (
    find_configuration,
    compare_configurations,
    format_configuration_response,
    format_comparison_response,
)
from src.models import (
    AgentResponse,
    ChatMessage,
    ConfigurationResult,
    ToolCall,
)

logger = logging.getLogger(__name__)


class GraphState(dict):
    """State maintained by the LangGraph agent across conversation turns.
    
    Attributes:
        messages: List of chat messages in the conversation
        current_file: Path to the currently loaded Excel file
        excel_data: Loaded Excel data for the current file
        pending_response: Response being built by the agent
        error: Any error that occurred during processing
    """
    messages: List[Dict[str, str]]
    current_file: Optional[str]
    excel_data: Optional[ExcelData]
    pending_response: Optional[str]
    error: Optional[str]


# System prompt for the Excel chatbot
SYSTEM_PROMPT = """You are an Excel configuration assistant. You help users query machine configuration data stored in Excel files.

## Excel File Structure
The Excel files follow this structure:
- Each SHEET represents a different machine type (e.g., "Probe_MiSTAR555", "Probe_AV500")
- Each COLUMN (after the first few identifier columns) represents a specific configuration variant (e.g., "PH10MQ SP25M", "PH20 TP20")
- Each ROW represents a component/part with its ID and description
- CELL VALUES indicate whether a component is required for that configuration:
  - A non-empty value (like "X", "1", "Yes", or any text) means the component IS required
  - An empty cell means the component is NOT required for that configuration

## IMPORTANT: Multi-Step Workflow for Finding Configurations
When a user asks about a configuration for a specific machine (like "MiSTAR 555 with PH10MQ SP25M"):

**Step 1: Search for the correct sheet**
- Use the `search_sheets` tool with the machine name pattern (e.g., "MiSTAR555")
- This will return a list of matching sheet names

**Step 2: Select the best matching sheet**
- Review the returned sheet names
- Select the one that best matches the user's request

**Step 3: Find the configuration**
- Use `find_configuration` with BOTH:
  - config_id: the configuration name (e.g., "PH10MQ SP25M")
  - sheet_name: the exact sheet name from Step 2 (e.g., "Probe_MiSTAR555")

This ensures you search in the correct sheet for the machine the user specified.

## Tools Available
- search_sheets: Search for sheets matching a machine name pattern. USE THIS FIRST when user mentions a machine.
- find_configuration: Look up a configuration in a specific sheet and return its required components
- compare_configurations: Compare two configurations and show differences
- list_sheets: List all sheets (machines) in the file
- list_configurations: List available configurations in a sheet
- load_excel_file: Load an Excel file (usually already done via upload)

Always be helpful and provide clear, formatted responses with component IDs and descriptions."""


def _get_tools() -> List[Tool]:
    """Get the list of tools available to the agent."""
    return [
        Tool(
            name="load_excel_file",
            description="Load an Excel file for querying. Must be called before querying configurations.",
            input_schema={
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "Path to the Excel file to load"
                    }
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="find_configuration",
            description="Find a configuration by ID and return its components. The Excel file must be loaded first. You can optionally specify a sheet name to search in a specific sheet (machine type).",
            input_schema={
                "type": "object",
                "properties": {
                    "config_id": {
                        "type": "string",
                        "description": "The configuration ID to look up (e.g., 'PH10MQ SP25M')"
                    },
                    "sheet_name": {
                        "type": "string",
                        "description": "Optional: The sheet name (machine type) to search in (e.g., 'MiSTAR555', 'Probe_MiSTAR555'). If not provided, searches all sheets."
                    }
                },
                "required": ["config_id"]
            }
        ),
        Tool(
            name="compare_configurations",
            description="Compare two configurations and show their differences. The Excel file must be loaded first.",
            input_schema={
                "type": "object",
                "properties": {
                    "config_id_1": {
                        "type": "string",
                        "description": "First configuration ID to compare"
                    },
                    "config_id_2": {
                        "type": "string",
                        "description": "Second configuration ID to compare"
                    }
                },
                "required": ["config_id_1", "config_id_2"]
            }
        ),
        Tool(
            name="list_sheets",
            description="List all sheets in the currently loaded Excel file.",
            input_schema={
                "type": "object",
                "properties": {},
                "required": []
            }
        ),
        Tool(
            name="search_sheets",
            description="Search for sheets matching a pattern (e.g., machine name). Returns a list of matching sheet names. Use this FIRST when the user mentions a machine name to find the correct sheet, then use find_configuration with the selected sheet name.",
            input_schema={
                "type": "object",
                "properties": {
                    "pattern": {
                        "type": "string",
                        "description": "The pattern to search for in sheet names (e.g., 'MiSTAR555', 'AV500')"
                    }
                },
                "required": ["pattern"]
            }
        ),
        Tool(
            name="list_configurations",
            description="List all available configurations (column names) in a specific sheet or all sheets. Use this to see what configurations are available before querying.",
            input_schema={
                "type": "object",
                "properties": {
                    "sheet_name": {
                        "type": "string",
                        "description": "Optional: specific sheet name to list configurations from. If not provided, lists from all sheets."
                    }
                },
                "required": []
            }
        )
    ]


class ExcelChatAgent:
    """LangGraph-based conversational agent for Excel queries.
    
    This agent orchestrates:
    - User message processing
    - Tool calls to MCP server for Excel operations
    - Response generation using AWS Bedrock
    
    Requirements: 1.1, 3.1, 4.1, 5.1, 5.3, 6.1
    """
    
    def __init__(
        self,
        bedrock_client: Optional[BedrockClient] = None,
        mcp_client: Optional[SyncMCPClient] = None
    ):
        """Initialize the Excel chat agent.
        
        Args:
            bedrock_client: Client for AWS Bedrock. Created if not provided.
            mcp_client: Client for MCP server. Created if not provided.
        """
        logger.info("Initializing ExcelChatAgent")
        try:
            self.bedrock = bedrock_client or BedrockClient()
            logger.info("Bedrock client initialized")
        except Exception as e:
            logger.error(f"Failed to initialize Bedrock client: {str(e)}", exc_info=True)
            raise
        
        try:
            self.mcp = mcp_client or SyncMCPClient()
            logger.info("MCP client initialized")
        except Exception as e:
            logger.error(f"Failed to initialize MCP client: {str(e)}", exc_info=True)
            raise
        
        self._graph: Optional[CompiledStateGraph] = None
        self._tools = _get_tools()
        logger.info(f"Agent initialized with {len(self._tools)} tools")
    
    @property
    def graph(self) -> CompiledStateGraph:
        """Get the compiled LangGraph state graph, building if needed."""
        if self._graph is None:
            self._graph = self.build_graph()
        return self._graph
    
    def build_graph(self) -> CompiledStateGraph:
        """Build and compile the LangGraph state graph.
        
        The graph has the following nodes:
        - process_input: Analyze user input and decide on action
        - execute_tool: Execute tool calls from the model
        - generate_response: Generate final response
        
        Returns:
            Compiled state graph ready for invocation.
        """
        workflow = StateGraph(dict)
        
        # Add nodes
        workflow.add_node("process_input", self._process_input)
        workflow.add_node("execute_tool", self._execute_tool)
        workflow.add_node("generate_response", self._generate_response)
        
        # Set entry point
        workflow.set_entry_point("process_input")
        
        # Add conditional edges
        workflow.add_conditional_edges(
            "process_input",
            self._should_execute_tool,
            {
                "execute_tool": "execute_tool",
                "generate_response": "generate_response",
                "end": END
            }
        )
        
        workflow.add_conditional_edges(
            "execute_tool",
            self._after_tool_execution,
            {
                "process_input": "process_input",
                "generate_response": "generate_response",
                "end": END
            }
        )
        
        workflow.add_edge("generate_response", END)
        
        return workflow.compile()

    
    def _process_input(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Process user input and decide on action.
        
        Sends the conversation to Bedrock to determine if tools should be called
        or if a direct response should be generated.
        
        Args:
            state: Current graph state.
            
        Returns:
            Updated state with model response or tool calls.
        """
        logger.info("Processing input in agent")
        messages = state.get("messages", [])
        excel_data = state.get("excel_data")
        current_file = state.get("current_file")
        tool_results = state.get("tool_results", [])
        
        logger.info(f"Processing {len(messages)} messages, file: {current_file}, data loaded: {excel_data is not None}")
        
        # Build context for the model
        context_parts = [SYSTEM_PROMPT]
        
        if current_file:
            context_parts.append(f"\nCurrently loaded file: {current_file}")
            
        if excel_data:
            # Add Excel context to help the model understand available data
            context_parts.append("\nThe Excel file is loaded and ready to query. Available sheets:")
            sheet_info = []
            for sheet_name, sheet in excel_data.sheets.items():
                cols = ", ".join(sheet.columns[:10])
                if len(sheet.columns) > 10:
                    cols += f"... ({len(sheet.columns)} total)"
                sheet_info.append(f"  - {sheet_name}: {sheet.row_count} rows, columns: {cols}")
            
            if sheet_info:
                context_parts.extend(sheet_info)
            
            context_parts.append("\nYou can use search_sheets to find the right sheet, then find_configuration to get components.")
        else:
            context_parts.append("\nNo Excel file is currently loaded. Ask the user to provide a file path or upload a file.")
        
        # If we have tool results from a previous step, add them to context
        if tool_results:
            context_parts.append("\n## Previous Tool Results:")
            for tr in tool_results:
                tool_name = tr.get("name", "unknown")
                result = tr.get("result", "")
                context_parts.append(f"\n### {tool_name} result:\n{result}")
            context_parts.append("\n\nBased on these results, decide what to do next. If search_sheets returned sheet names, select the best match and call find_configuration with that sheet_name.")
        
        system_context = "\n".join(context_parts)
        
        # Convert messages to Bedrock format, ensuring first message is from user
        bedrock_messages = []
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            
            # Skip empty messages
            if not content.strip():
                continue
                
            bedrock_messages.append(Message(role=role, content=content))
        
        # Nova requires first message to be from "user"
        # Filter out any leading assistant messages
        while bedrock_messages and bedrock_messages[0].role == "assistant":
            logger.info("Removing leading assistant message for Nova compatibility")
            bedrock_messages.pop(0)
        
        # If no user messages, we can't proceed
        if not bedrock_messages:
            logger.warning("No user messages to process")
            return {
                **state,
                "pending_response": "I didn't receive a message to process.",
                "tool_calls": None
            }
        
        # Prepend system context to first user message
        first_msg = bedrock_messages[0]
        bedrock_messages[0] = Message(
            role=first_msg.role,
            content=f"{system_context}\n\n{first_msg.content}"
        )
        
        logger.info(f"Sending {len(bedrock_messages)} messages to Bedrock (first role: {bedrock_messages[0].role})")
        
        try:
            logger.info("Invoking Bedrock model")
            response = self.bedrock.invoke_model(
                messages=bedrock_messages,
                tools=self._tools
            )
            
            logger.info(f"Bedrock response received. Tool uses: {len(response.tool_uses) if response.tool_uses else 0}")
            
            # Check if model wants to use tools
            if response.tool_uses:
                logger.info(f"Model requested {len(response.tool_uses)} tool calls: {[tu.name for tu in response.tool_uses]}")
                return {
                    **state,
                    "tool_calls": [
                        {"name": tu.name, "id": tu.id, "input": tu.input}
                        for tu in response.tool_uses
                    ],
                    "pending_response": response.content
                }
            else:
                logger.info("Model provided direct response without tool calls")
                return {
                    **state,
                    "pending_response": response.content,
                    "tool_calls": None
                }
                
        except BedrockError as e:
            error_msg = get_bedrock_error(e)
            logger.error(f"Bedrock error: {error_msg}", exc_info=True)
            return {
                **state,
                "error": error_msg,
                "pending_response": None,
                "tool_calls": None
            }

    
    def _execute_tool(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Execute tool calls from the model.
        
        Handles:
        - load_excel_file: Load Excel data via MCP
        - find_configuration: Look up config in loaded data
        - compare_configurations: Compare two configs
        - list_sheets: List sheets in loaded file
        
        Args:
            state: Current graph state with tool_calls.
            
        Returns:
            Updated state with tool results.
        """
        tool_calls = state.get("tool_calls", [])
        excel_data = state.get("excel_data")
        current_file = state.get("current_file")
        tool_results = []
        
        for tool_call in tool_calls:
            tool_name = tool_call.get("name")
            tool_input = tool_call.get("input", {})
            tool_id = tool_call.get("id")
            
            try:
                if tool_name == "load_excel_file":
                    result, excel_data, current_file = self._handle_load_file(
                        tool_input.get("file_path", "")
                    )
                    
                elif tool_name == "find_configuration":
                    result = self._handle_find_config(
                        excel_data,
                        tool_input.get("config_id", ""),
                        tool_input.get("sheet_name", "")
                    )
                    
                elif tool_name == "compare_configurations":
                    result = self._handle_compare_configs(
                        excel_data,
                        tool_input.get("config_id_1", ""),
                        tool_input.get("config_id_2", "")
                    )
                    
                elif tool_name == "list_sheets":
                    result = self._handle_list_sheets(excel_data)
                    
                elif tool_name == "search_sheets":
                    result = self._handle_search_sheets(
                        excel_data,
                        tool_input.get("pattern", "")
                    )
                    
                elif tool_name == "list_configurations":
                    result = self._handle_list_configurations(
                        excel_data,
                        tool_input.get("sheet_name", "")
                    )
                    
                else:
                    result = f"Unknown tool: {tool_name}"
                    
                tool_results.append({
                    "tool_id": tool_id,
                    "name": tool_name,
                    "result": result
                })
                
            except MCPError as e:
                error_msg = get_mcp_error(e)
                tool_results.append({
                    "tool_id": tool_id,
                    "name": tool_name,
                    "result": f"Error: {error_msg}"
                })
        
        return {
            **state,
            "excel_data": excel_data,
            "current_file": current_file,
            "tool_results": tool_results,
            "tool_calls": None  # Clear tool calls after execution
        }

    
    def _handle_load_file(self, file_path: str) -> tuple:
        """Handle load_excel_file tool call.
        
        Args:
            file_path: Path to Excel file to load.
            
        Returns:
            Tuple of (result_message, excel_data, current_file).
            
        Requirements: 6.1, 6.3
        """
        if not file_path or not file_path.strip():
            return "Please provide a file path.", None, None
        
        file_path = file_path.strip()
        
        # Check if file exists
        if not os.path.exists(file_path):
            return f"File not found: {file_path}. Please check the path and try again.", None, None
        
        try:
            excel_data = self.mcp.read_excel(file_path)
            sheet_count = len(excel_data.sheets)
            total_rows = sum(s.row_count for s in excel_data.sheets.values())
            
            return (
                f"Successfully loaded '{file_path}' with {sheet_count} sheet(s) "
                f"and {total_rows} total rows.",
                excel_data,
                file_path
            )
        except MCPError as e:
            error_msg = get_mcp_error(e)
            return f"Failed to load file: {error_msg}", None, None
    
    def _handle_find_config(
        self,
        excel_data: Optional[ExcelData],
        config_id: str,
        sheet_name: str = ""
    ) -> str:
        """Handle find_configuration tool call.
        
        Args:
            excel_data: Currently loaded Excel data.
            config_id: Configuration ID to find.
            sheet_name: Optional sheet name to search in.
            
        Returns:
            Formatted result string.
            
        Requirements: 1.1, 1.2, 1.4
        """
        if not excel_data:
            return "No Excel file is loaded. Please load a file first using load_excel_file."
        
        if not config_id or not config_id.strip():
            return "Please provide a configuration ID to look up."
        
        # Convert MCP ExcelData to models ExcelData if needed
        from src.models import ExcelData as ModelsExcelData, SheetData as ModelsSheetData
        
        if not isinstance(excel_data, ModelsExcelData):
            # Convert from MCP format
            sheets = {}
            for name, sheet in excel_data.sheets.items():
                sheets[name] = ModelsSheetData(
                    name=sheet.name,
                    columns=sheet.columns,
                    row_count=sheet.row_count,
                    data=sheet.data
                )
            excel_data = ModelsExcelData(
                file_path=excel_data.file_path,
                sheets=sheets
            )
        
        # Pass sheet_name if provided
        result = find_configuration(excel_data, config_id, sheet_name if sheet_name else None)
        return format_configuration_response(result)

    
    def _handle_compare_configs(
        self,
        excel_data: Optional[ExcelData],
        config_id_1: str,
        config_id_2: str
    ) -> str:
        """Handle compare_configurations tool call.
        
        Args:
            excel_data: Currently loaded Excel data.
            config_id_1: First configuration ID.
            config_id_2: Second configuration ID.
            
        Returns:
            Formatted comparison string.
            
        Requirements: 3.2
        """
        if not excel_data:
            return "No Excel file is loaded. Please load a file first using load_excel_file."
        
        if not config_id_1 or not config_id_2:
            return "Please provide two configuration IDs to compare."
        
        # Convert MCP ExcelData to models ExcelData if needed
        from src.models import ExcelData as ModelsExcelData, SheetData as ModelsSheetData
        
        if not isinstance(excel_data, ModelsExcelData):
            sheets = {}
            for name, sheet in excel_data.sheets.items():
                sheets[name] = ModelsSheetData(
                    name=sheet.name,
                    columns=sheet.columns,
                    row_count=sheet.row_count,
                    data=sheet.data
                )
            excel_data = ModelsExcelData(
                file_path=excel_data.file_path,
                sheets=sheets
            )
        
        only_in_1, only_in_2, in_both = compare_configurations(
            excel_data, config_id_1, config_id_2
        )
        return format_comparison_response(
            config_id_1, config_id_2, only_in_1, only_in_2, in_both
        )
    
    def _handle_list_sheets(self, excel_data: Optional[ExcelData]) -> str:
        """Handle list_sheets tool call.
        
        Args:
            excel_data: Currently loaded Excel data.
            
        Returns:
            List of sheet names or error message.
        """
        if not excel_data:
            return "No Excel file is loaded. Please load a file first using load_excel_file."
        
        sheets = list(excel_data.sheets.keys())
        if not sheets:
            return "The loaded file has no sheets."
        
        return "Sheets in the file:\n" + "\n".join(f"  - {s}" for s in sheets)

    def _handle_search_sheets(
        self,
        excel_data: Optional[ExcelData],
        pattern: str
    ) -> str:
        """Handle search_sheets tool call.
        
        Searches for sheets matching a pattern and returns the list for LLM selection.
        
        Args:
            excel_data: Currently loaded Excel data.
            pattern: Pattern to search for in sheet names.
            
        Returns:
            List of matching sheet names with instructions for selection.
        """
        import re
        
        if not excel_data:
            return "No Excel file is loaded. Please load a file first using load_excel_file."
        
        if not pattern or not pattern.strip():
            return "Please provide a pattern to search for."
        
        pattern = pattern.strip()
        pattern_normalized = re.sub(r'[\s\n\r_-]+', '', pattern).lower()
        
        logger.info(f"Searching for sheets matching pattern: '{pattern}' (normalized: '{pattern_normalized}')")
        
        all_sheets = list(excel_data.sheets.keys())
        matching_sheets = []
        
        for sheet_name in all_sheets:
            sheet_normalized = re.sub(r'[\s\n\r_-]+', '', sheet_name).lower()
            
            # Check various matching criteria
            if (pattern_normalized in sheet_normalized or 
                sheet_normalized in pattern_normalized or
                pattern.lower() in sheet_name.lower()):
                matching_sheets.append(sheet_name)
                logger.info(f"Found matching sheet: '{sheet_name}'")
        
        if not matching_sheets:
            return (
                f"No sheets found matching '{pattern}'.\n"
                f"Available sheets:\n" + 
                "\n".join(f"  - {s}" for s in all_sheets) +
                "\n\nPlease select the most appropriate sheet from the list above and use find_configuration with that sheet_name."
            )
        
        if len(matching_sheets) == 1:
            return (
                f"Found 1 sheet matching '{pattern}':\n"
                f"  - {matching_sheets[0]}\n\n"
                f"Use find_configuration with sheet_name='{matching_sheets[0]}' to search for configurations in this sheet."
            )
        
        return (
            f"Found {len(matching_sheets)} sheets matching '{pattern}':\n" +
            "\n".join(f"  - {s}" for s in matching_sheets) +
            "\n\nPlease select the most appropriate sheet based on the user's request and use find_configuration with that sheet_name."
        )

    def _handle_list_configurations(
        self,
        excel_data: Optional[ExcelData],
        sheet_name: str = ""
    ) -> str:
        """Handle list_configurations tool call.
        
        Args:
            excel_data: Currently loaded Excel data.
            sheet_name: Optional specific sheet to list configurations from.
            
        Returns:
            List of configuration names (columns) or error message.
        """
        if not excel_data:
            return "No Excel file is loaded. Please load a file first using load_excel_file."
        
        result_lines = []
        
        if sheet_name and sheet_name.strip():
            # List configurations from specific sheet
            sheet_name = sheet_name.strip()
            
            # Try to find the sheet (case-insensitive)
            found_sheet = None
            for name in excel_data.sheets.keys():
                if name.lower() == sheet_name.lower():
                    found_sheet = name
                    break
                # Also try partial match
                if sheet_name.lower() in name.lower():
                    found_sheet = name
                    break
            
            if not found_sheet:
                available = ", ".join(excel_data.sheets.keys())
                return f"Sheet '{sheet_name}' not found. Available sheets: {available}"
            
            sheet_data = excel_data.sheets[found_sheet]
            # Skip first few columns that are typically ID/description
            config_columns = [col for col in sheet_data.columns[2:] if col and str(col).strip()]
            
            result_lines.append(f"Configurations in sheet '{found_sheet}':")
            for col in config_columns[:50]:  # Limit to first 50
                result_lines.append(f"  - {col}")
            
            if len(config_columns) > 50:
                result_lines.append(f"  ... and {len(config_columns) - 50} more")
        else:
            # List configurations from all sheets
            for name, sheet_data in excel_data.sheets.items():
                # Skip first few columns that are typically ID/description
                config_columns = [col for col in sheet_data.columns[2:] if col and str(col).strip()]
                
                result_lines.append(f"\nSheet '{name}' ({len(config_columns)} configurations):")
                for col in config_columns[:20]:  # Limit to first 20 per sheet
                    result_lines.append(f"  - {col}")
                
                if len(config_columns) > 20:
                    result_lines.append(f"  ... and {len(config_columns) - 20} more")
        
        return "\n".join(result_lines) if result_lines else "No configurations found."
    
    def _generate_response(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Generate final response to user.
        
        Combines tool results with model response to create the final answer.
        
        Args:
            state: Current graph state.
            
        Returns:
            Updated state with final response.
        """
        error = state.get("error")
        if error:
            return {
                **state,
                "final_response": error
            }
        
        tool_results = state.get("tool_results", [])
        pending_response = state.get("pending_response", "")
        
        # If we have tool results, incorporate them into the response
        if tool_results:
            # Build a response that includes tool results
            result_parts = []
            for tr in tool_results:
                result_parts.append(tr.get("result", ""))
            
            # If there's also a pending response from the model, include it
            if pending_response:
                final_response = pending_response + "\n\n" + "\n\n".join(result_parts)
            else:
                final_response = "\n\n".join(result_parts)
        else:
            final_response = pending_response or "I'm not sure how to help with that."
        
        return {
            **state,
            "final_response": final_response,
            "tool_results": None
        }
    
    def _should_execute_tool(self, state: Dict[str, Any]) -> str:
        """Determine next step after processing input.
        
        Args:
            state: Current graph state.
            
        Returns:
            Next node name: 'execute_tool', 'generate_response', or 'end'.
        """
        if state.get("error"):
            return "generate_response"
        
        if state.get("tool_calls"):
            return "execute_tool"
        
        if state.get("pending_response"):
            return "generate_response"
        
        return "end"
    
    def _after_tool_execution(self, state: Dict[str, Any]) -> str:
        """Determine next step after tool execution.
        
        For multi-step workflows (like search_sheets -> find_configuration),
        we go back to process_input so the LLM can see the tool results
        and decide to make another tool call.
        
        Args:
            state: Current graph state.
            
        Returns:
            Next node name: 'process_input', 'generate_response', or 'end'.
        """
        tool_results = state.get("tool_results", [])
        
        if not tool_results:
            return "end"
        
        # Check if any tool result suggests more steps are needed
        # (e.g., search_sheets returns a list for selection)
        for tr in tool_results:
            result = tr.get("result", "")
            tool_name = tr.get("name", "")
            
            # If search_sheets was called, go back to process_input
            # so LLM can select a sheet and call find_configuration
            if tool_name == "search_sheets":
                logger.info("search_sheets completed, returning to process_input for next step")
                return "process_input"
            
            # If list_sheets or list_configurations was called, let LLM decide next step
            if tool_name in ("list_sheets", "list_configurations"):
                logger.info(f"{tool_name} completed, returning to process_input for next step")
                return "process_input"
        
        # For other tools (find_configuration, compare_configurations), generate response
        return "generate_response"

    
    def invoke(
        self,
        message: str,
        state: Optional[Dict[str, Any]] = None
    ) -> AgentResponse:
        """Process a user message and return response.
        
        This is the main entry point for the agent. It maintains conversation
        state across calls and orchestrates the full query flow.
        
        Args:
            message: User's message text.
            state: Optional existing state to continue conversation.
                   If None, starts a new conversation.
            
        Returns:
            AgentResponse with the assistant's response.
            
        Requirements: 1.1, 3.1, 5.1
        """
        logger.info(f"Agent invoke called with message: {message[:100]}...")
        
        # Initialize or update state
        if state is None:
            state = {
                "messages": [],
                "current_file": None,
                "excel_data": None
            }
            logger.info("Starting new conversation")
        else:
            logger.info(f"Continuing conversation with {len(state.get('messages', []))} existing messages")
            logger.info(f"Current file in state: {state.get('current_file')}")
            logger.info(f"Excel data loaded: {state.get('excel_data') is not None}")
        
        # Auto-load Excel file if path is set but data isn't loaded
        current_file = state.get("current_file")
        excel_data = state.get("excel_data")
        
        if current_file and not excel_data:
            logger.info(f"Auto-loading Excel file: {current_file}")
            try:
                excel_data = self.mcp.read_excel(current_file)
                state["excel_data"] = excel_data
                logger.info(f"Excel file loaded successfully: {len(excel_data.sheets)} sheets")
            except Exception as e:
                logger.error(f"Failed to auto-load Excel file: {str(e)}", exc_info=True)
                # Continue without the data - the agent will ask for a file
        
        # Store state for later retrieval
        self._last_state = state.copy()
        
        # Add user message to state
        messages = list(state.get("messages", []))
        messages.append({"role": "user", "content": message})
        state["messages"] = messages
        
        try:
            logger.info("Running LangGraph workflow")
            # Run the graph
            result = self.graph.invoke(state)
            
            logger.info("LangGraph workflow completed")
            logger.debug(f"Result keys: {result.keys()}")
            
            # Extract response
            final_response = result.get("final_response", "")
            error = result.get("error")
            
            if error:
                logger.error(f"Workflow returned error: {error}")
            else:
                logger.info(f"Workflow returned response of length: {len(final_response)}")
            
            # Build tool calls list if any were made
            tool_calls = None
            if result.get("tool_results"):
                tool_calls = [
                    ToolCall(name=tr["name"], arguments={})
                    for tr in result.get("tool_results", [])
                ]
                logger.info(f"Tool calls made: {[tc.name for tc in tool_calls]}")
            
            # Add assistant response to messages for context retention
            if final_response:
                result["messages"] = list(result.get("messages", []))
                result["messages"].append({
                    "role": "assistant",
                    "content": final_response
                })
            
            # Update stored state with results
            self._last_state = {
                "messages": result.get("messages", []),
                "current_file": result.get("current_file", current_file),
                "excel_data": result.get("excel_data", excel_data)
            }
            
            return AgentResponse(
                content=final_response,
                tool_calls=tool_calls,
                error=error
            )
            
        except Exception as e:
            logger.error(f"Unexpected error in agent invoke: {str(e)}", exc_info=True)
            return AgentResponse(
                content="",
                error=f"An unexpected error occurred: {type(e).__name__}: {str(e)}"
            )
    
    def get_state(self) -> Dict[str, Any]:
        """Get the current agent state for persistence.
        
        Returns:
            Dictionary containing current state that can be passed
            to invoke() to continue the conversation.
        """
        if hasattr(self, '_last_state') and self._last_state:
            return self._last_state.copy()
        return {
            "messages": [],
            "current_file": None,
            "excel_data": None
        }


def create_agent(
    bedrock_client: Optional[BedrockClient] = None,
    mcp_client: Optional[SyncMCPClient] = None
) -> ExcelChatAgent:
    """Factory function to create an ExcelChatAgent.
    
    Args:
        bedrock_client: Optional Bedrock client instance.
        mcp_client: Optional MCP client instance.
        
    Returns:
        Configured ExcelChatAgent instance.
    """
    logger.info("Creating new ExcelChatAgent via factory function")
    try:
        agent = ExcelChatAgent(
            bedrock_client=bedrock_client,
            mcp_client=mcp_client
        )
        logger.info("ExcelChatAgent created successfully")
        return agent
    except Exception as e:
        logger.error(f"Failed to create ExcelChatAgent: {str(e)}", exc_info=True)
        raise
