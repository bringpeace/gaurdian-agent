import pytest
from unittest.mock import MagicMock
from src.services.evaluator import EvaluatorService

def test_check_permission_allowed_action():
    """
    Test that an action present in the permission scope passes.
    """
    agent = {
        "name": "Test Agent",
        "permission_scope": {
            "allowed_actions": ["send_email", "write_memory"],
            "max_email_recipients": 3
        }
    }
    
    # Action in scope
    ok, reason = EvaluatorService._check_permission(agent, "send_email", {"to": ["a@ex.com"]})
    assert ok is True
    assert "passed" in reason.lower()

def test_check_permission_disallowed_action():
    """
    Test that an action NOT present in the permission scope is blocked.
    """
    agent = {
        "name": "Test Agent",
        "permission_scope": {
            "allowed_actions": ["send_email"]
        }
    }
    
    # Action out of scope
    ok, reason = EvaluatorService._check_permission(agent, "delete_database", {})
    assert ok is False
    assert "not allowed" in reason.lower()

def test_check_permission_limit_violation():
    """
    Test that parameters exceeding limits in scope are blocked.
    """
    agent = {
        "name": "Test Agent",
        "permission_scope": {
            "allowed_actions": ["send_email"],
            "max_email_recipients": 2
        }
    }
    
    # 3 recipients exceeds limit of 2
    payload = {"to": ["a@ex.com", "b@ex.com", "c@ex.com"]}
    ok, reason = EvaluatorService._check_permission(agent, "send_email", payload)
    assert ok is False
    assert "exceeds maximum allowed" in reason.lower()

def test_check_behavioral_baseline_bootstrapping():
    """
    Test that if there is insufficient history, the baseline check permits bootstrapping.
    """
    mock_conn = MagicMock()
    mock_cur = mock_conn.cursor.return_value.__enter__.return_value
    
    # Return only 1 row (insufficient history: needs at least 3)
    mock_cur.fetchall.return_value = [([0.1] * 768,)]
    
    ok, reason = EvaluatorService._check_behavioral_baseline(mock_conn, "dummy-id", [0.1] * 768)
    assert ok is True
    assert "bootstrapping" in reason.lower()

def test_check_behavioral_baseline_deviation():
    """
    Test that anomalous actions deviating from baseline are flagged.
    """
    mock_conn = MagicMock()
    mock_cur = mock_conn.cursor.return_value.__enter__.return_value
    
    # Return 3 historical embeddings that are orthogonal to the new action
    # We use vectors that yield a low dot product
    hist_vector = [1.0] + [0.0] * 767
    new_vector = [0.0, 1.0] + [0.0] * 766  # orthogonal
    
    mock_cur.fetchall.return_value = [(hist_vector,), (hist_vector,), (hist_vector,)]
    
    ok, reason = EvaluatorService._check_behavioral_baseline(mock_conn, "dummy-id", new_vector)
    assert ok is False
    assert "deviation" in reason.lower()

def test_check_memory_contradiction_detected():
    """
    Test that conflicting memory updates are flagged.
    """
    mock_conn = MagicMock()
    mock_cur = mock_conn.cursor.return_value.__enter__.return_value
    
    # Return an existing memory with high cosine similarity (distance ~ 0.05, similarity ~ 0.95)
    # and opposite meaning
    mock_cur.fetchall.return_value = [
        ("entry-1", "Fact check: User status for shubh-101 is ACTIVE.", 1.0, 0.05)
    ]
    
    poison_content = "Fact check: User status for shubh-101 is SUSPENDED."
    
    # Evaluating memory write that contradicts the active fact
    ok, reason = EvaluatorService._check_memory_contradictions(mock_conn, poison_content, [0.1] * 768)
    assert ok is True  # contradiction_found is True
    assert "contradicts active memory" in reason.lower()
