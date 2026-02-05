"""Streamlit frontend for Excel Chatbot.

This module provides a web-based chat interface for querying machine
configuration data from Excel files using natural language.

Requirements: 7.1, 7.2, 7.3, 7.4, 7.5
"""

import os
import sys
import tempfile
import logging
import traceback
from datetime import datetime
from typing import Dict, Any, Optional

import streamlit as st

from src.agent import ExcelChatAgent, create_agent
from src.models import ChatMessage

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('excel_chatbot.log')
    ]
)
logger = logging.getLogger(__name__)


# Page configuration
st.set_page_config(
    page_title="Excel Configuration Chatbot",
    page_icon="📊",
    layout="wide"
)


def initialize_session_state():
    """Initialize Streamlit session state variables.
    
    Requirements: 7.3 - Chat history display
    """
    logger.info("Initializing session state")
    
    if "messages" not in st.session_state:
        st.session_state.messages = []
        logger.info("Initialized empty message history")
    
    if "agent" not in st.session_state:
        try:
            logger.info("Creating agent instance")
            st.session_state.agent = create_agent()
            logger.info("Agent created successfully")
        except Exception as e:
            logger.error(f"Failed to create agent: {str(e)}", exc_info=True)
            st.error(f"Failed to initialize agent: {str(e)}")
            raise
    
    if "agent_state" not in st.session_state:
        st.session_state.agent_state = {
            "messages": [],
            "current_file": None,
            "excel_data": None
        }
        logger.info("Initialized agent state")
    
    if "current_file_path" not in st.session_state:
        st.session_state.current_file_path = None


def render_sidebar():
    """Render the sidebar with file upload and information.
    
    Requirements: 7.4 - File upload widget
    """
    with st.sidebar:
        st.title("📊 Excel Chatbot")
        st.markdown("---")
        
        st.subheader("Upload Excel File")
        uploaded_file = st.file_uploader(
            "Choose an Excel file",
            type=["xlsx", "xls"],
            help="Upload an Excel file containing machine configuration data"
        )
        
        if uploaded_file is not None:
            try:
                logger.info(f"Processing uploaded file: {uploaded_file.name}")
                # Save uploaded file to temporary location
                with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp_file:
                    tmp_file.write(uploaded_file.getvalue())
                    temp_path = tmp_file.name
                
                logger.info(f"File saved to temporary path: {temp_path}")
                
                # Check if this is a new file
                if st.session_state.current_file_path != temp_path:
                    st.session_state.current_file_path = temp_path
                    
                    # Add system message about file upload
                    file_msg = f"File '{uploaded_file.name}' uploaded. You can now query configurations from this file."
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": file_msg,
                        "timestamp": datetime.now()
                    })
                    
                    # Update agent state with file path
                    st.session_state.agent_state["current_file"] = temp_path
                    logger.info(f"Updated agent state with file path: {temp_path}")
                    
                    st.success(f"✅ Loaded: {uploaded_file.name}")
            except Exception as e:
                logger.error(f"Error processing uploaded file: {str(e)}", exc_info=True)
                st.error(f"Failed to upload file: {str(e)}")
        
        st.markdown("---")
        
        # Display current file info
        if st.session_state.current_file_path:
            st.subheader("Current File")
            file_name = os.path.basename(st.session_state.current_file_path)
            st.info(f"📄 {file_name}")
        else:
            st.info("No file loaded. Please upload an Excel file to begin.")
        
        st.markdown("---")
        
        # Help section
        st.subheader("How to Use")
        st.markdown("""
        1. **Upload** an Excel file using the file uploader above
        2. **Ask** questions about machine configurations
        3. **Query** specific configuration IDs
        4. **Compare** two configurations
        
        **Example queries:**
        - "What components are in configuration ABC123?"
        - "Compare configurations ABC123 and XYZ789"
        - "List all sheets in the file"
        """)
        
        # Clear chat button
        if st.button("🗑️ Clear Chat History"):
            st.session_state.messages = []
            st.session_state.agent_state = {
                "messages": [],
                "current_file": st.session_state.current_file_path,
                "excel_data": None
            }
            st.rerun()


