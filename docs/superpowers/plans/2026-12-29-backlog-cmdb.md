# Backlog CMDB Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement US-01 to US-18 of the backlog.

**Architecture:** Routers and MCP tools are thin; rules live in `app/services/`. Every write goes through `app/db/tx.py` (one transaction, lock retries, idempotency). Errors are `DomainError` subclasses carrying code and HTTP status.

**Tech Stack:** MySQL 8.0 (InnoDB), FastAPI, FastMCP, SQLAlchemy 2, pytest.

**Spec:** `docs/prd/backlog-user-stories.md`

## Global Constraints

- `utf8mb4_0900_ai_ci`, `READ COMMITTED`; datetimes stored as UTC without offset.
- Codes: `DOMAIN_ARITY_VIOLATION` 422, `DOMAIN_CI_TYPE_MISMATCH` 409, `DOMAIN_TEMPORAL_OVERLAP` 409, `DOMAIN_DAG_CYCLE_DETECTED` 409, `DOMAIN_NOT_FOUND` 404, `CONCURRENCY_DEADLOCK` 503.
- No business logic in routers or tools (AC-17.1).

**Process note:** the backlog was taken as the approved spec, so no brainstorming round was held. Tasks 1 and 2 were built test-first before this plan was written.

## Review Focus

- Concurrent writes on the same CI pair or DAG: exactly one wins (tests in Tasks 1 and 2).
- Datetimes with offsets in bodies and `as_of`: converted to UTC, not truncated (Tasks 1 and 3).
- Repeated or concurrent `Idempotency-Key`: one effect, same response (Task 1).
- Impact over diamonds and cyclic CI relations: finishes, no duplicates (Task 3).
- MCP stdio with logging on: stdout carries only protocol messages (Task 5).

---

### Task 1: Catalogs, CIs and relations (US-01 to US-09)
- [x] Tests in `tests/integration/test_catalogs.py`, `test_rels.py`; implementation; commit.

### Task 2: Functionality DAG and traceability (US-10 to US-15)
- [x] Tests in `tests/integration/test_functionalities.py`; implementation; commit.

### Task 3: Impact analysis (US-16)

**Files:** Modify `app/services/impact_service.py`, `app/api/v1/impact.py`; Test `tests/integration/test_impact.py`.

**Interfaces:** Produces `analyze_ci_impact(session, ci_id: int, as_of: datetime | None = None, max_depth: int = 5) -> dict` with `root_ci_id`, `impacted_ci_ids`, `impacts[]` (`functionality_id`, counts, `user_story_ids`, `acceptance_criteria_ids`, `test_case_ids`).

- [x] Failing tests: relations outside `as_of` ignored; diamond listed once; ids and counts exact; `max_depth=0` keeps only the root; unknown CI is 404; bad `as_of` is 422.
- [x] Run `uv run pytest tests/integration/test_impact.py` and see them fail; implement; see them pass; commit.

### Task 4: MCP tools in parity with REST (US-17)

**Files:** Modify `app/mcp_server.py`, `docs/mcp.md`; Test `tests/unit/test_mcp_server.py`, `tests/integration/test_mcp_tools.py`.

**Interfaces:** `tool_create_rel_atomic(payload, idempotency_key)`, `tool_supersede_rel(rel_guid, payload, idempotency_key)`, `tool_link_functionality_edge(parent_id, child_id)`, `tool_create_user_story(payload)`, `tool_register_test_case(payload)`, `tool_analyze_change_impact(ci_id, as_of=None, max_depth=5)`. Domain errors raise `ToolError("CODE: message")`.

- [x] Failing tests: six tools listed; impact equals REST; a domain error carries its code; supersede works and replays.
- [x] Implement; pass; commit.

### Task 5: Structured logs and `request_id` (US-18)

**Files:** Create `app/observability.py`; Modify `app/main.py`, `app/mcp_server.py`, `app/api/errors.py`; Test `tests/integration/test_observability.py`.

**Interfaces:** `log_call(request_id: str, name: str, started: float, error_code: str | None)`; JSON lines on stderr with `request_id`, `endpoint` or `tool`, `duration_ms`, `error_code`.

- [x] Failing tests: `X-Request-ID` returned (and echoed when sent); log line has the fields for success and domain error; MCP call logs `tool`.
- [x] Implement; pass; commit.

### Task 6: Seed, CI and docs (US-01, US-02)

**Files:** Modify `db/seed/V2__seed_catalogs_and_examples.sql`, `.github/workflows/ci.yml`, `README.md`, `docs/mcp.md`, `docs/c4/workspace.dsl`.

- [x] Seed *Portal Web / Microservice Kilometraje* idempotently (AC-01.3); CI applies it twice.
- [x] Update guide, README and C4; run the whole suite on a fresh database.
- [x] Whole-branch review by a fresh reviewer; fix Critical and Important findings.

Deferred from the review, to decide with the product owner: two zero-length relations (`from_date == thru_date`) do not conflict; a test case may trace a criterion of another functionality; a relation created with a future `thru_date` cannot be shortened.
