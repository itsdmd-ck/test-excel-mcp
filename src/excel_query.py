"""
Excel query module for searching and retrieving configuration data.

This module provides functions to search for configuration IDs across Excel sheets,
extract component lists, and compare configurations.
"""

from typing import List, Optional, Tuple

from src.models import ConfigurationResult, ExcelData, SheetData


def find_configuration(
    excel_data: ExcelData,
    config_id: str,
    sheet_name: Optional[str] = None
) -> ConfigurationResult:
    """
    Locate a configuration ID in the Excel data.
    
    Searches across all sheets and columns to find the specified configuration ID.
    The configuration ID is expected to be a column header in one of the sheets.
    Uses fuzzy matching to handle variations in naming (spaces, newlines, case).
    
    Args:
        excel_data: The Excel workbook data to search
        config_id: The configuration ID to find
        sheet_name: Optional sheet name to search in (if not provided, searches all sheets)
        
    Returns:
        ConfigurationResult with found=True if the config exists, found=False otherwise
        
    Requirements: 1.1, 1.2, 1.4
    """
    import logging
    import re
    logger = logging.getLogger(__name__)
    
    if not config_id or not config_id.strip():
        return ConfigurationResult(
            config_id=config_id or "",
            sheet_name="",
            components=[],
            found=False
        )
    
    config_id = config_id.strip()
    # Normalize: replace newlines/multiple spaces with single space, lowercase
    config_id_normalized = re.sub(r'[\s\n\r]+', ' ', config_id).lower().strip()
    
    logger.info(f"Searching for configuration: '{config_id}' (normalized: '{config_id_normalized}')")
    if sheet_name:
        logger.info(f"Restricting search to sheet: '{sheet_name}'")
    
    # Determine which sheets to search
    if sheet_name:
        sheet_name = sheet_name.strip()
        sheet_name_normalized = re.sub(r'[\s\n\r]+', ' ', sheet_name).lower().strip()
        
        # Find matching sheet
        sheets_to_search = {}
        for name, data in excel_data.sheets.items():
            name_normalized = re.sub(r'[\s\n\r]+', ' ', name).lower().strip()
            if name_normalized == sheet_name_normalized or sheet_name_normalized in name_normalized or name_normalized in sheet_name_normalized:
                sheets_to_search[name] = data
                logger.info(f"Found matching sheet: '{name}'")
                break
        
        if not sheets_to_search:
            logger.warning(f"Sheet '{sheet_name}' not found")
            return ConfigurationResult(
                config_id=config_id,
                sheet_name="",
                components=[],
                found=False
            )
    else:
        sheets_to_search = excel_data.sheets
    
    # Search through sheets for the configuration ID
    for current_sheet_name, sheet_data in sheets_to_search.items():
        logger.info(f"Checking sheet '{current_sheet_name}' with {len(sheet_data.columns)} columns")
        
        for col in sheet_data.columns:
            # Normalize column name the same way
            col_normalized = re.sub(r'[\s\n\r]+', ' ', str(col)).lower().strip()
            
            # Exact match after normalization
            if col_normalized == config_id_normalized:
                logger.info(f"Found normalized match: '{col}' in sheet '{current_sheet_name}'")
                components = get_components(sheet_data, col)
                return ConfigurationResult(
                    config_id=col,
                    sheet_name=current_sheet_name,
                    components=components,
                    found=True
                )
        
        # Second pass: partial match (search term contained in column or vice versa)
        for col in sheet_data.columns:
            col_normalized = re.sub(r'[\s\n\r]+', ' ', str(col)).lower().strip()
            
            if config_id_normalized in col_normalized or col_normalized in config_id_normalized:
                logger.info(f"Found partial match: '{col}' for search '{config_id}' in sheet '{current_sheet_name}'")
                components = get_components(sheet_data, col)
                return ConfigurationResult(
                    config_id=col,
                    sheet_name=current_sheet_name,
                    components=components,
                    found=True
                )
    
    # Log available columns for debugging
    logger.warning(f"Configuration '{config_id}' not found in searched sheets")
    for name, data in sheets_to_search.items():
        logger.info(f"Available columns in '{name}': {data.columns}")
    
    # Configuration not found
    return ConfigurationResult(
        config_id=config_id,
        sheet_name="",
        components=[],
        found=False
    )


