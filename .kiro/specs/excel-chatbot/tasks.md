# Implementation Plan

- [x] 1. Set up project structure and environment






  - [x] 1.1 Create project directory structure and virtual environment

    - Create `src/`, `tests/` directories
    - Create Python venv with `python -m venv venv`
    - Create `requirements.txt` with dependencies: langgraph, streamlit, boto3, mcp, hypothesis, pytest, openpyxl
    - Install dependencies using venv pip
    - _Requirements: 4.1, 5.1, 7.1_


  - [x] 1.2 Create configuration module

    - Create `src/config.py` with settings for Bedrock region, model ID, MCP server command
    - Use environment variables for sensitive configuration
    - _Requirements: 5.1_


- [x] 2. Implement Bedrock client





  - [x] 2.1 Create Bedrock client module

    - Create `src/bedrock_client.py` with BedrockClient class
    - Implement `invoke_model()` method for Claude Sonnet 4.5
    - Add error handling for API errors with retry logic
    - _Requirements: 5.1, 5.2_

  - [ ]* 2.2 Write property test for Bedrock error handling
    - **Property 8: Bedrock errors are handled gracefully**
    - **Validates: Requirements 5.2**

- [x] 3. Implement MCP client






  - [x] 3.1 Create MCP client module

    - Create `src/mcp_client.py` with MCPClient class
    - Implement `connect()` method to establish MCP server connection
    - Implement `read_excel()` and `list_sheets()` methods
    - Add error handling for connection and file read errors
    - _Requirements: 4.1, 4.2, 4.3_

  - [ ]* 3.2 Write property test for MCP error handling
    - **Property 7: MCP errors are reported to user**
    - **Validates: Requirements 4.2**

  - [ ]* 3.3 Write property test for large file handling
    - **Property 4: Large file handling preserves data integrity**
    - **Validates: Requirements 2.1, 2.2, 2.3**


- [x] 4. Implement data models





  - [x] 4.1 Create data models module

    - Create `src/models.py` with ChatMessage, AgentState, ExcelData, SheetData, AgentResponse, ConfigurationResult dataclasses
    - Add type hints and validation
    - _Requirements: 1.1, 1.3, 3.1_


- [x] 5. Implement configuration lookup logic





  - [x] 5.1 Create Excel query module

    - Create `src/excel_query.py` with functions to search for config IDs across sheets
    - Implement `find_configuration()` to locate config ID in Excel data
    - Implement `get_components()` to extract component list for a config
    - Implement `compare_configurations()` for comparing two configs
    - _Requirements: 1.1, 1.2, 1.4, 3.2_

  - [ ]* 5.2 Write property test for configuration lookup
    - **Property 1: Configuration lookup returns correct components**
    - **Validates: Requirements 1.1, 1.4**

  - [ ]* 5.3 Write property test for invalid configuration handling
    - **Property 2: Invalid configuration IDs are rejected**
    - **Validates: Requirements 1.2**

  - [ ]* 5.4 Write property test for response formatting
    - **Property 3: Response formatting includes all components**
    - **Validates: Requirements 1.3**

  - [ ]* 5.5 Write property test for configuration comparison
    - **Property 6: Configuration comparison returns differences**
    - **Validates: Requirements 3.2**


- [x] 6. Checkpoint - Ensure all tests pass




  - Ensure all tests pass, ask the user if questions arise.

- [-] 7. Implement LangGraph agent




  - [x] 7.1 Create agent module



    - Create `src/agent.py` with ExcelChatAgent class
    - Define AgentState TypedDict for graph state
    - Implement `build_graph()` to create LangGraph state graph with nodes for processing, tool calling, and response generation
    - Implement `invoke()` method to process user messages
    - Wire up Bedrock client and MCP client as tools
    - _Requirements: 1.1, 3.1, 4.1, 5.1, 5.3, 6.1_

  - [ ]* 7.2 Write property test for conversation state
    - **Property 5: Conversation state is maintained across turns**
    - **Validates: Requirements 3.1**

  - [ ]* 7.3 Write property test for prompt context
    - **Property 9: Prompts include Excel context**
    - **Validates: Requirements 5.3**

  - [ ]* 7.4 Write property test for file persistence
    - **Property 10: File loading persists for subsequent queries**
    - **Validates: Requirements 6.1**

  - [ ]* 7.5 Write property test for invalid file paths
    - **Property 11: Invalid file paths are reported**
    - **Validates: Requirements 6.3**

- [ ] 8. Implement Streamlit frontend

  - [x] 8.1 Create Streamlit app





    - Create `app.py` with main Streamlit application
    - Implement chat interface with st.chat_input and st.chat_message
    - Implement file upload widget with st.file_uploader
    - Implement message history display using st.session_state
    - Add loading spinner during query processing
    - Wire up to LangGraph agent
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

  - [ ]* 8.2 Write property test for chat history ordering
    - **Property 12: Chat history maintains chronological order**
    - **Validates: Requirements 7.3**

  - [ ]* 8.3 Write property test for query response
    - **Property 13: Query submission returns response**
    - **Validates: Requirements 7.2**

- [ ] 9. Final Checkpoint - Ensure all tests pass

  - Ensure all tests pass, ask the user if questions arise.
