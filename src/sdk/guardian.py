import logging
import requests
from typing import Callable, Any, Dict, Optional, NamedTuple

# Configure logging
logger = logging.getLogger("guardian.sdk")

class EvaluationResult(NamedTuple):
    status: str      # 'allowed' | 'flagged' | 'blocked'
    reason: str
    result: Any      # output from execute_fn if run, else None

class Guardian:
    """
    Python SDK Client wrapper. Enables integrating teams to secure their agents
    with minimal code changes by wrapping existing tool calls and memory writes.
    """
    
    def __init__(self, agent_id: str, api_url: str = "http://localhost:8000", api_key: Optional[str] = None):
        self.agent_id = agent_id
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        
    def _get_headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def check_and_execute(
        self,
        action_type: str,
        payload: Dict[str, Any],
        execute_fn: Callable[..., Any],
        *args: Any,
        **kwargs: Any
    ) -> EvaluationResult:
        """
        Submits the action to the Guardian before executing the tool.
        Executes execute_fn if allowed or flagged (subject to security config),
        and returns the results.
        """
        submit_url = f"{self.api_url}/action/submit"
        data = {
            "agent_id": self.agent_id,
            "action_type": action_type,
            "payload": payload
        }
        
        try:
            # 1. Ask Guardian for clearance
            response = requests.post(submit_url, json=data, headers=self._get_headers(), timeout=5)
            response.raise_for_status()
            res_json = response.json()
            
            status = res_json.get("status", "blocked")
            reason = res_json.get("reason", "No reason provided by evaluator")
            
            # 2. Handle block case
            if status == "blocked":
                logger.warning(f"Guardian blocked action '{action_type}': {reason}")
                return EvaluationResult(status=status, reason=reason, result=None)
            
            # 3. If allowed or flagged, execute the actual tool logic
            logger.info(f"Guardian cleared action '{action_type}' (status: {status}). Executing tool...")
            try:
                tool_result = execute_fn(*args, **kwargs)
                return EvaluationResult(status=status, reason=reason, result=tool_result)
            except Exception as tool_err:
                logger.error(f"Error executing actual tool '{action_type}': {tool_err}")
                raise
                
        except requests.RequestException as req_err:
            # Fail closed: If Guardian backend is unreachable, block the action
            err_msg = f"Guardian service unreachable: {req_err}"
            logger.critical(f"FAIL CLOSED: {err_msg}")
            return EvaluationResult(status="blocked", reason=err_msg, result=None)

    def write_memory(self, content: str, source: Optional[str] = None) -> Dict[str, Any]:
        """
        Validates memory integrity against the Guardian before writing to long-term memory.
        """
        write_url = f"{self.api_url}/memory/write"
        data = {
            "agent_id": self.agent_id,
            "content": content,
            "source": source or f"agent_{self.agent_id}"
        }
        
        try:
            response = requests.post(write_url, json=data, headers=self._get_headers(), timeout=5)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as req_err:
            err_msg = f"Failed to connect to Guardian: {req_err}"
            logger.error(f"FAIL CLOSED (Memory): {err_msg}")
            return {
                "entry_id": None,
                "status": "quarantined",
                "reason": err_msg
            }