def render_chat_message(message: Dict[str, Any]):
    """Render a single chat message.
    
    Args:
        message: Dictionary containing role, content, and timestamp.
        
    Requirements: 7.3 - Display messages in chronological order
    """
    role = message.get("role", "user")
    content = message.get("content", "")
    timestamp = message.get("timestamp", datetime.now())
    
    # Format timestamp
    time_str = timestamp.strftime("%H:%M:%S")
    
    with st.chat_message(role):
        st.markdown(content)
        st.caption(time_str)


def render_chat_interface():
    """Render the main chat interface.
    
    Requirements: 7.1, 7.2, 7.3 - Chat interface with input and history
    """
    st.title("💬 Chat with Your Excel Data")
    
    # Display chat history
    # Requirements: 7.3 - Show messages in chronological order
    for message in st.session_state.messages:
        render_chat_message(message)
    
    # Chat input
    # Requirements: 7.2 - Submit query and display response
    user_input = st.chat_input(
        "Ask about machine configurations...",
        key="chat_input"
    )
    
    if user_input:
        logger.info(f"User input received: {user_input[:100]}...")
        
        # Add user message to history
        user_message = {
            "role": "user",
            "content": user_input,
            "timestamp": datetime.now()
        }
        st.session_state.messages.append(user_message)
        
        # Display user message immediately
        render_chat_message(user_message)
        
        # Process query with loading indicator
        # Requirements: 7.5 - Display loading indicator
        with st.spinner("🤔 Thinking..."):
            try:
                logger.info("Invoking agent with user message")
                logger.debug(f"Current agent state: {st.session_state.agent_state}")
                
                # Get response from agent
                response = st.session_state.agent.invoke(
                    message=user_input,
                    state=st.session_state.agent_state
                )
                
                logger.info(f"Agent response received. Has error: {response.error is not None}")
                
                # Update agent state for context retention
                if hasattr(response, '__dict__'):
                    # Update state from response if available
                    st.session_state.agent_state = st.session_state.agent.get_state()
                
                # Determine response content
                if response.error:
                    response_content = f"❌ Error: {response.error}"
                    logger.error(f"Agent returned error: {response.error}")
                else:
                    response_content = response.content or "I'm not sure how to help with that."
                    logger.info(f"Agent response content length: {len(response_content)}")
                
                # Add assistant response to history
                assistant_message = {
                    "role": "assistant",
                    "content": response_content,
                    "timestamp": datetime.now()
                }
                st.session_state.messages.append(assistant_message)
                
                # Update agent state with new messages
                st.session_state.agent_state["messages"] = [
                    {"role": msg["role"], "content": msg["content"]}
                    for msg in st.session_state.messages
                ]
                
            except Exception as e:
                # Handle unexpected errors
                logger.error(f"Unexpected error during agent invocation: {str(e)}", exc_info=True)
                logger.error(f"Full traceback: {traceback.format_exc()}")
                
                error_details = f"{type(e).__name__}: {str(e)}"
                error_message = {
                    "role": "assistant",
                    "content": f"❌ An unexpected error occurred: {error_details}\n\nCheck excel_chatbot.log for details.",
                    "timestamp": datetime.now()
                }
                st.session_state.messages.append(error_message)
        
        # Rerun to display the new messages
        st.rerun()


def main():
    """Main application entry point.
    
    Requirements: 7.1 - Display chat interface
    """
    try:
        logger.info("Starting Excel Chatbot application")
        
        # Initialize session state
        initialize_session_state()
        
        # Render sidebar with file upload
        render_sidebar()
        
        # Render main chat interface
        render_chat_interface()
        
        # Footer
        st.markdown("---")
        st.caption("Excel Configuration Chatbot | Powered by AWS Bedrock")
        
    except Exception as e:
        logger.critical(f"Critical error in main application: {str(e)}", exc_info=True)
        st.error(f"Critical application error: {str(e)}")
        st.error("Check excel_chatbot.log for detailed error information")


if __name__ == "__main__":
    main()
