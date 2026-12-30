# MVP 1: Identidad y auditoría — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every write, over REST or MCP, is made by an identified actor with the right role and leaves an audit event.

**Architecture:** Services record events with `audit.record(...)` inside their own transaction; `idempotent_write` receives a `WriteContext` and rolls back a write that recorded nothing. REST authenticates OIDC bearer tokens in the HTTP middleware (closed by default) and checks a permission per route. The stdio MCP server runs under an identity set in its environment.

**Tech Stack:** MySQL 8.0, FastAPI, FastMCP, SQLAlchemy 2, Alembic, PyJWT, pytest.

**Spec:** `docs/alcance/alcance-mvp.md`, section "MVP 1" (US-19 to US-24).

## Global Constraints

- New Alembic revision `0005`; published revisions are never edited; checksum added to `tests/unit/test_migrations.py`.
- Rules live in `app/services/`; REST and MCP share them.
- Error codes: `UNAUTHENTICATED` 401, `FORBIDDEN` 403, `AUTH_UNAVAILABLE` 503 (retryable).
- Roles in the token: `cmdb-reader`, `cmdb-editor`, `cmdb-admin`, `cmdb-auditor`. Permissions: reader = read; editor = read, write; admin = read, write, catalog, audit; auditor = read, audit.
- No credentials with a default value in application code or `docker-compose.yml`.

## Decisions

- The reason for a change is optional (`X-Change-Reason` header, `reason` MCP argument, 500 characters): the scope asks to store it, not to require it.
- `actor` is the token's `sub`; MCP actors are stored as `mcp:<name>`, so they cannot be mistaken for a user.
- The request hash of an idempotency key includes the actor: one user cannot replay another's response.
- Append-only audit is enforced with MySQL grants, not triggers: triggers need `SUPER` with binary logging on. Migrations use a separate owner account (`MIGRATION_DATABASE_URL`).

## Review Focus

- Token signed with `none` or HMAC, or with no `exp`: 401 (Task 2).
- Unknown `kid` sent repeatedly: does not trigger one key download per request (Task 2).
- Identity provider down: 503, never open access; known keys keep working (Task 2).
- Reason with accents in the header: stored as written (Task 2).
- A write route added later without a role or an audit event: a test fails or the write rolls back (Tasks 1 and 2).

---

### Task 1: Audit trail (US-22)

**Files:** Create `app/domain/context.py`, `app/services/audit_service.py`, `db/alembic/versions/0005_audit_event.py`, `tests/integration/test_audit.py`. Modify `app/db/tx.py`, all of `app/services/*_service.py` that write.

**Interfaces — Produces:** `Principal(subject: str, name: str | None, roles: frozenset[str])` with `.can(permission) -> bool`; `WriteContext(principal, channel, request_id, reason=None)`; `audit_service.record(session, action, object_type, object_id, before=None, after=None)`; `idempotent_write(operation, *, context, key, endpoint, payload, status_code=201)`.

- [x] Tests: one event per write with actor, before and after values, reason and `request_id`; supersede leaves two events; a failed write leaves none; an idempotent retry adds none; an operation that records nothing raises and rolls back; another actor reusing a key gets 409.
- [x] Run them, see them fail; implement; `uv run pytest` green; commit.

### Task 2: Authentication and roles in REST (US-19, US-20)

**Files:** Create `app/config.py`, `app/auth.py`, `tests/integration/test_auth.py`, `tests/unit/test_auth.py`, `scripts/dev_idp.py`. Modify `app/main.py`, `app/api/deps.py`, `app/api/v1/*.py`, `tests/integration/conftest.py`.

**Interfaces — Consumes:** Task 1's `Principal`, `WriteContext`. **Produces:** `TokenVerifier(issuer, audience, jwks_url=None, roles_claim="roles").verify(token) -> Principal`; dependencies `require(permission)`, `Editor`, `CatalogAdmin`.

- [x] Unit tests: signature, issuer, audience, expiry, missing claims, algorithm, unknown `kid`, provider down, nested roles claim.
- [x] Integration tests: every route without a token is 401; table of route × role gives 403 or passes; a route missing from the table fails.
- [x] Run them, see them fail; implement; green; commit.

### Task 3: Audit query (US-23)

**Files:** Create `app/api/v1/audit.py`. Modify `app/services/audit_service.py`, `tests/integration/test_audit.py`.

- [x] Tests for `GET /api/v1/audit-events`: filters `object_type`, `object_id`, `actor`, `from`, `to`; newest first; `limit` 1 to 200 and `cursor`; editor 403, auditor 200.
- [x] Red, implement, green, commit.

### Task 4: MCP identity (US-21)

**Files:** Modify `app/mcp_server.py`, `tests/unit/test_mcp_server.py`, `tests/integration/test_mcp_tools.py`.

- [x] Tests: without `MCP_ACTOR` or `MCP_ROLES`, or with an unknown role, the process exits with a message; a reader identity gets `FORBIDDEN` on a write; events carry `mcp:<name>`, channel `MCP` and the `request_id` of the log line.
- [x] Red, implement, green, commit.

### Task 5: Safe operation (US-24)

**Files:** Create `app/db/grants.py`, `scripts/backup.py`, `scripts/dev_env.py`, `tests/integration/test_operations.py`. Modify `app/db/session.py`, `db/alembic/env.py`, `docker-compose.yml`, `.github/workflows/ci.yml`.

- [x] Tests: importing the app without `DATABASE_URL` fails with a message; the runtime account cannot `UPDATE`, `DELETE` or `TRUNCATE audit_event` and can do everything the app needs; a dump restored into an empty database has the same rows; restoring over a non-empty database is refused; a failed dump leaves no file.
- [x] Red, implement, green, commit.

### Task 6: Documentation and diagrams

- [x] `docs/seguridad.md`; update `README.md`, `docs/mcp.md`, `docs/database.md`, `AGENTS.md`, `docs/c4/workspace.dsl`.
- [x] Run the documented commands from a clean database.
