# Design Document

## Overview

This document describes the technical design for an Excel-based chatbot that allows users to query machine configuration data. The system consists of a Streamlit frontend, a LangGraph-based agent, an MCP server for Excel operations, and Claude Sonnet 4.5 via AWS Bedrock for inference.

The chatbot enables users to:
- Upload Excel files containing machine configuration data
- Query configurations by ID to retrieve component lists
- Have conversational interactions with context retention
- Compare configurations and ask follow-up questions

## Architecture

```mermaid
graph TB
    subgraph Frontend
        ST[Streamlit App]
    end
    
    subgraph Backend
        LG[LangGraph Agent]
        BR[Bedrock Client]
    end
    
    subgraph External Services
        MCP[Excel MCP Server]
        AWS[AWS Bedrock<br/>Claude Sonnet 4.5]
    end
    
    subgraph Data
        XL[Excel Files]
    end
    
    ST -->|User Query| LG
    LG -->|Response| ST
    LG -->|Inference Request| BR
    BR -->|API Call| AWS
    AWS -->|Response| BR
    LG -->|Tool Call| MCP
    MCP -->|Read Data| XL
    MCP -->|Excel Data| LG
```

### Component Flow

```mermaid
sequenceDiagram
    participant U as User
    participant ST as Streamlit
    participant LG as LangGraph Agent
    participant BR as Bedrock
    participant MCP as MCP Server
    participant XL as Excel File
    
    U->>ST: Upload Excel file
    ST->>LG: Store file path
    U->>ST: Query config ID
    ST->>LG: Process query
    LG->>BR: Generate plan
    BR-->>LG: Tool call decision
    LG->>MCP: Read Excel data
    MCP->>XL: Read sheets/columns
    XL-->>MCP: Raw data
    MCP-->>LG: Structured data
    LG->>BR: Generate response
    BR-->>LG: Natural language response
    LG-->>ST: Component list
    ST-->>U: Display response
```

## Components and Interfaces

### 1. Streamlit Frontend (`app.py`)

The web interface for user interaction.

**Responsibilities:**
- Display chat interface with message history
- Handle file uploads
- Send queries to the LangGraph agent
- Display responses and loading states

**Interface:**
```python
class StreamlitApp:
    def __init__(self):
        self.chat_history: List[ChatMessage] = []
        self.current_file: Optional[str] = None
    
    def render_chat_interface(self) -> None:
        """Render the main chat UI with input and history."""
        pass
    
    def handle_file_upload(self, uploaded_file: UploadedFile) -> str:
        """Process uploaded Excel file and return path."""
        pass
    
    def send_message(self, user_input: str) -> str:
        """Send user message to agent and return response."""
        pass
```

### 2. LangGraph Agent (`agent.py`)

The core conversational agent built with LangGraph.

**Responsibilities:**
- Process user queries
- Maintain conversation state
- Orchestrate tool calls to MCP server
- Generate responses using Bedrock

**Interface:**
```python
class ExcelChatAgent:
    def __init__(self, bedrock_client: BedrockClient, mcp_client: MCPClient):
        self.bedrock = bedrock_client
        self.mcp = mcp_client
        self.graph: StateGraph = None
    
    def build_graph(self) -> CompiledGraph:
        """Build and compile the LangGraph state graph."""
        pass
    
    def invoke(self, message: str, state: AgentState) -> AgentResponse:
        """Process a user message and return response."""
        pass
```

### 3. Bedrock Client (`bedrock_client.py`)

Client for AWS Bedrock API interactions.

**Responsibilities:**
- Initialize Bedrock runtime client
- Send inference requests to Claude Sonnet 4.5
- Handle API errors and retries

**Interface:**
```python
class BedrockClient:
    def __init__(self, region: str = "us-east-1"):
        self.client: BedrockRuntimeClient = None
        self.model_id: str = "anthropic.claude-sonnet-4-5-20241022-v2:0"
    
    def invoke_model(self, messages: List[Message], tools: List[Tool]) -> ModelResponse:
        """Send messages to Claude and return response."""
        pass
```

