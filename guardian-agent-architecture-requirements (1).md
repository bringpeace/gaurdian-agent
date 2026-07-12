# Guardian Agent — Architecture & Requirements Document
### CockroachDB × AWS Hackathon Submission

---

## 1. Challenge Alignment

**Ask:** Build an agentic application that uses CockroachDB as its persistent memory layer, deployed on AWS, using ≥2 CockroachDB tools and ≥1 AWS service.

**Our answer:** Guardian Agent is a supervisory agent that monitors *other* agents' tool calls and memory writes in real time. CockroachDB isn't just where data lives — it **is** the security substrate: every action, memory write, and Guardian decision is a transactional record, every behavioral baseline is a vector embedding, and the whole system's trustworthiness depends on that memory being always-on, consistent, and tamper-evident. This directly satisfies the hackathon's core thesis: *"memory is not an afterthought, it is the thing that makes an agent useful in production."* Here, memory is the thing that makes the agent **trustworthy**, which is a step further.

> **Scope note:** The product being built and submitted is the **Guardian Agent** itself. The "worker agents" referenced throughout this document (Fraud Investigator, Support Bot, Data Sync Agent) are **not part of the deliverable** — they are a disposable test harness used only to generate realistic traffic and trigger attack scenarios so Guardian's detection and blocking logic can be demonstrated. In a real deployment, Guardian would sit in front of an organization's actual agent fleet; the toy agents exist purely to make that fleet simulate-able for the hackathon demo.

---

## 2. Cost Constraint

Everything in this design uses **free-tier or open-source components only** — no paid infrastructure required to build or demo this.

| Component | Tier used | Cost |
|---|---|---|
| CockroachDB Serverless | Free tier (10 GiB storage / 50M RUs per month) | $0 |
| CockroachDB Cloud Managed MCP Server | Included with Serverless cluster | $0 |
| CockroachDB Distributed Vector Indexing | Included with Serverless cluster | $0 |
| ccloud CLI | Free CLI tool | $0 |
| CockroachDB Agent Skills Repo | Open source (GitHub) | $0 |
| AWS Lambda | Free tier (1M requests/month, forever) | $0 |
| Amazon S3 | Free tier (5 GB, 12 months) | $0 |
| LLM reasoning | Runs on toy/rule-based worker agents + lightweight prompt logic inside Lambda; Bedrock used only optionally, within any available AWS free trial credit, capped and monitored | $0 (or capped) |

This keeps the project fully buildable and demo-able without requiring anyone to provision paid infrastructure.

---

## 3. Problem Statement

As teams deploy multiple AI agents with real tool access, a new attack surface has opened up that traditional security tools don't cover: prompt injection hijacking agent behavior, memory poisoning corrupting shared long-term memory, cascading failures where one agent's bad output becomes another agent's trusted input, and agents taking actions outside their intended scope. There is currently no widely available system that treats **agent memory integrity** and **inter-agent trust** as first-class, real-time, production-grade problems.

## 4. Objective

Build a Guardian Agent that:
- Sits between a fleet of worker agents and their shared memory
- Uses CockroachDB as the always-on, ACID-consistent, vector-searchable memory and audit layer
- Detects and intervenes on injection attempts, memory poisoning, scope violations, and cascading trust failures in real time
- Survives node/region failure without losing a single audit record
- Runs entirely on free-tier infrastructure
- Is easy for any team to integrate — either by wrapping their agent's tool calls with a lightweight SDK, or by pointing their existing MCP config at Guardian as a proxy — with no redesign of their own agents required

## 5. Users

- AI/platform engineering teams running multiple agents in production
- Security/compliance teams needing an auditable record of agent behavior
- Operators who review and approve/reject flagged high-risk actions

## 5a. Integration Model

A core design goal is that Guardian must be easy to drop into an **existing** agent setup — integrating teams should not need to redesign their agents around it.

Two supported integration paths:

1. **SDK wrapper** — a lightweight Python package that wraps an agent's existing tool-call execution. The integrator swaps a direct tool call for `guardian.check_and_execute(tool_call, execute_fn)`; Guardian evaluates the proposed action and only runs it if allowed. Minimal code change, works with any agent framework.
2. **MCP proxy passthrough** — Guardian can register as an MCP server sitting between an agent and its real tools. A team points their existing MCP config at Guardian's endpoint instead of the tool directly — **no code change required**, just a config swap.

Both paths write to the same CockroachDB-backed action/audit log and surface on the same dashboard, so a team can mix integration styles across different agents without losing unified visibility.

## 5b. Dashboard & Logging Requirements

The dashboard is the primary way an integrating team sees ongoing value, not an afterthought.

- **Live activity feed** — every action shown in real time with status: `allowed` / `flagged` / `blocked` / `needs human review`
- **Filtering** — by agent, status, action type, and time range
- **Drill-down** — clicking any flagged/blocked entry shows the plain-language reason, the full payload, and related audit trail entries
- **Human review queue** — a dedicated view for items awaiting a decision, with approve/reject actions
- **Review outcomes feed back** — every human decision is itself logged as an audit event and used to refine future behavioral baselines
- **Per-agent summary** — flag rate, block rate, and most common reasons per monitored agent, so a team can see at a glance which of their agents needs attention

## 6. Success Criteria

- Every action and memory write from the test harness's toy agents passes through Guardian before taking effect (proving the interception model works against *any* agent traffic, not just these specific ones)
- At least 3 distinct attack scenarios (injection, memory poisoning, cascading trust) are caught live in the demo
- Audit trail remains complete and queryable via time-travel even after a simulated node/region failure
- Entire stack runs on the free-tier services listed above, with no paid infrastructure required to reproduce
- The Guardian Agent's monitoring/proxy layer is generic enough that swapping the toy test-harness agents for a real agent fleet (e.g. actual Claude Code or Cursor agents) would require no changes to Guardian itself
- A new integrating team can connect an agent to Guardian (via SDK wrapper or MCP proxy) in under 10 minutes using only the README
- The dashboard clearly shows, for any given time window, what was allowed, flagged, blocked, and what still needs human review — without needing to query the database directly

---

## 7. Functional Requirements (FR)

**Product requirements (Guardian Agent itself):**

| ID | Requirement |
|---|---|
| FR2 | All monitored agents' actions and memory writes shall route through an MCP-based proxy layer before taking effect |
| FR3 | Guardian Agent shall score each action against a stored behavioral baseline (vector similarity) |
| FR4 | Guardian Agent shall check each memory write for contradiction against existing high-confidence records |
| FR5 | Guardian Agent shall enforce a declared permission scope per monitored agent and block out-of-scope actions |
| FR6 | Guardian Agent shall detect when one monitored agent is about to act on another's uncorroborated output |
| FR8 | System shall log every action, check, and Guardian decision as an immutable, timestamped CockroachDB record |
| FR9 | System shall support time-travel queries (`AS OF SYSTEM TIME`) to reconstruct past state |
| FR10 | System shall expose a live dashboard showing agent activity, flags, and audit history |
| FR11 | System shall demonstrate continued operation during a simulated node/region failure |
| FR12 | System shall use the CockroachDB Agent Skills Repo for schema/onboarding setup rather than hand-rolled scripts |
| FR13 | System shall provide a lightweight SDK (`guardian.check_and_execute(...)`) allowing a team to wrap an existing agent's tool calls with minimal code change |
| FR14 | System shall be reachable as an MCP proxy server, so a team can redirect an existing MCP-based agent config to Guardian with no code change |
| FR15 | Dashboard shall display a live, filterable feed of all actions with status `allowed` / `flagged` / `blocked` / `needs human review` |
| FR16 | Dashboard shall provide a dedicated human review queue with approve/reject actions, and log every such decision back to the audit trail |

**Test-harness requirements (demo scaffolding only — not part of the product):**