def get_components(sheet_data: SheetData, config_id: str) -> List[str]:
    """
    Extract the list of components for a given configuration ID from a sheet.
    
    Components are extracted from rows where the configuration column has a truthy value.
    Returns component info including ID and description if available.
    
    Args:
        sheet_data: The sheet data containing the configuration
        config_id: The configuration ID (column name) to extract components for
        
    Returns:
        List of component strings (ID and description) associated with this configuration
        
    Requirements: 1.1, 1.4
    """
    if not config_id or config_id not in sheet_data.columns:
        return []
    
    components = []
    
    # Find ID and description columns
    id_column = _find_id_column(sheet_data.columns)
    desc_column = _find_description_column(sheet_data.columns)
    
    # Extract components where the config column has a truthy value
    for row in sheet_data.data:
        config_value = row.get(config_id)
        
        # Include component if config value is truthy (non-empty)
        if _is_truthy(config_value):
            # Build component string with ID and description
            parts = []
            
            if id_column:
                id_value = row.get(id_column)
                if id_value:
                    parts.append(f"ID: {str(id_value).strip()}")
            
            if desc_column:
                desc_value = row.get(desc_column)
                if desc_value:
                    parts.append(f"Description: {str(desc_value).strip()}")
            
            # If we found any info, add it
            if parts:
                components.append(" | ".join(parts))
            elif id_column:
                # Fallback: just use the first column value
                first_val = row.get(sheet_data.columns[0])
                if first_val:
                    components.append(str(first_val).strip())
    
    return components


def compare_configurations(
    excel_data: ExcelData,
    config_id_1: str,
    config_id_2: str
) -> Tuple[List[str], List[str], List[str]]:
    """
    Compare two configurations and return their differences.
    
    Args:
        excel_data: The Excel workbook data
        config_id_1: First configuration ID to compare
        config_id_2: Second configuration ID to compare
        
    Returns:
        Tuple of three lists:
        - Components only in config_id_1
        - Components only in config_id_2
        - Components in both configurations
        
    Requirements: 3.2
    """
    result_1 = find_configuration(excel_data, config_id_1)
    result_2 = find_configuration(excel_data, config_id_2)
    
    components_1 = set(result_1.components) if result_1.found else set()
    components_2 = set(result_2.components) if result_2.found else set()
    
    only_in_1 = sorted(list(components_1 - components_2))
    only_in_2 = sorted(list(components_2 - components_1))
    in_both = sorted(list(components_1 & components_2))
    
    return only_in_1, only_in_2, in_both


def format_configuration_response(result: ConfigurationResult) -> str:
    """
    Format a configuration result as a readable response string.
    
    Args:
        result: The configuration lookup result
        
    Returns:
        Formatted string with component list or not-found message
        
    Requirements: 1.2, 1.3
    """
    if not result.found:
        return (
            f"Configuration '{result.config_id}' was not found. "
            "Please check the configuration ID and try again."
        )
    
    if not result.components:
        return (
            f"Configuration '{result.config_id}' was found in sheet '{result.sheet_name}', "
            "but no components are associated with it."
        )
    
    # Format as a readable list
    component_list = "\n".join(f"  - {comp}" for comp in result.components)
    return (
        f"Configuration '{result.config_id}' (Sheet: {result.sheet_name})\n"
        f"Components ({len(result.components)}):\n{component_list}"
    )


