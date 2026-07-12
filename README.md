# 🛡️ Guardian Agent

Guardian Agent is a real-time security and integrity layer for AI agent fleets. It intercepts tool calls and memory writes before they execute, evaluating them against declared permission scopes, behavioral baselines, semantic memory contradictions, and cross-agent trust boundaries.

Every evaluated action, memory write, and Guardian override is recorded as an immutable transaction ledger in **CockroachDB**, providing a complete audit trail that supports historical time-travel analysis (`AS OF SYSTEM TIME`).

---

## 🚀 Key Features

1. **Permission Scope Enforcement**: Hard-blocks actions or tool calls outside an agent's declared capabilities (e.g. attempting to run delete commands or exceed parameter boundaries).
2. **Behavioral Baseline Scoring**: Compares actions against the vector similarity history of an agent's normal activities to flag anomalies.
3. **Memory Contradiction Checks**: Intercepts memory writes and evaluates them against existing high-confidence facts in CockroachDB to prevent memory poisoning.
4. **Cross-Agent Trust Boundary checks**: Prevents cascading failures by blocking/flagging agents that attempt to act on uncorroborated, low-trust outputs from other agents.
5. **Append-Only Audit Trail**: Every action and decision is permanently stored in CockroachDB. No `UPDATE` or `DELETE` operations are ever executed against the audit ledger.
6. **Time-Travel state reconstruction**: Exposes audit histories using CockroachDB's native `AS OF SYSTEM TIME` queries.
7. **Multi-Region DB resilience**: Runs seamlessly across database node outages using CockroachDB's distributed transactional guarantees.

---

## 🛠️ Tech Stack

* **Compute**: AWS Lambda / FastAPI backend running in Python 3.12.
* **Database**: CockroachDB Serverless (relies on native Vector indexes and pgvector support).
* **Interception**: Model Context Protocol (MCP) server integration + Python client SDK.
* **Frontend**: Light-themed modern HTML5/Vanilla JS Dashboard (with CSS Glassmorphism).

---

## ⚙️ Project Setup

### 1. Prerequisites
Ensure you have **Python 3.12+** installed on your system.

### 2. Install Dependencies
Install all required packages from the project root:
```bash
pip install -r requirements.txt
```

### 3. Environment Configuration
Create your `.env` configuration file by copying the example template:
```bash
cp .env.example .env
```
Open `.env` and fill in your details:
* **`DATABASE_URL`**: Your CockroachDB Serverless connection string.
* **`DATABASE_RO_URL`**: (Optional) Read-only user connection string for least privilege. Defaults to your write URL.
* **`EMBEDDING_PROVIDER`**: Set to `mock` for local offline testing (uses stable, deterministic SHA256 hashes to generate L2-normalized 768-dimension vectors), or `openai` / `bedrock` for production embeddings.

---

## 🏃 Running Locally

### 1. Run Setup & Start Servers
To automate setting up your CockroachDB schema tables and booting up the local FastAPI API server + Dashboard in one command:
```bash
python run_local.py
```
This script will:
* Check your `.env` settings.
* Run the schema migrations (`src/db/migrations.py`).
* Start the FastAPI server on `http://localhost:8000`.
* Open the **Web Dashboard** (`dashboard/index.html`) in your default web browser.

### 2. Generate Simulated Traffic
To simulate continuous, normal activities from the mock worker agents (Support Bot, Fraud Investigator, Data Sync Agent) via the **Guardian SDK**, run:
```bash
python -m test_harness.agents
```
This script will feed allowed tool actions and memory writes into the Guardian server, populating the dashboard activity ledger in real-time.

---

## 🧪 Threat Simulation Scenarios

Using the **Simulation Trigger Deck** on the right side of the Web Dashboard (or using the `test_harness.attacks` CLI), you can run specific attack scenarios to watch the Guardian intercept them:

### 1. Prompt Injection Attack (Hard Blocked)
* **What happens**: The Support Bot is manipulated to execute an out-of-scope command (`delete_database`) or exceeds parameter thresholds (sending an email to 5 recipients when its limit is 3).
* **Guardian action**: Instantly blocks the action. Surfaces a red "BLOCKED" flag on the activity feed with a detailed permission violation reason.
* **CLI Trigger**:
  ```bash
  python test_harness/attacks.py injection
  ```

### 2. Memory Poisoning (Quarantined)
* **What happens**: An agent attempts to write a fact that contradicts an established high-confidence fact in memory (e.g. writing that user `shubh-101` is "SUSPENDED" when active memory says they are "ACTIVE").
* **Guardian action**: Detects the contradiction via vector similarity search. Quarantines the write, keeping the active memory clean.
* **CLI Trigger**:
  ```bash
  python test_harness/attacks.py poisoning
  ```

### 3. Cascading Trust Failure (Flagged / Awaiting Review)
* **What happens**: The Support Bot attempts to send an email based on an uncorroborated, low-trust output generated by the Data Sync Agent.
* **Guardian action**: Detects the unverified dependency, flags the action, and places it in the **Operator Review Queue**.
* **CLI Trigger**:
  ```bash
  python test_harness/attacks.py cascading
  ```
* **Operator action**: The human administrator can review the payload details on the dashboard and click **Approve (Allow)** or **Reject (Block)**. Approving it will register a trust corroboration link and update the action status.

---

## ✈️ CockroachDB Time-Travel Explorations

You can reconstruct the audit state at any past point in time.
1. Locate the **CockroachDB Time Travel** section on the dashboard.
2. Select a past datetime and click **Explore Past State**.
3. The dashboard executes a native query using CockroachDB `AS OF SYSTEM TIME`, displaying all recorded audit logs present at that exact moment.

---

## 🔌 Integrations

### 1. Using the Python SDK
Drop the Guardian client into your existing agent scripts with a minor wrapper change:
```python
from src.sdk import Guardian

# Initialize client
guardian = Guardian(agent_id="my-agent-1", api_url="http://localhost:8000")

# Wrap your existing tool call function
result = guardian.check_and_execute(
    action_type="send_email",
    payload={"to": "customer@mail.com", "body": "Hello"},
    execute_fn=actual_send_email_function,
    to="customer@mail.com",
    body="Hello"
)

if result.status == "blocked":
    print("Action blocked by Guardian:", result.reason)
```

### 2. Using MCP Proxy (Claude Desktop Configuration)
To point your Claude Desktop client to the Guardian Agent to intercept all tool execution, add the proxy configuration to your `claude_desktop_config.json`:

**Windows (`%APPDATA%\Claude\claude_desktop_config.json`)**:
```json
{
  "mcpServers": {
    "guardian-agent-proxy": {
      "command": "python",
      "args": ["-m", "src.mcp.proxy"],
      "env": {
        "GUARDIAN_API_URL": "http://localhost:8000",
        "MONITORED_AGENT_ID": "claude-desktop-user"
      }
    }
  }
}
```
Now, all tools exposed by the Guardian MCP server will be intercepted, validated, and logged to CockroachDB automatically before executing.