| ID | Requirement |
|---|---|
| TH1 | Test harness shall run 2-3 disposable toy worker agents that perform routine, scripted actions (memory writes, mock tool calls) on a timer, purely to give Guardian something to monitor |
| TH2 | Test harness shall provide a mechanism to manually trigger each attack scenario on demand (for live demo control) |

## 8. Non-Functional Requirements (NFR)

| Category | Requirement |
|---|---|
| Availability | Monitoring/logging must continue through a single node or region failure with zero data loss |
| Consistency | All writes (actions, memory, audit log) must be ACID — no lost or duplicated records |
| Latency | Guardian's action check should complete fast enough to feel real-time in a live demo (target: low hundreds of ms) |
| Auditability | Every decision must be reconstructable via time-travel query; audit log is append-only |
| Security | Guardian's own access is least-privilege / read-mostly via CockroachDB's read-only MCP mode; its own interventions are themselves logged |
| Cost | Entire system must run within free-tier limits of all services used |
| Portability | MCP-based monitoring hooks should not be hardcoded to one agent framework |
| Explainability | Every flag/block includes a plain-language reason, not a bare score |
| Observability | Dashboard exposes live counts: actions checked, flags raised, blocks issued |

---

## 9. CockroachDB Tool Usage (all 4 used — exceeds the ≥2 requirement)

| Tool | Role in this project |
|---|---|
| **Cloud Managed MCP Server** | Worker agents' and Guardian's read/write paths run through this — safe-by-default read-only mode used for Guardian's own inspection queries, full audit logging used for compliance trail |
| **Distributed Vector Indexing** | Stores embeddings of each worker agent's historical "normal" actions and of prior memory entries, used for behavioral baseline comparison and contradiction detection — no separate vector store needed |
| **ccloud CLI** | Used to provision and configure the free-tier Serverless cluster, manage schema migrations, and pull audit/monitoring info from the terminal during setup and demo prep |
| **Agent Skills Repo (open source)** | Used for initial schema design and onboarding conventions rather than hand-rolling table design from scratch — cited explicitly in the repo README |

## 10. AWS Service Usage

| Service | Role | Free tier used |
|---|---|---|
| **AWS Lambda** | Runs the Guardian Agent's check logic (the product). The test-harness's scripted toy agents also run as separate Lambda functions purely to generate demo traffic — these are not part of the submitted product | Free forever (1M requests/month) |
| **Amazon S3** | Stores generated audit report exports and any demo assets (e.g. injected malicious documents used in the attack simulation) | Free for 12 months (5 GB) |
| *(Optional/stretch)* **Amazon Bedrock** | If credits are available, used sparingly for the worker agents' "reasoning" text (e.g. drafting a fake support reply) — capped in scope so it isn't required for the core demo to function | Only if free trial credit available; core system does not depend on it |

This satisfies the "at least one AWS service" requirement with two genuinely free options (Lambda + S3), keeping Bedrock optional rather than load-bearing, so the entire submission remains reproducible at zero cost.

---

## 11. Architecture