### 4. MCP Client (`mcp_client.py`)

Client for communicating with the Excel MCP server.

**Responsibilities:**
- Connect to MCP server
- Execute Excel reading tools
- Parse and return structured data

**Interface:**
```python
class MCPClient:
    def __init__(self, server_command: str):
        self.server_command = server_command
        self.session: ClientSession = None
    
    async def connect(self) -> None:
        """Establish connection to MCP server."""
        pass
    
    async def read_excel(self, file_path: str, sheet_name: Optional[str] = None) -> ExcelData:
        """Read Excel file data via MCP server."""
        pass
    
    async def list_sheets(self, file_path: str) -> List[str]:
        """List all sheets in an Excel file."""
        pass
```

## Data Models

### ChatMessage
```python
@dataclass
class ChatMessage:
    role: Literal["user", "assistant"]
    content: str
    timestamp: datetime
```

### AgentState
```python
class AgentState(TypedDict):
    messages: List[ChatMessage]
    current_file: Optional[str]
    excel_context: Optional[ExcelData]
```

### ExcelData
```python
@dataclass
class ExcelData:
    file_path: str
    sheets: Dict[str, SheetData]
```

### SheetData
```python
@dataclass
class SheetData:
    name: str
    columns: List[str]
    row_count: int
    data: List[Dict[str, Any]]
```

### AgentResponse
```python
@dataclass
class AgentResponse:
    content: str
    tool_calls: Optional[List[ToolCall]] = None
    error: Optional[str] = None
```

### ConfigurationResult
```python
@dataclass
class ConfigurationResult:
    config_id: str
    sheet_name: str
    components: List[str]
    found: bool
```



## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Configuration lookup returns correct components
*For any* Excel file with known configuration data and *for any* valid configuration ID, querying that ID SHALL return exactly the components associated with that configuration in the source data.
**Validates: Requirements 1.1, 1.4**

### Property 2: Invalid configuration IDs are rejected
*For any* Excel file and *for any* configuration ID that does not exist in the file, the query response SHALL indicate the configuration was not found.
**Validates: Requirements 1.2**

### Property 3: Response formatting includes all components
*For any* configuration query result with N components, the formatted response SHALL contain all N component names from the source data.
**Validates: Requirements 1.3**

### Property 4: Large file handling preserves data integrity
*For any* Excel file with up to 10 sheets, 30 columns per sheet, and 2000 rows per sheet, reading the file SHALL return all data without truncation or loss.
**Validates: Requirements 2.1, 2.2, 2.3**

### Property 5: Conversation state is maintained across turns
*For any* sequence of messages in a conversation, the agent state SHALL retain the context from previous messages when processing follow-up queries.
**Validates: Requirements 3.1**

### Property 6: Configuration comparison returns differences
*For any* two valid configuration IDs with known component differences, comparing them SHALL identify all components that differ between the configurations.
**Validates: Requirements 3.2**

### Property 7: MCP errors are reported to user
*For any* MCP server error during file operations, the chatbot response SHALL contain an error message indicating the failure.
**Validates: Requirements 4.2**

### Property 8: Bedrock errors are handled gracefully
*For any* AWS Bedrock API error, the chatbot SHALL return a user-friendly error message without crashing.
**Validates: Requirements 5.2**

### Property 9: Prompts include Excel context
*For any* query when an Excel file is loaded, the prompt sent to Bedrock SHALL include relevant data context from the loaded file.
**Validates: Requirements 5.3**

### Property 10: File loading persists for subsequent queries
*For any* file path specified by the user, subsequent queries SHALL use that file until a new file is specified.
**Validates: Requirements 6.1**

### Property 11: Invalid file paths are reported
*For any* file path that does not exist or is not a valid Excel file, the chatbot SHALL inform the user the file was not found.
**Validates: Requirements 6.3**

