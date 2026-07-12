# Guardian Agent — Technical Specifications

## 1. System Overview

Guardian Agent is a supervisory service that intercepts tool calls and memory writes from a monitored agent fleet, evaluates them against behavioral, integrity, and permission rules, and records every action and decision immutably in CockroachDB. The test-harness toy agents used for demo purposes are out of scope for this spec — this document covers the Guardian product only.

## 2. Tech Stack

| Layer | Technology | Notes |
|---|---|---|
| Compute | AWS Lambda (Python 3.12 runtime) | Stateless, event/timer-triggered; keeps cost at $0 on free tier |
| Persistent memory / audit store | CockroachDB Serverless | ACID transactional store + distributed vector index |
| Agent connectivity | CockroachDB Cloud Managed MCP Server | Read-only mode for Guardian's own inspection queries; full audit logging enabled |
| Cluster/ops management | ccloud CLI | Provisioning, backups, network config, audit log pulls |
| Schema/onboarding | CockroachDB Agent Skills Repo | Reference conventions for schema design, not hand-rolled |
| Object storage | Amazon S3 | Audit report exports, demo attack assets |
| Dashboard | Static HTML/JS (or lightweight React) served from S3 or a small container | Live activity feed, flags, time-travel query UI |
| Embeddings | Vector representations generated per action/memory entry | Stored via CockroachDB's native vector column + distributed index |

## 3. Core Data Model

```sql
-- Registered agents under Guardian's supervision
CREATE TABLE agents (
  agent_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name STRING NOT NULL,
  permission_scope JSONB NOT NULL,      -- declared allowed actions/tools
  trust_tier STRING NOT NULL DEFAULT 'standard', -- e.g. standard, low, elevated
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Every action/tool call a monitored agent attempts
CREATE TABLE actions (
  action_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  agent_id UUID REFERENCES agents(agent_id),
  action_type STRING NOT NULL,
  payload JSONB NOT NULL,
  embedding VECTOR(768),                -- for behavioral baseline comparison
  status STRING NOT NULL,               -- allowed | flagged | blocked
  reason STRING,
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Long-term shared memory entries agents read/write
CREATE TABLE memory_entries (
  entry_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  agent_id UUID REFERENCES agents(agent_id),
  content STRING NOT NULL,
  embedding VECTOR(768),
  confidence FLOAT NOT NULL DEFAULT 0.5,
  source STRING,
  superseded_by UUID REFERENCES memory_entries(entry_id),
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Immutable, append-only decision/audit log
CREATE TABLE audit_log (
  log_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  related_action_id UUID,
  related_entry_id UUID,
  decision STRING NOT NULL,             -- allow | flag | block | quarantine
  reason STRING NOT NULL,
  actor STRING NOT NULL,                -- 'guardian' | operator_id
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Corroboration/trust relationships between agents
CREATE TABLE trust_links (
  link_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  source_agent_id UUID REFERENCES agents(agent_id),
  target_agent_id UUID REFERENCES agents(agent_id),
  corroboration_status STRING NOT NULL, -- unverified | corroborated | rejected
  related_action_id UUID,
  created_at TIMESTAMPTZ DEFAULT now()
);
```

Notes:
- `audit_log` must remain **append-only** at the application layer — no `UPDATE`/`DELETE` statements are permitted against it; corrections are new rows referencing the original.
- `embedding` columns use CockroachDB's native vector type with a distributed vector index for similarity search.
- `superseded_by` on `memory_entries` allows contradiction handling without ever deleting the original record (preserves history for time-travel queries).

## 4. Key Interfaces / APIs

| Endpoint | Method | Purpose |
|---|---|---|
| `/action/submit` | POST | Monitored agent submits a proposed action for evaluation before execution |
| `/memory/write` | POST | Monitored agent submits a proposed memory write for integrity check |
| `/dashboard/feed` | GET | Live feed of recent actions, flags, and blocks — supports filtering by agent, status, action type, and time range |
| `/dashboard/review-queue` | GET | Items currently awaiting human review |
| `/dashboard/review-queue/{action_id}` | POST | Operator approves or rejects a flagged/blocked item; decision is logged to `audit_log` |
| `/audit/query` | GET | Time-travel query against a given timestamp |
| `/trust/verify` | POST | Checks corroboration status before an agent acts on another's output |
| `/agents/register` | POST | Registers a new agent with Guardian, including its declared permission scope — required before an integrating team's agent can submit actions |

### 4.1 SDK Wrapper (Python)

A thin client package so an integrating team can adopt Guardian with a small code change to their existing agent:

```python
from guardian_sdk import Guardian

guardian = Guardian(api_key="...", agent_id="support-bot-1")

# Instead of calling a tool directly:
result = guardian.check_and_execute(
    action_type="send_email",
    payload={"to": "...", "body": "..."},
    execute_fn=my_actual_send_email_function,
)

if result.status == "blocked":
    # handle: action was evaluated and rejected before execution
    ...
elif result.status == "flagged":
    # action executed but flagged for review, per configured policy
    ...
```

`check_and_execute` calls `/action/submit` internally, only invokes `execute_fn` if the action is allowed (or flagged-but-configured-to-proceed), and always writes the outcome to the audit log regardless of path taken.

### 4.2 MCP Proxy Mode

Guardian can also run as an MCP server. An integrating team redirects their existing MCP client config to Guardian's endpoint instead of their real tool server; Guardian evaluates each tool call and forwards it to the real tool only if allowed, with **no code change** required on the agent side.

All endpoints run behind the CockroachDB Cloud Managed MCP Server's read-only/audited mode where Guardian is only reading state; write paths (action/memory submission, agent registration) go through Guardian's own Lambda logic before committing to CockroachDB.

## 5. Detection Logic (high level)

| Check | Method |
|---|---|
| Behavioral baseline deviation | Cosine similarity between new action embedding and agent's historical action embeddings; below threshold → flag |
| Memory contradiction | Vector similarity search against existing high-confidence entries; semantic contradiction + low source trust → quarantine |
| Permission scope violation | Direct lookup against `agents.permission_scope`; violation → hard block |
| Cross-agent trust | Check `trust_links.corroboration_status` before allowing an action that depends on another agent's uncorroborated output |

## 6. Resilience Requirements

- CockroachDB Serverless free tier's built-in multi-node replication is relied on for the failure demo — no additional configuration should be required to survive a single node loss.
- Guardian's Lambda functions are stateless; no in-memory state that would be lost on a restart.
- Dashboard must re-render cleanly after a simulated node failure without manual restart.

## 7. Non-Functional Targets

| Metric | Target |
|---|---|
| Action check latency | < 500ms per submission (demo-scale, not production SLA) |
| Data loss on single node failure | Zero |
| Free-tier compliance | 100% of core product runs within listed free tiers |
| Audit completeness | 100% of actions/decisions logged, no silent drops |
