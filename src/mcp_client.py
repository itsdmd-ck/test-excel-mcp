"""MCP client module for Excel file operations.

This module provides a client for communicating with the Excel MCP server,
enabling Excel file reading capabilities through the Model Context Protocol.
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from src.config import MCPConfig, get_config

logger = logging.getLogger(__name__)


@dataclass
class SheetData:
    """Represents data from a single Excel sheet."""
    name: str
    columns: List[str]
    row_count: int
    data: List[Dict[str, Any]]


@dataclass
class ExcelData:
    """Represents data from an Excel file."""
    file_path: str
    sheets: Dict[str, SheetData] = field(default_factory=dict)


class MCPError(Exception):
    """Base exception for MCP client errors."""
    pass


class MCPConnectionError(MCPError):
    """Raised when connection to MCP server fails."""
    pass


class MCPFileError(MCPError):
    """Raised when file operations fail."""
    pass


class MCPClient:
    """Client for communicating with the Excel MCP server."""
    
    def __init__(
        self,
        server_command: Optional[str] = None,
        server_args: Optional[tuple] = None
    ):
        """Initialize the MCP client.
        
        Args:
            server_command: Command to start the MCP server. Defaults to config value.
            server_args: Arguments for the server command. Defaults to config value.
        """
        config = get_config()
        self.server_command = server_command or config.mcp.server_command
        self.server_args = server_args or config.mcp.server_args
        
        logger.info(f"Initializing MCP client with command: {self.server_command} {' '.join(self.server_args)}")
        
        self._session: Optional[ClientSession] = None
        self._connected = False

    @property
    def is_connected(self) -> bool:
        """Check if client is connected to MCP server."""
        return self._connected and self._session is not None
    
    @asynccontextmanager
    async def _get_session(self):
        """Context manager for MCP server session.
        
        Yields:
            ClientSession: The active MCP session.
            
        Raises:
            MCPConnectionError: If connection fails.
        """
        server_params = StdioServerParameters(
            command=self.server_command,
            args=list(self.server_args)
        )
        
        logger.info(f"Starting MCP server: {self.server_command} {' '.join(self.server_args)}")
        
        try:
            async with stdio_client(server_params) as (read, write):
                logger.info("MCP server process started, initializing session")
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    logger.info("MCP session initialized successfully")
                    yield session
        except Exception as e:
            logger.error(f"Failed to connect to MCP server: {str(e)}", exc_info=True)
            raise MCPConnectionError(f"Failed to connect to MCP server: {str(e)}")
    
    async def connect(self) -> None:
        """Establish connection to MCP server.
        
        This method verifies the server is accessible by attempting
        to list available tools.
        
        Raises:
            MCPConnectionError: If connection fails.
        """
        try:
            async with self._get_session() as session:
                # Verify connection by listing tools
                await session.list_tools()
                self._connected = True
        except MCPConnectionError:
            self._connected = False
            raise
        except Exception as e:
            self._connected = False
            raise MCPConnectionError(f"Failed to connect to MCP server: {str(e)}")
    
    async def list_sheets(self, file_path: str) -> List[str]:
        """List all sheets in an Excel file.
        
        Args:
            file_path: Path to the Excel file.
            
        Returns:
            List of sheet names in the file.
            
        Raises:
            MCPConnectionError: If connection to server fails.
            MCPFileError: If file cannot be read.
        """
        try:
            async with self._get_session() as session:
                result = await session.call_tool(
                    "list_sheets",
                    arguments={"file_path": file_path}
                )
                
                # Parse the result - MCP returns content as a list
                if result.content:
                    for content_item in result.content:
                        if hasattr(content_item, 'text'):
                            # Parse the text response which should contain sheet names
                            import json
                            try:
                                sheets = json.loads(content_item.text)
                                if isinstance(sheets, list):
                                    return sheets
                            except json.JSONDecodeError:
                                # If not JSON, try to parse as newline-separated
                                return [s.strip() for s in content_item.text.split('\n') if s.strip()]
                
                return []
                
        except MCPConnectionError:
            raise
        except Exception as e:
            error_msg = str(e).lower()
            if "not found" in error_msg or "no such file" in error_msg or "does not exist" in error_msg:
                raise MCPFileError(f"File not found: {file_path}")
            raise MCPFileError(f"Failed to list sheets: {str(e)}")

    async def read_excel(
        self,
        file_path: str,
        sheet_name: Optional[str] = None
    ) -> ExcelData:
        """Read Excel file data via MCP server.
        
        Args:
            file_path: Path to the Excel file.
            sheet_name: Optional specific sheet to read. If None, reads all sheets.
            
        Returns:
            ExcelData containing the file data.
            
        Raises:
            MCPConnectionError: If connection to server fails.
            MCPFileError: If file cannot be read.
        """
        logger.info(f"Reading Excel file: {file_path}, sheet: {sheet_name or 'all'}")
        
        try:
            async with self._get_session() as session:
                excel_data = ExcelData(file_path=file_path)
                
                # Get list of sheets to read
                if sheet_name:
                    sheets_to_read = [sheet_name]
                else:
                    logger.info("Listing sheets in file")
                    sheets_to_read = await self._list_sheets_internal(session, file_path)
                    logger.info(f"Found {len(sheets_to_read)} sheets: {sheets_to_read}")
                
                # Read each sheet
                for sheet in sheets_to_read:
                    logger.info(f"Reading sheet: {sheet}")
                    sheet_data = await self._read_sheet_internal(session, file_path, sheet)
                    if sheet_data:
                        excel_data.sheets[sheet] = sheet_data
                        logger.info(f"Sheet '{sheet}' read successfully: {sheet_data.row_count} rows, {len(sheet_data.columns)} columns")
                    else:
                        logger.warning(f"Failed to read sheet: {sheet}")
                
                logger.info(f"Excel file read complete. Total sheets: {len(excel_data.sheets)}")
                return excel_data
                
        except MCPConnectionError:
            raise
        except MCPFileError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error reading Excel file: {str(e)}", exc_info=True)
            error_msg = str(e).lower()
            if "not found" in error_msg or "no such file" in error_msg or "does not exist" in error_msg:
                raise MCPFileError(f"File not found: {file_path}")
            raise MCPFileError(f"Failed to read Excel file: {str(e)}")
    
    async def _list_sheets_internal(
        self,
        session: ClientSession,
        file_path: str
    ) -> List[str]:
        """Internal method to list sheets using existing session.
        
        Args:
            session: Active MCP session.
            file_path: Path to the Excel file.
            
        Returns:
            List of sheet names.
        """
        result = await session.call_tool(
            "list_sheets",
            arguments={"file_path": file_path}
        )
        
        if result.content:
            for content_item in result.content:
                if hasattr(content_item, 'text'):
                    import json
                    try:
                        sheets = json.loads(content_item.text)
                        if isinstance(sheets, list):
                            return sheets
                    except json.JSONDecodeError:
                        return [s.strip() for s in content_item.text.split('\n') if s.strip()]
        
        return []
    
    async def _read_sheet_internal(
        self,
        session: ClientSession,
        file_path: str,
        sheet_name: str
    ) -> Optional[SheetData]:
        """Internal method to read a single sheet using existing session.
        
        Args:
            session: Active MCP session.
            file_path: Path to the Excel file.
            sheet_name: Name of the sheet to read.
            
        Returns:
            SheetData for the sheet, or None if read fails.
        """
        result = await session.call_tool(
            "read_sheet",
            arguments={
                "file_path": file_path,
                "sheet_name": sheet_name
            }
        )
        
        if result.content:
            for content_item in result.content:
                if hasattr(content_item, 'text'):
                    import json
                    try:
                        data = json.loads(content_item.text)
                        
                        # Handle different response formats
                        if isinstance(data, dict):
                            rows = data.get('data', data.get('rows', []))
                            columns = data.get('columns', data.get('headers', []))
                        elif isinstance(data, list):
                            rows = data
                            columns = list(rows[0].keys()) if rows else []
                        else:
                            return None
                        
                        # Extract columns from first row if not provided
                        if not columns and rows:
                            columns = list(rows[0].keys())
                        
                        return SheetData(
                            name=sheet_name,
                            columns=columns,
                            row_count=len(rows),
                            data=rows
                        )
                    except json.JSONDecodeError:
                        return None
        
        return None


def get_user_friendly_error(error: MCPError) -> str:
    """Convert an MCPError to a user-friendly message.
    
    Args:
        error: The MCPError to convert.
        
    Returns:
        A user-friendly error message string.
    """
    if isinstance(error, MCPConnectionError):
        return "Unable to connect to the Excel processing service. Please ensure the MCP server is available."
    elif isinstance(error, MCPFileError):
        error_str = str(error).lower()
        if "not found" in error_str:
            return "The specified Excel file was not found. Please check the file path and try again."
        return f"An error occurred while reading the Excel file: {str(error)}"
    else:
        return "An error occurred while processing the Excel file. Please try again."


class DirectExcelReader:
    """Direct Excel file reader using openpyxl.
    
    This is a fallback when MCP server is not available.
    Automatically detects header rows that may not be on the first row.
    """
    
    def __init__(self, header_row: Optional[int] = None):
        """Initialize the direct Excel reader.
        
        Args:
            header_row: Optional fixed header row (1-indexed). If None, auto-detects.
        """
        self.header_row = header_row
        logger.info(f"Initializing DirectExcelReader (openpyxl-based, header_row={header_row})")
    
    def _find_header_row(self, rows: List[tuple], max_rows_to_check: int = 10) -> int:
        """Find the row that contains column headers.
        
        Looks for a row that has multiple non-empty string values,
        which is likely the header row.
        
        Args:
            rows: List of row tuples from the worksheet.
            max_rows_to_check: Maximum number of rows to check.
            
        Returns:
            0-indexed row number of the header row.
        """
        best_row = 0
        best_score = 0
        
        for i, row in enumerate(rows[:max_rows_to_check]):
            # Count non-empty cells that look like headers (strings, not numbers)
            score = 0
            for cell in row:
                if cell is not None:
                    cell_str = str(cell).strip()
                    if cell_str and not cell_str.replace('.', '').replace('-', '').isdigit():
                        score += 1
            
            # Prefer rows with more header-like values
            # Also prefer rows that are not too early (skip title rows)
            if score > best_score and score >= 3:
                best_score = score
                best_row = i
                logger.debug(f"Row {i} has score {score}: {row[:5]}...")
        
        logger.info(f"Detected header row: {best_row} (score: {best_score})")
        return best_row
    
    def read_excel(
        self,
        file_path: str,
        sheet_name: Optional[str] = None
    ) -> ExcelData:
        """Read Excel file directly using openpyxl.
        
        Automatically detects header rows that may not be on the first row.
        
        Args:
            file_path: Path to the Excel file.
            sheet_name: Optional specific sheet to read. If None, reads all sheets.
            
        Returns:
            ExcelData containing the file data.
            
        Raises:
            MCPFileError: If file cannot be read.
        """
        import os
        from openpyxl import load_workbook
        
        logger.info(f"Reading Excel file directly: {file_path}")
        
        if not os.path.exists(file_path):
            raise MCPFileError(f"File not found: {file_path}")
        
        try:
            # Load workbook with data_only=True to get values instead of formulas
            wb = load_workbook(file_path, data_only=True, read_only=True)
            excel_data = ExcelData(file_path=file_path)
            
            # Determine which sheets to read
            if sheet_name:
                sheets_to_read = [sheet_name] if sheet_name in wb.sheetnames else []
                if not sheets_to_read:
                    raise MCPFileError(f"Sheet '{sheet_name}' not found in file")
            else:
                sheets_to_read = wb.sheetnames
            
            logger.info(f"Found {len(sheets_to_read)} sheets to read: {sheets_to_read}")
            
            for sheet in sheets_to_read:
                ws = wb[sheet]
                logger.info(f"Reading sheet: {sheet}")
                
                # Read all rows
                rows = list(ws.iter_rows(values_only=True))
                
                if not rows:
                    logger.warning(f"Sheet '{sheet}' is empty")
                    continue
                
                # Find header row (auto-detect or use configured value)
                if self.header_row is not None:
                    header_row_idx = self.header_row - 1  # Convert to 0-indexed
                else:
                    header_row_idx = self._find_header_row(rows)
                
                if header_row_idx >= len(rows):
                    logger.warning(f"Header row {header_row_idx} is beyond data in sheet '{sheet}'")
                    continue
                
                # Extract headers from the detected row
                header_row_data = rows[header_row_idx]
                headers = [str(h).strip() if h is not None else f"Column_{i}" for i, h in enumerate(header_row_data)]
                
                logger.info(f"Sheet '{sheet}' headers (row {header_row_idx + 1}): {headers[:10]}...")
                
                # Convert rows after header to list of dicts
                data = []
                for row in rows[header_row_idx + 1:]:
                    # Skip completely empty rows
                    if all(cell is None or str(cell).strip() == '' for cell in row):
                        continue
                    
                    row_dict = {}
                    for i, value in enumerate(row):
                        if i < len(headers):
                            row_dict[headers[i]] = value
                    data.append(row_dict)
                
                sheet_data = SheetData(
                    name=sheet,
                    columns=headers,
                    row_count=len(data),
                    data=data
                )
                excel_data.sheets[sheet] = sheet_data
                logger.info(f"Sheet '{sheet}' read: {len(data)} rows, {len(headers)} columns")
            
            wb.close()
            logger.info(f"Excel file read complete. Total sheets: {len(excel_data.sheets)}")
            return excel_data
            
        except MCPFileError:
            raise
        except Exception as e:
            logger.error(f"Error reading Excel file: {str(e)}", exc_info=True)
            raise MCPFileError(f"Failed to read Excel file: {str(e)}")
    
    def list_sheets(self, file_path: str) -> List[str]:
        """List all sheets in an Excel file.
        
        Args:
            file_path: Path to the Excel file.
            
        Returns:
            List of sheet names.
        """
        import os
        from openpyxl import load_workbook
        
        if not os.path.exists(file_path):
            raise MCPFileError(f"File not found: {file_path}")
        
        try:
            wb = load_workbook(file_path, read_only=True)
            sheets = wb.sheetnames
            wb.close()
            return sheets
        except Exception as e:
            raise MCPFileError(f"Failed to list sheets: {str(e)}")


# Synchronous wrapper functions for convenience
def run_async(coro):
    """Run an async coroutine synchronously.
    
    Args:
        coro: The coroutine to run.
        
    Returns:
        The result of the coroutine.
    """
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # If we're already in an async context, create a new loop
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as executor:
                future = executor.submit(asyncio.run, coro)
                return future.result()
        return loop.run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)


class SyncMCPClient:
    """Synchronous Excel reader.
    
    Uses DirectExcelReader (openpyxl) for reliable Excel file reading.
    Falls back to MCP server if configured.
    """
    
    def __init__(
        self,
        server_command: Optional[str] = None,
        server_args: Optional[tuple] = None,
        use_mcp: bool = False
    ):
        """Initialize the synchronous Excel client.
        
        Args:
            server_command: Command to start the MCP server.
            server_args: Arguments for the server command.
            use_mcp: Whether to try MCP server first (default: False, use direct reader).
        """
        self._use_mcp = use_mcp
        self._direct_reader = DirectExcelReader()
        
        if use_mcp:
            self._async_client = MCPClient(server_command, server_args)
        else:
            self._async_client = None
        
        logger.info(f"SyncMCPClient initialized (use_mcp={use_mcp})")
    
    def connect(self) -> None:
        """Establish connection to MCP server (if using MCP)."""
        if self._use_mcp and self._async_client:
            run_async(self._async_client.connect())
    
    def list_sheets(self, file_path: str) -> List[str]:
        """List all sheets in an Excel file."""
        return self._direct_reader.list_sheets(file_path)
    
    def read_excel(
        self,
        file_path: str,
        sheet_name: Optional[str] = None
    ) -> ExcelData:
        """Read Excel file data.
        
        Uses direct openpyxl reader for reliability.
        """
        return self._direct_reader.read_excel(file_path, sheet_name)
    
    @property
    def is_connected(self) -> bool:
        """Check if client is ready to read files."""
        return True  # Direct reader is always ready
