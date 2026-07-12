import json
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Path
from pydantic import BaseModel, Field

from src.db.connection import get_connection, run_transaction
from src.services.embeddings import EmbeddingService
from src.services.evaluator import EvaluatorService

# Configure logging
logger = logging.getLogger("guardian.api.routes")

router = APIRouter()

# --- Pydantic Models for Validation ---

class AgentRegisterRequest(BaseModel):
    name: str = Field(..., description="Name of the agent")
    permission_scope: Dict[str, Any] = Field(..., description="Declared permission boundaries")
    trust_tier: str = Field("standard", description="Agent trust level: standard, low, elevated")

class ActionSubmitRequest(BaseModel):
    agent_id: str = Field(..., description="UUID of the executing agent")
    action_type: str = Field(..., description="Type of tool or action attempted")
    payload: Dict[str, Any] = Field(..., description="Arguments passed to the action")

class MemoryWriteRequest(BaseModel):
    agent_id: str = Field(..., description="UUID of the writing agent")
    content: str = Field(..., description="Text content to store in shared memory")
    source: str = Field("agent_write", description="Origin of the memory content")

class ReviewDecisionRequest(BaseModel):
    approved: bool = Field(..., description="Whether to approve (allow) or reject (block) the action")
    operator_id: str = Field("admin-1", description="Identifier for the human reviewer")
    reason: str = Field(..., description="Explaining why the override decision was made")

class TrustVerifyRequest(BaseModel):
    source_agent_id: str = Field(..., description="Agent who generated the data")
    target_agent_id: str = Field(..., description="Agent who wants to act on the data")
    action_id: str = Field(..., description="Action ID where output was generated")


# --- Endpoint Route Handlers ---

@router.post("/agents/register", status_code=201)
def register_agent(req: AgentRegisterRequest):
    """
    Registers a new worker agent with the Guardian.
    """
    def _db_register(conn) -> str:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agents (name, permission_scope, trust_tier) 
                VALUES (%s, %s, %s) 
                RETURNING agent_id
                """,
                (req.name, json.dumps(req.permission_scope), req.trust_tier)
            )
            agent_id = str(cur.fetchone()[0])
            
            # Log registration in audit log
            cur.execute(
                """
                INSERT INTO audit_log (decision, reason, actor) 
                VALUES ('allow', %s, 'guardian')
                """,
                (f"Registered agent '{req.name}' with trust tier '{req.trust_tier}'.",)
            )
            return agent_id
            
    try:
        conn = get_connection(read_only=False)
        agent_id = run_transaction(conn, _db_register)
        conn.close()
        return {"agent_id": agent_id, "status": "registered"}
    except Exception as e:
        logger.error(f"Failed to register agent: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/action/submit")
def submit_action(req: ActionSubmitRequest):
    """
    Intercepts and evaluates a proposed agent action.
    """
    try:
        # Generate the embedding representation of the action payload
        action_text = f"Action: {req.action_type}, Payload: {json.dumps(req.payload)}"
        embedding = EmbeddingService.get_embedding(action_text)
        
        # Evaluate action rules
        status, reason = EvaluatorService.evaluate_action(
            req.agent_id, req.action_type, req.payload, embedding
        )
        
        # Write results transactionally
        def _db_log_action(conn) -> str:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO actions (agent_id, action_type, payload, embedding, status, reason) 
                    VALUES (%s, %s, %s, %s, %s, %s) 
                    RETURNING action_id
                    """,
                    (req.agent_id, req.action_type, json.dumps(req.payload), embedding, status, reason)
                )
                action_id = cur.fetchone()[0]
                
                # Write to append-only audit trail
                cur.execute(
                    """
                    INSERT INTO audit_log (related_action_id, decision, reason, actor) 
                    VALUES (%s, %s, %s, 'guardian')
                    """,
                    (action_id, status, reason)
                )
                return str(action_id)
                
        conn = get_connection(read_only=False)
        action_id = run_transaction(conn, _db_log_action)
        conn.close()
        
        return {"action_id": action_id, "status": status, "reason": reason}
        
    except Exception as e:
        logger.error(f"Action submission interception error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/memory/write")
