# Guardian Agent — Coding Standards

## 1. General Principles

- **Clarity over cleverness.** This is a security/audit product — code that's easy to review is more valuable than code that's compact.
- **Fail closed, not open.** Any error, exception, or ambiguous state in the Guardian's check logic must default to *flag/block*, never to silent allow.
- **No silent failures.** Every check must either pass explicitly, flag explicitly, or block explicitly — there is no "unhandled" path. Unhandled exceptions in a check must themselves be logged as a flagged event, not swallowed.
- **Idempotency by default.** Any operation that writes to CockroachDB (action logging, audit logging) must be safe to retry without creating duplicate records — use a submitted client-generated UUID as the idempotency key.

## 2. Language & Style

- Primary language: **Python** for all Lambda functions and supporting scripts (schema migrations, ccloud CLI wrappers, dashboard backend if server-rendered).
- Use **Ruff** for linting and **Black** for formatting, both enforced in CI. No unformatted commits.
- Use **type hints** throughout (`def check_permission_scope(agent_id: str, action: dict) -> CheckResult:`) — this is a security-critical codebase, and type hints make review meaningfully easier.
- Use **Pydantic** models (or `dataclasses` at minimum) for structured payloads (actions, memory writes, audit records) rather than passing raw dicts between functions.
- Function names describe intent, not mechanism: `check_permission_scope()` not `run_check_2()`, following `snake_case` per PEP 8.
- No magic numbers/thresholds inline — all detection thresholds (similarity cutoffs, confidence thresholds) live in a single `config/thresholds.py` file, documented with a comment explaining what the number means and why that value was chosen.

## 3. Database & Query Rules

- **No raw string concatenation for SQL.** All queries use parameterized statements (e.g. `psycopg2`/`psycopg` parameter substitution or SQLAlchemy) — this is a security product; SQL injection in its own codebase would be an embarrassing failure.
- **`audit_log` is append-only at the application layer.** No code path may issue `UPDATE` or `DELETE` against `audit_log`, enforced via code review and, where possible, restricted DB permissions.
- All timestamps are `TIMESTAMPTZ`, stored in UTC; never store naive/local timestamps.
- Every write to `actions`, `memory_entries`, or `audit_log` must occur inside an explicit transaction — no fire-and-forget writes to tables that participate in the audit trail.
- Vector embedding dimensions must match the declared column type exactly (e.g. `VECTOR(768)`); mismatched dimensions must fail validation before reaching the database, not at insert time.

## 4. Error Handling

- Every external call (CockroachDB, MCP Server, S3, any HTTP call) is wrapped in explicit error handling with a defined fallback behavior — for Guardian's check logic, the fallback is always **flag for review**, never silent pass-through.
- Errors are logged with enough context to reconstruct what was being checked (agent ID, action ID, check type) — but must **never log full raw payload content** if it could contain sensitive data; log a reference ID instead and let the audit-trail lookup pull full content on demand.
- Retries use exponential backoff; no unbounded retry loops.

## 5. Security Practices

- **Least privilege everywhere.** Guardian's own database credentials use CockroachDB's read-only mode wherever Guardian is only inspecting data; a separate, narrowly-scoped write credential is used only for the specific tables Guardian is allowed to write to (`actions`, `audit_log`, `trust_links`).
- No secrets, API keys, or connection strings committed to the repository — use environment variables / a secrets manager, and include a `.env.example` with placeholder values only.
- Any code that touches the "attack simulation" test-harness content (injected malicious documents, poisoned memory writes) must be clearly separated from production code paths and labeled as test fixtures, so it can never accidentally run against real data.
- Dependencies are pinned to specific versions in `requirements.txt` (or `pyproject.toml` if using Poetry) — no unpinned/loose version ranges for anything touching the detection or database layer.

## 6. Testing

- Every detection check (behavioral baseline, contradiction, permission scope, cross-agent trust) has at least one automated test proving a known-bad input is caught and one proving a known-good input passes.
- The three demo attack scenarios (injection, memory poisoning, cascading trust) must each have a corresponding automated test in addition to being manually triggerable in the live demo — the demo button is not a substitute for a real test.
- No PR/merge without passing tests; test failures block merge, not just warn.

## 7. Documentation

- Every table in the schema has an inline comment explaining its purpose and its relationship to the audit trail.
- Every detection threshold has a comment explaining the reasoning behind the chosen value (even if it's "chosen empirically during hackathon build, needs real tuning").
- README must clearly separate **product code** (Guardian Agent) from **test-harness code** (toy worker agents), per the project's scope note.

## 8. Version Control

- Commit messages describe *why*, not just *what* (e.g. "Add contradiction check for memory writes to catch poisoning attempts" not "update memory.ts").
- No direct commits to `main`; all changes via PR, even solo-hackathon-speed development should keep this discipline for the audit-trail-of-the-project-itself value.
- Tag the commit/version used for the final hackathon submission explicitly (e.g. `v0.1-hackathon-submission`) so judges/testers can reproduce the exact demoed state.
