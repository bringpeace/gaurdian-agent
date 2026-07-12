# Guardian Agent — Product Overview

## What problem are we solving?

Organizations are deploying multiple AI agents with real tool access — reading data, calling APIs, writing to shared memory, taking autonomous actions. This creates a new attack surface that traditional security tools don't cover:

- **Prompt injection** — malicious instructions hidden in documents or tool outputs that hijack an agent mid-task
- **Memory poisoning** — an agent's long-term shared memory gets corrupted with false "facts" over time, quietly degrading every future decision built on that memory
- **Cascading multi-agent failures** — one agent's bad or hallucinated output becomes another agent's trusted input, with no independent check in between
- **Excessive/unauthorized agent actions** — agents taking actions beyond their intended scope, especially when manipulated
- **Compromised tools/connectors** — a trusted MCP server or plugin quietly returning manipulated data

No existing product treats **agent memory integrity** and **inter-agent trust** as first-class problems. Prompt-security tools (Lakera, Guardrails AI) protect a single model's input/output boundary. Observability tools (LangSmith, Langfuse) log agent behavior for debugging, not real-time security enforcement. Nobody sits between a fleet of agents and their shared memory, watching for the specific failure modes that only emerge once agents start acting autonomously and remembering things long-term.

When these failures happen today, there is often no detection until real damage — a data leak, a wrong financial decision, an unauthorized action — has already occurred.

## Who are the users?

- **Platform/AI engineering teams** running multiple agents in production (e.g., a fraud pipeline, a SOC assistant, a customer support fleet) who need to know their agents are behaving as intended
- **Security/compliance teams** who need an auditable record of what every agent did, when, and why — especially in regulated environments (finance, healthcare) where "we can't explain this decision" is not acceptable
- **Operators/reviewers** who sit in the loop on high-risk agent actions and need clear, explainable alerts rather than a raw anomaly score
- **Organizations building on MCP** (Claude Code, Cursor, custom agent stacks) who are giving agents real tool access and want a security layer that isn't hand-rolled per project

## What does success look like?

- Every tool call and memory write made by a monitored agent passes through a real-time check before it takes effect
- Injection attempts, contradictory memory writes, and out-of-scope actions are caught and either flagged or blocked — not discovered after the fact
- A human operator can always answer "what did this agent know and do at any point in time" via a full, tamper-evident audit trail
- The monitoring/audit layer itself stays available even during a database node or region failure — a guardian that goes down defeats its purpose
- False positives stay low enough that operators trust and act on alerts rather than ignoring them
- The system works across any MCP-compatible agent, not one hardcoded to a single framework

## What features exist?

*(Hackathon / current build)*

- **MCP proxy interception** — all monitored agents' tool calls and memory writes pass through a proxy layer the Guardian Agent inspects before they're committed
- **Behavioral baseline scoring** — each action is compared against a vector-embedding history of that agent's normal behavior to flag deviations
- **Memory-write integrity checks** — new memory writes are checked against high-confidence prior facts; contradictions without corroborating evidence are quarantined instead of silently accepted
- **Permission-scope enforcement** — actions outside an agent's declared scope are hard-blocked
- **Cross-agent trust checks** — flags cases where one agent is about to act on another agent's output without independent corroboration
- **Immutable audit trail** — every action, check, and Guardian decision (including its own) is logged as an append-only, timestamped record in CockroachDB
- **Time-travel queries** — operators can reconstruct exact system/agent state at any past point in time
- **Multi-region resilience** — monitoring and logging continue uninterrupted through a node or region failure, with zero data loss
- **Human review dashboard** — flagged/blocked actions are surfaced for operator approval or override

## What features are planned?

*(Roadmap beyond the hackathon build)*

- **Automatic policy learning** — Guardian proposes tightened permission scopes based on observed agent behavior over time, rather than requiring manually defined rules upfront
- **Reviewer behavior monitoring** — detecting anomalous human-override patterns (e.g., rubber-stamp approvals) as an insider-risk signal
- **Data-residency enforcement** — blocking memory reads/writes that cross a jurisdiction's data-residency boundary, tied to region-pinned storage
- **Guardian-to-Guardian federation** — organizations sharing threat patterns (e.g., known injection signatures) without exposing raw underlying data
- **Multi-modal injection detection** — extending detection beyond text to images/audio as agents become multi-modal
- **Compliance framework mapping** — aligning Guardian's controls to emerging AI governance standards (e.g., NIST AI RMF, EU AI Act) so audit output doubles as compliance evidence
- **Native integrations** — packaged plug-ins for popular agent frameworks and MCP clients (Claude Code, Cursor) rather than requiring custom proxy setup