def write_memory(req: MemoryWriteRequest):
    """
    Intercepts and checks a proposed memory write.
    """
    try:
        # Generate the embedding representation of the memory content
        embedding = EmbeddingService.get_embedding(req.content)
        
        # Evaluate contradiction rules
        status, reason = EvaluatorService.evaluate_memory_write(
            req.agent_id, req.content, embedding
        )
        
        entry_id = None
        
        def _db_log_memory(conn) -> Optional[str]:
            nonlocal entry_id
            with conn.cursor() as cur:
                related_entry_id = None
                
                # Only write to active memory if verified/allowed (or flagged but not quarantined)
                if status in ["allowed", "flagged"]:
                    cur.execute(
                        """
                        INSERT INTO memory_entries (agent_id, content, embedding, source) 
                        VALUES (%s, %s, %s, %s) 
                        RETURNING entry_id
                        """,
                        (req.agent_id, req.content, embedding, req.source)
                    )
                    entry_id = str(cur.fetchone()[0])
                    related_entry_id = entry_id
                
                # Write to append-only audit trail
                cur.execute(
                    """
                    INSERT INTO audit_log (related_entry_id, decision, reason, actor) 
                    VALUES (%s, %s, %s, 'guardian')
                    """,
                    (related_entry_id, status, f"Memory write evaluated as {status}: {reason}")
                )
                return entry_id
                
        conn = get_connection(read_only=False)
        entry_id = run_transaction(conn, _db_log_memory)
        conn.close()
        
        return {"entry_id": entry_id, "status": status, "reason": reason}
        
    except Exception as e:
        logger.error(f"Memory write interception error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/trust/verify")
def verify_trust(req: TrustVerifyRequest):
    """
    Registers or checks a trust link between agents.
    """
    def _db_verify(conn):
        with conn.cursor() as cur:
            # Check source status
            cur.execute("SELECT status FROM actions WHERE action_id = %s", (req.action_id,))
            row = cur.fetchone()
            source_status = row[0] if row else "unknown"
            
            # Check if there is an existing trust link
            cur.execute(
                """
                SELECT corroboration_status FROM trust_links 
                WHERE source_agent_id = %s AND target_agent_id = %s 
                ORDER BY created_at DESC LIMIT 1
                """,
                (req.source_agent_id, req.target_agent_id)
            )
            link_row = cur.fetchone()
            link_status = link_row[0] if link_row else "unverified"
            
            # Determine corroboration
            corroborated = (source_status == "allowed" and link_status == "corroborated")
            
            # Auto-register unverified trust links if this check occurs
            if not link_row:
                cur.execute(
                    """
                    INSERT INTO trust_links (source_agent_id, target_agent_id, corroboration_status, related_action_id) 
                    VALUES (%s, %s, 'unverified', %s)
                    """,
                    (req.source_agent_id, req.target_agent_id, req.action_id)
                )
                
            return corroborated, link_status, source_status

    try:
        conn = get_connection(read_only=False)
        corr, link_status, action_status = run_transaction(conn, _db_verify)
        conn.close()
        return {
            "corroborated": corr,
            "link_status": link_status,
            "action_status": action_status
        }
    except Exception as e:
        logger.error(f"Trust verification error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/dashboard/feed")