### Property 12: Chat history maintains chronological order
*For any* sequence of messages added to the chat, the displayed history SHALL show messages in the order they were added (oldest first).
**Validates: Requirements 7.3**

### Property 13: Query submission returns response
*For any* user query submitted through the frontend, the frontend SHALL display a response from the chatbot.
**Validates: Requirements 7.2**

## Error Handling

### MCP Server Errors
- **Connection failure**: Retry connection up to 3 times with exponential backoff. If all retries fail, display error message to user.
- **File read errors**: Catch exceptions from MCP tools, log the error, and return user-friendly message indicating the file could not be read.
- **Invalid file format**: Detect non-Excel files and inform user to upload a valid .xlsx or .xls file.

### Bedrock API Errors
- **Rate limiting**: Implement exponential backoff with jitter for 429 errors.
- **Service unavailable**: Retry up to 3 times, then inform user the service is temporarily unavailable.
- **Invalid request**: Log the error details and return generic error message to user.

### Data Validation Errors
- **Missing configuration ID**: Prompt user to provide a configuration ID.
- **Configuration not found**: Search all sheets and columns, then inform user if ID doesn't exist.
- **Empty file**: Detect empty Excel files and inform user the file contains no data.

### Frontend Errors
- **File upload failure**: Display error message and allow user to retry upload.
- **Session timeout**: Maintain session state in Streamlit and handle reconnections gracefully.

## Development Environment

### Python Virtual Environment
All development and execution SHALL use a Python virtual environment:

1. **Environment Setup**: Create venv in project root with `python -m venv venv`
2. **Activation**: 
   - Windows: `venv\Scripts\activate`
   - Unix/Mac: `source venv/bin/activate`
3. **Fallback**: If activation fails, use binaries directly from `venv/bin/` (Unix) or `venv/Scripts/` (Windows)
   - Example: `venv/bin/python` instead of `python`
   - Example: `venv/bin/pip` instead of `pip`

### Dependencies
All dependencies SHALL be installed in the virtual environment:
```bash
# Using activated venv
pip install -r requirements.txt

# Or using venv binary directly (fallback)
venv/bin/pip install -r requirements.txt
```

### Running the Application
```bash
# Using activated venv
streamlit run app.py

# Or using venv binary directly (fallback)
venv/bin/streamlit run app.py
```

## Testing Strategy

### Unit Testing
Unit tests will verify individual component behavior:

- **BedrockClient**: Test model invocation with mocked AWS responses
- **MCPClient**: Test connection and tool execution with mocked MCP server
- **Agent state management**: Test state transitions and context retention
- **Data parsing**: Test Excel data parsing and configuration lookup logic

### Property-Based Testing
Property-based tests will use **Hypothesis** library to verify correctness properties across many inputs:

- Generate random Excel data structures with varying sizes
- Generate random configuration IDs (valid and invalid)
- Generate random message sequences for conversation testing
- Verify properties hold across 100+ iterations per test

Each property-based test will be tagged with the format:
`**Feature: excel-chatbot, Property {number}: {property_text}**`

### Integration Testing
Integration tests will verify end-to-end flows:

- Full query flow from Streamlit to Bedrock and back
- MCP server integration with real Excel files
- Multi-turn conversation scenarios

### Test Data Generation
For property-based testing, generators will create:

```python
# Example Hypothesis strategies
@st.composite
def excel_data(draw):
    """Generate random Excel file data."""
    num_sheets = draw(st.integers(min_value=1, max_value=10))
    sheets = {}
    for i in range(num_sheets):
        num_cols = draw(st.integers(min_value=5, max_value=30))
        num_rows = draw(st.integers(min_value=10, max_value=2000))
        sheets[f"Sheet{i}"] = generate_sheet_data(num_cols, num_rows)
    return sheets

@st.composite  
def config_id(draw, excel_data):
    """Generate valid or invalid config ID."""
    valid = draw(st.booleans())
    if valid:
        return draw(st.sampled_from(get_all_config_ids(excel_data)))
    else:
        return draw(st.text(min_size=1, max_size=20))
```