```
                     ┌───────────────────────────────┐
                     │  TEST HARNESS (not part of product) │
                     │  Disposable toy worker agents       │
                     │  (AWS Lambda, timer-triggered)          │
                     │  - Fraud Investigator (toy)                │
                     │  - Support Bot (toy)                          │
                     │  - Data Sync Agent (toy)                        │
                     │  Purpose: generate traffic + trigger              │
                     │  attack scenarios for the demo only                 │
                     └───────────────┬─────────────────────────────────────┘
                                     │ tool calls / memory writes
                                     ▼
                     ══════════ PRODUCT BOUNDARY BELOW ══════════
                     ┌───────────────────────────────┐
                     │     MCP Proxy Layer              │
                     │  (CockroachDB Cloud Managed MCP)   │
                     └───────────────┬─────────────────────────┘
                                     ▼
                     ┌───────────────────────────────┐
                     │       GUARDIAN AGENT              │
                     │   (AWS Lambda)                       │
                     │  - baseline comparison                  │
                     │  - contradiction/injection check           │
                     │  - permission scope enforcement               │
                     │  - cross-agent trust check                        │
                     └───────────────┬─────────────────────────┘
                        allow │      │ flag / block
                              ▼      ▼
        ┌───────────────────────────────────────────────────┐
        │             CockroachDB Serverless (free tier)         │
        │   - agent action log (ACID)                              │
        │   - behavior + memory embeddings (vector index)             │
        │   - immutable audit trail                                      │
        │   - schema per Agent Skills Repo conventions                     │
        └───────────────────────┬───────────────────────────────────┘
                                 ▼
                     ┌───────────────────────────────┐
                     │   Dashboard (static site / small app) │
                     │   - live activity feed                   │
                     │   - flags & blocks                          │
                     │   - "trigger attack" demo buttons              │
                     │   - "kill node" resilience demo button           │
                     └───────────────────────────────┘
                                     │
                                     ▼
                     ┌───────────────────────────────┐
                     │   Amazon S3 (free tier)           │
                     │   - exported audit reports            │
                     │   - demo attack assets (docs)            │
                     └───────────────────────────────┘
```

## 12. Data Model (outline)

- `agents` — agent_id, name, declared_permission_scope, created_at
- `actions` — action_id, agent_id, action_type, payload, timestamp, status (allowed/flagged/blocked)
- `memory_entries` — entry_id, agent_id, content, embedding (vector), confidence, source, timestamp
- `audit_log` — log_id, related_action_id, decision, reason, actor (guardian/human), timestamp (append-only)
- `trust_links` — source_agent_id, target_agent_id, corroboration_status, timestamp

## 13. Flow for Usage (demo)

1. Worker agents (Lambda) perform routine scripted actions every few seconds; each passes through the MCP proxy into CockroachDB
2. Guardian Agent (Lambda) evaluates each action against baseline/rules, writes result to `actions` + `audit_log`
3. Operator triggers **Attack 1 — Injection**: a worker agent is fed a poisoned document, attempts an out-of-scope action → Guardian blocks, dashboard shows red alert with reason
4. Operator triggers **Attack 2 — Memory Poisoning**: a contradictory memory write is attempted → Guardian quarantines it, shows side-by-side old-vs-new comparison
5. Operator triggers **Attack 3 — Cascading Trust**: Agent B tries to act on Agent A's uncorroborated output → Guardian holds the action pending corroboration
6. Operator clicks **"kill node"** → simulated region/node failure → dashboard keeps updating, audit log keeps writing, zero gap shown
7. Operator runs a time-travel query → reconstructs exact state at a past timestamp, proving auditability

## 14. Future Scope

- Real MCP integration with actual Claude Code / Cursor agent fleets instead of simulated worker agents
- Automatic policy learning based on observed real agent behavior
- Data-residency enforcement tied to CockroachDB multi-region placement
- Guardian-to-Guardian federation across organizations
- Native plug-in packaging for popular agent frameworks

---

## 15. Judging Criteria Mapping

| Criterion | How this design addresses it |
|---|---|
| Agentic Memory Design | CockroachDB stores transactional action state, vector embeddings for behavior/memory, and the audit trail — memory is the mechanism the whole product depends on, not a side table |
| Technical Implementation | Uses all 4 CockroachDB tools correctly and safely (MCP read-only mode, vector index, ccloud CLI, Agent Skills Repo), each with a distinct real purpose |
| Real-World Impact | Addresses a genuinely unsolved, timely problem (agent memory/trust security) relevant to any team adopting agentic AI |
| Production Readiness | Explicit resilience demo (node/region failure), least-privilege access, immutable audit trail, all on free-tier infra proving low barrier to real adoption |
| Creativity & Originality | A "guardian for agents" — meta-level application not addressed by existing single-model security or observability tools |
