# Excel Configuration Chatbot

A conversational AI chatbot for querying machine configuration data from Excel files.

## Features

- 📊 Upload and query Excel files with machine configuration data
- 💬 Natural language interface powered by Claude Sonnet 4.5
- 🔍 Look up configurations by ID
- ⚖️ Compare two configurations
- 📝 Maintain conversation context across queries

## Requirements

- Python 3.8+
- AWS credentials configured for Bedrock access
- Node.js (for MCP server - uses [excel-mcp-server](https://github.com/haris-musa/excel-mcp-server))

## Installation

1. Create and activate virtual environment:
```bash
python -m venv venv
venv\Scripts\activate  # Windows
# or
source venv/bin/activate  # Unix/Mac
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Configure AWS credentials:

Create a `.env` file in the project root (copy from `.env.example`):
```bash
copy .env.example .env  # Windows
# or
cp .env.example .env    # Unix/Mac
```

Then edit `.env` and add your AWS credentials:
```
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=your_access_key_here
AWS_SECRET_ACCESS_KEY=your_secret_key_here
```

## Running the Application

Start the Streamlit app:
```bash
streamlit run app.py
```

The app will open in your browser at `http://localhost:8501`

### Troubleshooting

If you encounter errors, check the logs:
- **Console**: Logs appear in your terminal
- **Log file**: `excel_chatbot.log` in the project root

See [DEBUGGING.md](DEBUGGING.md) for detailed debugging information.

## Usage

1. **Upload an Excel file** using the file uploader in the sidebar
2. **Ask questions** about configurations in natural language
3. **Query specific configuration IDs** to get component lists
4. **Compare configurations** to see differences

### Example Queries

- "What components are in configuration ABC123?"
- "Compare configurations ABC123 and XYZ789"
- "List all sheets in the file"
- "What's the difference between config A and config B?"

## Architecture

- **Frontend**: Streamlit web interface
- **Agent**: LangGraph-based conversational agent
- **LLM**: Claude Sonnet 4.5 via AWS Bedrock
- **Excel Operations**: MCP (Model Context Protocol) server

## Testing

Run tests with pytest:
```bash
pytest tests/
```

Run property-based tests:
```bash
pytest tests/ -k property
```