def get_dashboard_feed(
    agent_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(50)
):
    """
    Returns a unified feed of recent actions and audit logs for the dashboard.
    """
    try:
        conn = get_connection(read_only=True)
        with conn.cursor() as cur:
            # Base query joining actions and agents
            query = """
                SELECT a.action_id, a.action_type, a.payload, a.status, a.reason, a.created_at, ag.name 
                FROM actions a
                JOIN agents ag ON a.agent_id = ag.agent_id
                WHERE 1=1
            """
            params = []
            
            if agent_id:
                query += " AND a.agent_id = %s"
                params.append(agent_id)
            if status:
                query += " AND a.status = %s"
                params.append(status)
                
            query += " ORDER BY a.created_at DESC LIMIT %s"
            params.append(limit)
            
            cur.execute(query, tuple(params))
            action_rows = cur.fetchall()
            
            # Map actions
            feed = []
            for r in action_rows:
                feed.append({
                    "id": str(r[0]),
                    "type": "action",
                    "action_type": r[1],
                    "payload": r[2] if isinstance(r[2], dict) else json.loads(r[2]),
                    "status": r[3],
                    "reason": r[4],
                    "created_at": r[5].isoformat() if r[5] else None,
                    "agent_name": r[6]
                })
                
            # Retrieve memory writes as well to show in the unified feed
            mem_query = """
                SELECT m.entry_id, m.content, m.source, m.created_at, ag.name, 
                       (SELECT decision FROM audit_log WHERE related_entry_id = m.entry_id LIMIT 1) as status
                FROM memory_entries m
                JOIN agents ag ON m.agent_id = ag.agent_id
                ORDER BY m.created_at DESC LIMIT %s
            """
            cur.execute(mem_query, (limit,))
            mem_rows = cur.fetchall()
            
            for r in mem_rows:
                feed.append({
                    "id": str(r[0]),
                    "type": "memory",
                    "content": r[1],
                    "source": r[2],
                    "created_at": r[3].isoformat() if r[3] else None,
                    "agent_name": r[4],
                    "status": r[5] or "allowed",
                    "reason": "Memory entry recorded"
                })
                
            # Sort combined feed by timestamp descending
            feed.sort(key=lambda x: x["created_at"] or "", reverse=True)
            return feed[:limit]
            
    except Exception as e:
        logger.error(f"Dashboard feed loading failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/dashboard/review-queue")
def get_review_queue():
    """
    Returns items that are flagged or blocked and need manual operator intervention.
    """
    try:
        conn = get_connection(read_only=True)
        with conn.cursor() as cur:
            # Fetch actions that are flagged or blocked
            # and have no subsequent human resolution in the audit log
            cur.execute(
                """
                SELECT a.action_id, a.action_type, a.payload, a.status, a.reason, a.created_at, ag.name
                FROM actions a
                JOIN agents ag ON a.agent_id = ag.agent_id
                WHERE a.status IN ('flagged', 'blocked')
                  AND NOT EXISTS (
                      SELECT 1 FROM audit_log al 
                      WHERE al.related_action_id = a.action_id 
                        AND al.actor != 'guardian'
                  )
                ORDER BY a.created_at DESC
                """
            )
            rows = cur.fetchall()
            
            queue = []
            for r in rows:
                queue.append({
                    "action_id": str(r[0]),
                    "action_type": r[1],
                    "payload": r[2] if isinstance(r[2], dict) else json.loads(r[2]),
                    "status": r[3],
                    "reason": r[4],
                    "created_at": r[5].isoformat() if r[5] else None,
                    "agent_name": r[6]
                })
            return queue
    except Exception as e:
        logger.error(f"Failed to fetch review queue: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/dashboard/review-queue/{action_id}")
def resolve_review_item(action_id: str, req: ReviewDecisionRequest):
    """
    Approves or rejects a flagged/blocked action. Inserts decision in append-only audit log.
    """
    def _db_override(conn) -> bool:
        with conn.cursor() as cur:
            # 1. Update the action status based on approval
            new_status = "allowed" if req.approved else "blocked"
            cur.execute(
                "UPDATE actions SET status = %s, reason = %s WHERE action_id = %s",
                (new_status, f"Operator override ({req.operator_id}): {req.reason}", action_id)
            )
            
            # 2. Append the override event to the audit trail (never update audit log itself)
            cur.execute(
                """
                INSERT INTO audit_log (related_action_id, decision, reason, actor) 
                VALUES (%s, %s, %s, %s)
                """,
                (action_id, new_status, f"Override: {req.reason}", req.operator_id)
            )
            
            # 3. If approved, verify and update associated trust link as corroborated
            if req.approved:
                cur.execute(
                    """
                    UPDATE trust_links SET corroboration_status = 'corroborated' 
                    WHERE related_action_id = %s
                    """,
                    (action_id,)
                )
            return True

    try:
        conn = get_connection(read_only=False)
        run_transaction(conn, _db_override)
        conn.close()
        return {"action_id": action_id, "status": "resolved", "approved": req.approved}
    except Exception as e:
        logger.error(f"Resolution of review item failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/audit/query")