def format_comparison_response(
    config_id_1: str,
    config_id_2: str,
    only_in_1: List[str],
    only_in_2: List[str],
    in_both: List[str]
) -> str:
    """
    Format a configuration comparison as a readable response string.
    
    Args:
        config_id_1: First configuration ID
        config_id_2: Second configuration ID
        only_in_1: Components only in first config
        only_in_2: Components only in second config
        in_both: Components in both configs
        
    Returns:
        Formatted comparison string
        
    Requirements: 3.2
    """
    lines = [f"Comparison: {config_id_1} vs {config_id_2}\n"]
    
    if only_in_1:
        lines.append(f"Only in {config_id_1} ({len(only_in_1)}):")
        lines.extend(f"  - {comp}" for comp in only_in_1)
        lines.append("")
    
    if only_in_2:
        lines.append(f"Only in {config_id_2} ({len(only_in_2)}):")
        lines.extend(f"  - {comp}" for comp in only_in_2)
        lines.append("")
    
    if in_both:
        lines.append(f"In both ({len(in_both)}):")
        lines.extend(f"  - {comp}" for comp in in_both)
    
    if not only_in_1 and not only_in_2:
        if in_both:
            lines.append("The configurations are identical.")
        else:
            lines.append("Neither configuration has any components.")
    
    return "\n".join(lines)


def _find_component_column(columns: List[str]) -> Optional[str]:
    """
    Find the column that contains component names.
    
    Looks for common column names like 'component', 'name', 'part', etc.
    Falls back to the first column if no match is found.
    
    Args:
        columns: List of column names
        
    Returns:
        The column name to use for component names, or None if no columns exist
    """
    if not columns:
        return None
    
    # Common names for component columns (case-insensitive)
    component_names = [
        'component', 'components', 'name', 'part', 'part_name',
        'item', 'item_name', 'description', 'part_number'
    ]
    
    # Check for exact match (case-insensitive)
    for col in columns:
        if col.lower() in component_names:
            return col
    
    # Fall back to first column
    return columns[0]


def _find_id_column(columns: List[str]) -> Optional[str]:
    """
    Find the column that contains component/part IDs.
    
    Args:
        columns: List of column names
        
    Returns:
        The column name for IDs, or None if not found
    """
    if not columns:
        return None
    
    # Common names for ID columns (case-insensitive)
    id_names = [
        'id', 'part_id', 'part id', 'partid', 'component_id', 'component id',
        'item_id', 'item id', 'number', 'part_number', 'part number',
        'partnumber', 'pn', 'sku', 'code', 'item_no', 'item no', 'itemno'
    ]
    
    for col in columns:
        col_lower = col.lower().strip()
        if col_lower in id_names:
            return col
    
    # Check for partial matches
    for col in columns:
        col_lower = col.lower()
        if 'id' in col_lower or 'number' in col_lower or 'code' in col_lower:
            return col
    
    # Fall back to first column
    return columns[0] if columns else None


def _find_description_column(columns: List[str]) -> Optional[str]:
    """
    Find the column that contains component descriptions.
    
    Args:
        columns: List of column names
        
    Returns:
        The column name for descriptions, or None if not found
    """
    if not columns:
        return None
    
    # Common names for description columns (case-insensitive)
    desc_names = [
        'description', 'desc', 'name', 'component', 'component_name',
        'part_name', 'part name', 'partname', 'item_name', 'item name',
        'title', 'label', 'details'
    ]
    
    for col in columns:
        col_lower = col.lower().strip()
        if col_lower in desc_names:
            return col
    
    # Check for partial matches
    for col in columns:
        col_lower = col.lower()
        if 'desc' in col_lower or 'name' in col_lower:
            return col
    
    # Fall back to second column if available (first is usually ID)
    return columns[1] if len(columns) > 1 else None


def _is_truthy(value) -> bool:
    """
    Check if a value should be considered truthy for configuration inclusion.
    
    Any non-empty value indicates the component is required for the configuration.
    
    Args:
        value: The value to check
        
    Returns:
        True if the value indicates the component is included (non-empty)
    """
    if value is None:
        return False
    
    if isinstance(value, bool):
        return value
    
    if isinstance(value, (int, float)):
        return value != 0
    
    if isinstance(value, str):
        # Any non-empty string (after stripping) is truthy
        stripped = value.strip().lower()
        if not stripped:
            return False
        # Explicitly false values
        false_values = {'no', 'n', 'false', 'f', '0', '-', 'na', 'n/a'}
        return stripped not in false_values
    
    # For any other type, use Python's truthiness
    return bool(value)
