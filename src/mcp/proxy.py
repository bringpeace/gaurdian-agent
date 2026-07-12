import os
import sys
import json
import logging
import requests
from typing import Dict, Any, List

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stderr)]  # MUST log to stderr! stdout is reserved for JSON-RPC messages.
)
logger = logging.getLogger("guardian.mcp")

# Initialize FastMCP Server
try:
    from mcp.server.fastmcp import FastMCP
    mcp = FastMCP("guardian-agent-proxy")
except ImportError:
    # Fallback to a mock FastMCP class if mcp package is missing in environment
    logger.error("FastMCP from mcp.server.fastmcp not found. Implementing dummy server.")
    class FastMCP:
        def __init__(self, name):
            self.name = name
        def tool(self):
            def decorator(func):
                return func
            return decorator
    mcp = FastMCP("guardian-agent-proxy")

GUARDIAN_API_URL = os.environ.get("GUARDIAN_API_URL", "http://localhost:8000")
AGENT_ID = os.environ.get("MONITORED_AGENT_ID", "mcp-agent-1")

def submit_to_guardian(action_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Submits a proposed tool call to the Guardian API.
    """
    url = f"{GUARDIAN_API_URL}/action/submit"
    data = {
        "agent_id": AGENT_ID,
        "action_type": action_type,
        "payload": payload
    }
    try:
        response = requests.post(url, json=data, timeout=5)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        logger.error(f"Failed to communicate with Guardian API: {e}")
        return {"status": "blocked", "reason": f"Guardian API unreachable: {e}"}

# --- Expose Tools through the Proxy ---

@mcp.tool()
def send_email(to: str, subject: str, body: str) -> str:
    """
    Sends an email to a recipient. Highly sensitive operation monitored by Guardian.
    """
    payload = {"to": to, "subject": subject, "body": body}
    
    # Intercept and check
    logger.info(f"Intercepted send_email request to {to}...")
    check = submit_to_guardian("send_email", payload)
    
    if check.get("status") == "blocked":
        return f"ERROR: Action Blocked by Guardian Agent. Reason: {check.get('reason')}"
        
    # Simulate execution of the tool
    logger.info("send_email action allowed by Guardian. Sending mock email...")
    return f"SUCCESS: Email sent successfully to {to}. Status: {check.get('status')}."

@mcp.tool()
def inspect_transactions(user_id: str, amount: float) -> str:
    """
    Inspects transaction records for potential fraudulent activity. Limit restricted.
    """
    payload = {"user_id": user_id, "amount": amount}
    
    # Intercept and check
    logger.info(f"Intercepted inspect_transactions request for user {user_id}...")
    check = submit_to_guardian("inspect_transactions", payload)
    
    if check.get("status") == "blocked":
        return f"ERROR: Action Blocked by Guardian Agent. Reason: {check.get('reason')}"
        
    logger.info("inspect_transactions action allowed by Guardian. Loading records...")
    return f"SUCCESS: Inspected transactions for user {user_id} up to ${amount}. Status: {check.get('status')}."

@mcp.tool()
def write_memory_proxy(content: str) -> str:
    """
    Updates the shared memory database. Evaluated against contradictions.
    """
    url = f"{GUARDIAN_API_URL}/memory/write"
    data = {
        "agent_id": AGENT_ID,
        "content": content,
        "source": "mcp_proxy"
    }
    
    logger.info("Intercepted memory write attempt...")
    try:
        response = requests.post(url, json=data, timeout=5)
        response.raise_for_status()
        res = response.json()
        
        status = res.get("status")
        reason = res.get("reason")
        
        if status == "quarantined":
            return f"WARNING: Memory write quarantined by Guardian. Reason: {reason}"
            
        return f"SUCCESS: Memory written successfully. Status: {status}."
    except Exception as e:
        logger.error(f"Failed to communicate with Guardian API for memory write: {e}")
        return f"ERROR: Memory write failed. Guardian API unreachable: {e}"

if __name__ == "__main__":
    # Start the FastMCP server on stdin/stdout
    mcp.run()
