import pytest
from unittest.mock import MagicMock
from psycopg.errors import SerializationFailure
from src.db.connection import run_transaction

def test_run_transaction_serialization_failure_retry():
    """
    Verifies that run_transaction successfully retries on CockroachDB SerializationFailure (40001).
    """
    mock_conn = MagicMock()
    mock_transaction = mock_conn.transaction.return_value.__enter__
    
    attempts = 0
    
    def dummy_transaction_fn(conn):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            # Raise SerializationFailure on first try
            raise SerializationFailure("CockroachDB: Mock serialization conflict")
        return "Transaction Succeeded"
        
    # Execute transaction
    result = run_transaction(mock_conn, dummy_transaction_fn)
    
    assert result == "Transaction Succeeded"
    assert attempts == 2  # Proves it retried after the first serialization failure
    assert mock_conn.rollback.call_count == 1  # Proves rollback was called before retry
