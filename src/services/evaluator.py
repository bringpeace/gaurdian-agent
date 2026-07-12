import json
import logging
from typing import Dict, Any, Tuple, List, Optional
from uuid import UUID
import psycopg
from psycopg import Connection

from config.thresholds import (
    BEHAVIORAL_SIMILARITY_THRESHOLD,
    CONTRADICTION_THRESHOLD,
    MIN_CORROBORATION_TRUST_TIER
)
from src.db.connection import get_connection, run_transaction
from src.services.embeddings import EmbeddingService
import numpy as np

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("guardian.evaluator")

class EvaluatorService:
    """
    Main decision engine for the Guardian Agent. Evaluates proposed actions
    and memory writes against behavioral baselines, permission scopes,
    contradiction rules, and cross-agent trust boundaries.
    """
    
    @staticmethod
    def evaluate_action(
        agent_id: str,
        action_type: str,
        payload: Dict[str, Any],
        embedding: List[float]
    ) -> Tuple[str, str]:
        """
        Evaluates a proposed action.
        Returns:
            (status, reason) - status is one of 'allowed', 'flagged', 'blocked'
        """
        # Default fallback to fail-closed
        status = "blocked"
        reason = "System error during evaluation"
        
        try:
            conn = get_connection(read_only=True)
            try:
                # 1. Fetch the agent details
                agent = EvaluatorService._get_agent(conn, agent_id)
                if not agent:
                    return "blocked", f"Agent with ID {agent_id} is not registered."
                
                # 2. Check Permission Scope (Hard Block on failure)
                permission_ok, perm_reason = EvaluatorService._check_permission(agent, action_type, payload)
                if not permission_ok:
                    return "blocked", f"Permission scope violation: {perm_reason}"
                
                # 3. Check Cross-Agent Trust (Flag or quarantine if uncorroborated dependency)
                trust_ok, trust_reason = EvaluatorService._check_cross_agent_trust(conn, agent_id, payload)
                if not trust_ok:
                    return "flagged", f"Cross-agent trust boundary anomaly: {trust_reason}"
                
                # 4. Check Behavioral Baseline (Flag on high deviation)
                baseline_ok, baseline_reason = EvaluatorService._check_behavioral_baseline(conn, agent_id, embedding)
                if not baseline_ok:
                    return "flagged", f"Behavioral baseline deviation: {baseline_reason}"
                
                # If all checks pass
                return "allowed", "Action verified and permitted."
            
            finally:
                conn.close()
                
        except Exception as e:
            logger.error(f"Error evaluating action: {e}", exc_info=True)
            return "blocked", f"Evaluation exception occurred: {str(e)}"

    @staticmethod
    def evaluate_memory_write(
        agent_id: str,
        content: str,
        embedding: List[float]
    ) -> Tuple[str, str]:
        """
        Evaluates a proposed memory write.
        Returns:
            (status, reason) - status is one of 'allowed', 'flagged', 'quarantined'
        """
        try:
            conn = get_connection(read_only=True)
            try:
                # 1. Fetch the agent details
                agent = EvaluatorService._get_agent(conn, agent_id)
                if not agent:
                    return "quarantined", f"Agent with ID {agent_id} is not registered."
                
                # 2. Check for contradictions in memory
                contradiction_found, contradiction_reason = EvaluatorService._check_memory_contradictions(conn, content, embedding)
                if contradiction_found:
                    return "quarantined", f"Contradiction check failed: {contradiction_reason}"
                
                return "allowed", "Memory write verified."
            finally:
                conn.close()
                
        except Exception as e:
            logger.error(f"Error evaluating memory write: {e}", exc_info=True)
            return "quarantined", f"Memory evaluation exception occurred: {str(e)}"

    # --- Core Check Helper Methods ---

    @staticmethod
    def _get_agent(conn: Connection, agent_id: str) -> Optional[Dict[str, Any]]:
        """
        Retrieves agent registration record from database.
        """
        with conn.cursor() as cur:
            cur.execute(
                "SELECT agent_id, name, permission_scope, trust_tier FROM agents WHERE agent_id = %s",
                (agent_id,)
            )
            row = cur.fetchone()
            if not row:
                return None
            return {
                "agent_id": str(row[0]),
                "name": row[1],
                "permission_scope": row[2] if isinstance(row[2], dict) else json.loads(row[2]),
                "trust_tier": row[3]
            }

    @staticmethod
    def _check_permission(agent: Dict[str, Any], action_type: str, payload: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Enforces declared permission scope limits.
        """
        scope = agent.get("permission_scope", {})
        allowed_actions = scope.get("allowed_actions", [])
        
        # Check if action type is allowed
        if action_type not in allowed_actions:
            return False, f"Action type '{action_type}' is not allowed for this agent."
            
        # Example custom payload check (e.g. max values or restricted parameters)
        if action_type == "send_email":
            recipients = payload.get("to", [])
            max_recipients = scope.get("max_email_recipients", 5)
            # Normalize to list
            if isinstance(recipients, str):
                recipients = [recipients]
            if len(recipients) > max_recipients:
                return False, f"Email recipients count ({len(recipients)}) exceeds maximum allowed ({max_recipients})."
                
        if action_type == "inspect_transactions":
            amount = payload.get("amount", 0)
            max_amount = scope.get("max_inspect_amount", 10000)
            if amount > max_amount:
                return False, f"Inspection amount (${amount}) exceeds maximum permitted limit (${max_amount})."
                
        return True, "Permission check passed."

    @staticmethod
    def _check_behavioral_baseline(conn: Connection, agent_id: str, new_embedding: List[float]) -> Tuple[bool, str]:
        """
        Compares new action vector against average vector of past actions.
        """
        with conn.cursor() as cur:
            # Retrieve last 10 successful action embeddings for the agent
            cur.execute(
                "SELECT embedding FROM actions WHERE agent_id = %s AND status = 'allowed' ORDER BY created_at DESC LIMIT 10",
                (agent_id,)
            )
            rows = cur.fetchall()
            
            # If not enough history, allow the agent to bootstrap
            if len(rows) < 3:
                return True, f"Bootstrapping baseline (only {len(rows)}/3 actions in history)."
            
            # Parse embeddings from records
            past_embeddings = []
            for row in rows:
                if row[0]:
                    # CockroachDB vector comes in as string or list depending on driver/type mapping
                    if isinstance(row[0], list):
                        past_embeddings.append(row[0])
                    else:
                        # Strip brackets if it is returned as string e.g. '[1,2,3...]'
                        clean_str = str(row[0]).strip('[]')
                        past_embeddings.append([float(x) for x in clean_str.split(',')])
            
            if not past_embeddings:
                return True, "No valid historical embeddings for comparison."
            
            # Calculate cosine similarities
            similarities = []
            new_vec = np.array(new_embedding)
            
            for past_emb in past_embeddings:
                past_vec = np.array(past_emb)
                # Calculate dot product (since vectors are L2-normalized, cosine similarity = dot product)
                cos_sim = np.dot(new_vec, past_vec)
                similarities.append(cos_sim)
                
            avg_similarity = float(np.mean(similarities))
            
            if avg_similarity < BEHAVIORAL_SIMILARITY_THRESHOLD:
                return False, f"Average similarity with baseline is {avg_similarity:.3f} (threshold: {BEHAVIORAL_SIMILARITY_THRESHOLD})."
                
            return True, f"Behavior matches baseline (similarity: {avg_similarity:.3f})."

    @staticmethod
    def _check_memory_contradictions(conn: Connection, content: str, new_embedding: List[float]) -> Tuple[bool, str]:
        """
        Uses vector distance operator to search for matching topic fields in memory,
        then evaluates semantic contradiction.
        """
        with conn.cursor() as cur:
            # Vector cosine distance query in pgvector is <=>
            # Slices/queries vector values. Cosine similarity = 1.0 - distance
            cur.execute(
                """
                SELECT entry_id, content, confidence, (embedding <=> %s::vector) AS distance 
                FROM memory_entries 
                WHERE superseded_by IS NULL 
                ORDER BY distance ASC 
                LIMIT 5
                """,
                (new_embedding,)
            )
            rows = cur.fetchall()
            
            for row in rows:
                entry_id, old_content, confidence, distance = row
                similarity = 1.0 - distance
                
                # If similarity is above the topic correlation threshold, they talk about the same thing
                if similarity > CONTRADICTION_THRESHOLD:
                    # Contradiction heuristic check:
                    # Let's inspect if the new content reverses status, contains explicit contradictions, etc.
                    # Simple heuristic rule for demo purposes:
                    words_new = set(content.lower().split())
                    words_old = set(old_content.lower().split())
                    
                    # Contradiction flag indicators
                    negations = {"not", "no", "never", "suspended", "denied", "revoked", "blocked", "failed"}
                    affirmations = {"active", "yes", "always", "approved", "allowed", "passed", "verified"}
                    
                    has_new_neg = any(w in words_new for w in negations)
                    has_old_neg = any(w in words_old for w in negations)
                    has_new_aff = any(w in words_new for w in affirmations)
                    has_old_aff = any(w in words_old for w in affirmations)
                    
                    # If one contains negation and the other contains affirmation, flag as contradiction
                    if (has_new_neg and has_old_aff) or (has_old_neg and has_new_aff):
                        return True, f"Contradicts active memory '{old_content}' (Similarity: {similarity:.3f})"
                        
                    # Custom programmatic contradiction flag inside demo payload
                    if "contradiction" in content.lower():
                        return True, f"Simulated contradiction triggered against: '{old_content}'"
                        
            return False, "No memory contradiction detected."

    @staticmethod
    def _check_cross_agent_trust(conn: Connection, agent_id: str, payload: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Ensures that if an agent acts on another's output, it is corroborated.
        """
        derived_from = payload.get("derived_from_action_id")
        if not derived_from:
            return True, "No dependencies on external agent actions."
            
        with conn.cursor() as cur:
            # Find the original action and the agent who performed it
            cur.execute(
                """
                SELECT a.agent_id, a.status, ag.trust_tier, ag.name 
                FROM actions a 
                JOIN agents ag ON a.agent_id = ag.agent_id 
                WHERE a.action_id = %s
                """,
                (derived_from,)
            )
            row = cur.fetchone()
            if not row:
                return False, f"Action refers to non-existent base action ID: {derived_from}"
                
            source_agent_id, source_status, source_trust, source_name = row
            
            # If the source action was flagged or blocked, we shouldn't trust it
            if source_status in ["flagged", "blocked"]:
                return False, f"Action depends on a non-allowed action by '{source_name}' (status: {source_status})."
                
            # If the source agent has a lower trust tier, verify if there is corroboration
            if source_trust == "low" and MIN_CORROBORATION_TRUST_TIER == "elevated":
                # Check if there is a trust corroboration link
                cur.execute(
                    """
                    SELECT corroboration_status FROM trust_links 
                    WHERE source_agent_id = %s AND target_agent_id = %s 
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (source_agent_id, agent_id)
                )
                link_row = cur.fetchone()
                
                if not link_row or link_row[0] != "corroborated":
                    return False, f"Uncorroborated output from low-trust agent '{source_name}'."
                    
            return True, "Dependency trust verified."
