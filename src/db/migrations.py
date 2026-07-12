import os
import sys
import logging
import psycopg
from psycopg import Connection
from src.db.connection import get_connection, run_transaction

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("guardian.db.migrations")

# Inline schemas with comments explaining their purposes, as per standards.
SCHEMA_STATEMENTS = [
    """
    -- Enable pgvector extension if not already present
    CREATE EXTENSION IF NOT EXISTS vector;
    """,
    """
    -- Registered agents under Guardian's supervision
    CREATE TABLE IF NOT EXISTS agents (
      agent_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      name STRING NOT NULL,
      permission_scope JSONB NOT NULL,                -- declared allowed actions/tools
      trust_tier STRING NOT NULL DEFAULT 'standard',  -- e.g. standard, low, elevated
      created_at TIMESTAMPTZ DEFAULT now()
    );
    COMMENT ON TABLE agents IS 'Monitored agent definitions and their declared permission scopes.';
    """,
    """
    -- Every action/tool call a monitored agent attempts
    CREATE TABLE IF NOT EXISTS actions (
      action_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      agent_id UUID REFERENCES agents(agent_id),
      action_type STRING NOT NULL,
      payload JSONB NOT NULL,
      embedding VECTOR(768),                         -- for behavioral baseline comparison
      status STRING NOT NULL,                        -- allowed | flagged | blocked
      reason STRING,
      created_at TIMESTAMPTZ DEFAULT now()
    );
    COMMENT ON TABLE actions IS 'Immutable ledger of all action attempts evaluated by the Guardian.';
    """,
    """
    -- Long-term shared memory entries agents read/write
    CREATE TABLE IF NOT EXISTS memory_entries (
      entry_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      agent_id UUID REFERENCES agents(agent_id),
      content STRING NOT NULL,
      embedding VECTOR(768),                         -- semantic memory representation
      confidence FLOAT NOT NULL DEFAULT 0.5,
      source STRING,
      superseded_by UUID REFERENCES memory_entries(entry_id),
      created_at TIMESTAMPTZ DEFAULT now()
    );
    COMMENT ON TABLE memory_entries IS 'Shared semantic memory store. Uses superseded_by for history tracking.';
    """,
    """
    -- Immutable, append-only decision/audit log
    CREATE TABLE IF NOT EXISTS audit_log (
      log_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      related_action_id UUID,
      related_entry_id UUID,
      decision STRING NOT NULL,                      -- allow | flag | block | quarantine
      reason STRING NOT NULL,
      actor STRING NOT NULL,                         -- 'guardian' | operator_id
      created_at TIMESTAMPTZ DEFAULT now()
    );
    COMMENT ON TABLE audit_log IS 'Append-only audit trail logging all evaluations and operator interventions.';
    """,
    """
    -- Corroboration/trust relationships between agents
    CREATE TABLE IF NOT EXISTS trust_links (
      link_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
      source_agent_id UUID REFERENCES agents(agent_id),
      target_agent_id UUID REFERENCES agents(agent_id),
      corroboration_status STRING NOT NULL,          -- unverified | corroborated | rejected
      related_action_id UUID,
      created_at TIMESTAMPTZ DEFAULT now()
    );
    COMMENT ON TABLE trust_links IS 'Keeps track of verified facts passed between agents to enforce trust boundaries.';
    """,
    """
    -- Create vector indexes for fast similarity searches in CockroachDB
    CREATE INDEX IF NOT EXISTS actions_embedding_idx ON actions USING ivf (embedding cosine_ops);
    """,
    """
    CREATE INDEX IF NOT EXISTS memory_embedding_idx ON memory_entries USING ivf (embedding cosine_ops);
    """
]

def apply_migrations(conn: Connection) -> None:
    """
    Executes schema creation statements sequentially.
    """
    with conn.cursor() as cur:
        for statement in SCHEMA_STATEMENTS:
            statement_clean = statement.strip()
            if not statement_clean:
                continue
            try:
                cur.execute(statement_clean)
                logger.info(f"Successfully executed schema block:\n{statement_clean[:80]}...")
            except Exception as e:
                logger.error(f"Failed executing schema block:\n{statement_clean}\nError: {e}")
                raise

def main() -> None:
    """
    Main migration runner.
    """
    # Quick environment variable check
    if not os.environ.get("DATABASE_URL"):
        logger.error("DATABASE_URL environment variable is missing.")
        sys.exit(1)
        
    logger.info("Connecting to database and running schema migrations...")
    try:
        conn = get_connection(read_only=False)
        run_transaction(conn, apply_migrations)
        conn.close()
        logger.info("Database schema setup complete!")
    except Exception as e:
        logger.error(f"Migration runner failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
