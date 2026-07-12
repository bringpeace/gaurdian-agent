import os
import time
import logging
from typing import Callable, Any
import psycopg
from psycopg import Connection
from psycopg.errors import SerializationFailure

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("guardian.db")

# Load environment variables (fallback if not loaded by dotenv)
DATABASE_URL = os.environ.get("DATABASE_URL")
DATABASE_RO_URL = os.environ.get("DATABASE_RO_URL") or DATABASE_URL

MAX_RETRIES = 5
INITIAL_BACKOFF = 0.1  # seconds

def get_connection(read_only: bool = False) -> Connection:
    """
    Creates and returns a new psycopg connection to CockroachDB.
    Uses DATABASE_RO_URL for read_only queries, and DATABASE_URL for writes.
    """
    url = DATABASE_RO_URL if read_only else DATABASE_URL
    if not url:
        raise ValueError("Database connection URL is not configured. Please set DATABASE_URL in .env.")
    
    try:
        # Connect to CockroachDB
        conn = psycopg.connect(url, autocommit=False)
        return conn
    except Exception as e:
        logger.error(f"Failed to connect to database: {e}")
        raise

def run_transaction(conn: Connection, transaction_fn: Callable[[Any], Any], *args: Any, **kwargs: Any) -> Any:
    """
    Executes transaction_fn within a retry loop to handle CockroachDB serialization failures (40001).
    con conforms to CockroachDB transactions best practices.
    """
    retries = 0
    backoff = INITIAL_BACKOFF
    
    while True:
        try:
            # Explicitly set transaction mode if read-only
            with conn.transaction():
                # Execute the user transaction callback
                result = transaction_fn(conn, *args, **kwargs)
                return result
        except SerializationFailure as e:
            # CockroachDB serialization failure (SQLSTATE 40001) - safe to retry
            retries += 1
            if retries > MAX_RETRIES:
                logger.error(f"Transaction failed after {MAX_RETRIES} retries due to serialization failure: {e}")
                conn.rollback()
                raise
            
            logger.warning(f"Serialization failure. Retrying transaction (attempt {retries}/{MAX_RETRIES}) in {backoff}s...")
            conn.rollback()
            time.sleep(backoff)
            backoff *= 2  # Exponential backoff
            
        except Exception as e:
            # For all other exceptions, rollback and propagate the exception
            logger.error(f"Transaction failed due to unhandled exception: {e}")
            conn.rollback()
            raise
