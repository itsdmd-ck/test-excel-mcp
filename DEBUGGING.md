# Debugging Guide

## Logging

The application now has comprehensive logging to help debug issues. Logs are written to:

1. **Console** (stdout) - visible in terminal
2. **File** (`excel_chatbot.log`) - persistent log file in project root

### Log Levels

- **INFO**: Normal operation events (startup, requests, responses)
- **WARNING**: Recoverable issues (retries, minor errors)
- **ERROR**: Errors that prevent operations
- **DEBUG**: Detailed diagnostic information

### What Gets Logged

#### Application Startup (`app.py`)
- Session state initialization
- Agent creation
- File uploads
- User messages and responses

#### Agent Operations (`src/agent.py`)
- Agent initialization
- Message processing
- LangGraph workflow execution
- Tool calls and results

#### Bedrock Client (`src/bedrock_client.py`)
- Client initialization
- Model invocations
- API responses
- Retry attempts
- Error details

#### MCP Client (`src/mcp_client.py`)
- MCP server startup
- Session initialization
- Excel file operations
- Sheet reading
- Connection errors

## Viewing Logs

### Real-time Console Logs
When running the app, logs appear in your terminal:
```bash
venv\Scripts\streamlit run app.py
```

### Log File
Check the persistent log file:
```bash
type excel_chatbot.log        # Windows
# or
cat excel_chatbot.log          # Unix/Mac
```

### Tail the log file (watch in real-time):
```bash
Get-Content excel_chatbot.log -Wait -Tail 50    # PowerShell
# or
tail -f excel_chatbot.log                        # Unix/Mac
```

## Common Issues and Log Patterns

### AWS Credentials Not Configured
```
ERROR - Failed to create Bedrock client: ...
ERROR - NoCredentialsError: Unable to locate credentials
```
**Solution**: Check your `.env` file has valid AWS credentials

### MCP Server Not Starting
```
ERROR - Failed to connect to MCP server: ...
ERROR - FileNotFoundError: [Errno 2] No such file or directory: 'npx'
```
**Solution**: Install Node.js (npx comes with it)

### Model Not Available
```
ERROR - Bedrock API error: ValidationException - The provided model identifier is invalid
```
**Solution**: Check `BEDROCK_MODEL_ID` in `.env` file

### Rate Limiting
```
WARNING - ClientError on attempt 1: ThrottlingException
INFO - Retrying after X seconds...
```
**Solution**: Wait a moment, the app will retry automatically

### File Not Found
```
ERROR - File not found: /path/to/file.xlsx
```
**Solution**: Check the file path is correct and file exists

## Increasing Log Detail

To see more detailed DEBUG logs, edit `app.py` and change:
```python
logging.basicConfig(
    level=logging.DEBUG,  # Changed from INFO
    ...
)
```

## Clearing Old Logs

Delete the log file to start fresh:
```bash
del excel_chatbot.log    # Windows
# or
rm excel_chatbot.log     # Unix/Mac
```