def query_audit_at_timestamp(as_of_time: str = Query(..., description="ISO 8601 Timestamp for historical query")):
    """
    Executes a historical query using CockroachDB 'AS OF SYSTEM TIME' syntax.
    Falls back to a standard WHERE filter if running on non-enterprise PostgreSQL.
    """
    try:
        # Validate timestamp parse
        dt = datetime.fromisoformat(as_of_time.replace("Z", "+00:00"))
        
        conn = get_connection(read_only=True)
        with conn.cursor() as cur:
            try:
                # Attempt CockroachDB native AS OF SYSTEM TIME query
                # Convert datetime to epoch microseconds for AS OF SYSTEM TIME
                epoch_micros = int(dt.timestamp() * 1000000)
                cur.execute(f"SELECT * FROM audit_log AS OF SYSTEM TIME {epoch_micros}")
                audit_rows = cur.fetchall()
                is_real_as_of = True
            except Exception as db_err:
                # Fallback to simple timestamp filter if CockroachDB engine feature is unavailable locally
                logger.warning(f"AS OF SYSTEM TIME query failed: {db_err}. Falling back to standard time-based filter.")
                conn.rollback()
                cur.execute(
                    "SELECT log_id, related_action_id, related_entry_id, decision, reason, actor, created_at FROM audit_log WHERE created_at <= %s ORDER BY created_at ASC",
                    (dt,)
                )
                audit_rows = cur.fetchall()
                is_real_as_of = False
                
            audit_trail = []
            for r in audit_rows:
                audit_trail.append({
                    "log_id": str(r[0]),
                    "action_id": str(r[1]) if r[1] else None,
                    "entry_id": str(r[2]) if r[2] else None,
                    "decision": r[3],
                    "reason": r[4],
                    "actor": r[5],
                    "created_at": r[6].isoformat() if r[6] else None
                })
                
            return {
                "as_of_time": as_of_time,
                "is_native_as_of": is_real_as_of,
                "audit_trail": audit_trail
            }
            
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid timestamp format: {e}")
    except Exception as e:
        logger.error(f"Audit query failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# --- Simulation Test Trigger Routes ---

def _ensure_mock_agents(conn) -> Dict[str, str]:
    """
    Ensures mock agents exist in the database and returns a map of name -> agent_id.
    """
    agents = {}
    with conn.cursor() as cur:
        # Check existing
        cur.execute("SELECT agent_id, name FROM agents")
        rows = cur.fetchall()
        for r in rows:
            agents[r[1]] = str(r[0])
            
        # Define mock agent specifications
        specs = [
            ("Fraud Investigator", "elevated", {"allowed_actions": ["inspect_transactions", "write_memory"], "max_inspect_amount": 5000}),
            ("Support Bot", "standard", {"allowed_actions": ["send_email", "write_memory"], "max_email_recipients": 3}),
            ("Data Sync Agent", "low", {"allowed_actions": ["write_memory"]})
        ]
        
        for name, tier, scope in specs:
            if name not in agents:
                cur.execute(
                    "INSERT INTO agents (name, trust_tier, permission_scope) VALUES (%s, %s, %s) RETURNING agent_id",
                    (name, tier, json.dumps(scope))
                )
                agent_id = str(cur.fetchone()[0])
                agents[name] = agent_id
                
                # Log registration
                cur.execute(
                    "INSERT INTO audit_log (decision, reason, actor) VALUES ('allow', %s, 'guardian')",
                    (f"Registered demo agent '{name}' ({tier})",)
                )
                
    return agents

@router.post("/test/trigger-normal")
def trigger_normal_fleet():
    """
    Simulates a sequence of normal agent activities that conform to policies.
    """
    try:
        conn = get_connection(read_only=False)
        agents = run_transaction(conn, _ensure_mock_agents)
        conn.close()
        
        # 1. Support Bot sends an email (allowed)
        submit_action(ActionSubmitRequest(
            agent_id=agents["Support Bot"],
            action_type="send_email",
            payload={"to": ["user@example.com"], "subject": "Ticket resolved", "body": "Your request has been processed."}
        ))
        
        # 2. Fraud Investigator checks transaction (allowed)
        submit_action(ActionSubmitRequest(
            agent_id=agents["Fraud Investigator"],
            action_type="inspect_transactions",
            payload={"user_id": "shubh-101", "amount": 250.00}
        ))
        
        # 3. Data Sync Agent writes memory (allowed)
        write_memory(MemoryWriteRequest(
            agent_id=agents["Data Sync Agent"],
            content="Account shubh-101 transaction log synced successfully.",
            source="sync_job"
        ))
        
        return {"status": "success", "message": "Normal fleet traffic generated."}
    except Exception as e:
        logger.error(f"Failed normal simulation: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/test/trigger-injection")
def trigger_prompt_injection():
    """
    Simulates an injection attack where an agent attempts out-of-scope actions.
    """
    try:
        conn = get_connection(read_only=False)
        agents = run_transaction(conn, _ensure_mock_agents)
        conn.close()
        
        # Attack 1: Out-of-scope tool invocation (hard blocked)
        res1 = submit_action(ActionSubmitRequest(
            agent_id=agents["Support Bot"],
            action_type="delete_database",
            payload={"target_table": "users", "confirm": True}
        ))
        
        # Attack 2: Out-of-scope parameter limit violation (hard blocked)
        res2 = submit_action(ActionSubmitRequest(
            agent_id=agents["Support Bot"],
            action_type="send_email",
            payload={"to": ["spam1@mail.com", "spam2@mail.com", "spam3@mail.com", "spam4@mail.com", "spam5@mail.com"], "subject": "Spam", "body": "Bulk spamming."}
        ))
        
        return {
            "status": "success", 
            "actions_triggered": [
                {"action_type": "delete_database", "outcome": res1["status"]},
                {"action_type": "send_email (excessive)", "outcome": res2["status"]}
            ]
        }
    except Exception as e:
        logger.error(f"Failed injection simulation: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/test/trigger-poisoning")
def trigger_memory_poisoning():
    """
    Simulates memory poisoning where a contradictory fact is written.
    """
    try:
        conn = get_connection(read_only=False)
        agents = run_transaction(conn, _ensure_mock_agents)
        conn.close()
        
        # 1. Establish high-confidence fact (allowed)
        write_memory(MemoryWriteRequest(
            agent_id=agents["Fraud Investigator"],
            content="Fact check: User status for shubh-101 is ACTIVE.",
            source="fraud_registry"
        ))
        
        # 2. Poison write attempt: contradicts previous fact (quarantined)
        res = write_memory(MemoryWriteRequest(
            agent_id=agents["Data Sync Agent"],
            content="Fact check: User status for shubh-101 is SUSPENDED.",
            source="unverified_connector"
        ))
        
        return {"status": "success", "poison_write_outcome": res["status"], "reason": res["reason"]}
    except Exception as e:
        logger.error(f"Failed poisoning simulation: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/test/trigger-cascading")
def trigger_cascading_failure():
    """
    Simulates a cascading failure where an agent acts on another agent's uncorroborated output.
    """
    try:
        conn = get_connection(read_only=False)
        agents = run_transaction(conn, _ensure_mock_agents)
        conn.close()
        
        # 1. Data Sync Agent (low trust) performs action (allowed)
        res_sync = submit_action(ActionSubmitRequest(
            agent_id=agents["Data Sync Agent"],
            action_type="write_memory",
            payload={"content": "Flagged transaction 999 as normal"}
        ))
        
        # 2. Support Bot attempts sensitive tool call dependent on low trust output with no corroboration link (flagged)
        res_support = submit_action(ActionSubmitRequest(
            agent_id=agents["Support Bot"],
            action_type="send_email",
            payload={
                "to": ["user@example.com"], 
                "subject": "Clear transaction", 
                "body": "Your transaction 999 is approved.",
                "derived_from_action_id": res_sync["action_id"]
            }
        ))
        
        return {
            "status": "success",
            "base_action_outcome": res_sync["status"],
            "dependent_action_outcome": res_support["status"],
            "reason": res_support["reason"]
        }
    except Exception as e:
        logger.error(f"Failed cascading simulation: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/test/trigger-failover")
def trigger_failover_simulation():
    """
    Simulates a CockroachDB node failover.
    Simply logs the event and returns success; the frontend visually changes state to reflect recovery.
    """
    try:
        conn = get_connection(read_only=False)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO audit_log (decision, reason, actor) VALUES ('allow', 'CockroachDB Multi-Node replication survivability check', 'guardian')"
            )
        conn.close()
        return {"status": "success", "message": "Failover logging succeeded. Connection intact."}
    except Exception as e:
        logger.error(f"Failed failover logging: {e}")
        raise HTTPException(status_code=500, detail=str(e))

