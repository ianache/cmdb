"""MCP tools. Same services and write path as the REST API.

Over HTTP (app/mcp_http.py) each call acts as the subject of its token. Over stdio the server is a
local process with its own database access, so it acts under one identity, set in MCP_ACTOR and
MCP_ROLES by whoever configures it.
"""
import functools
import sys
import time
from contextvars import ContextVar
from typing import Annotated, NamedTuple
from uuid import UUID

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import Middleware
from pydantic import Field

from app.config import ConfigError, required
from app.db.session import ReadSession
from app.db.tx import idempotent_write
from app.domain.context import ROLES, Permission, Principal, WriteContext
from app.domain.exceptions import DomainError, ForbiddenError
from app.observability import log_call, new_request_id
from app.schemas import (
    AgreementFilters,
    ChangeRef,
    CiFilters,
    CreateRelRequest,
    DiscrepancyFilters,
    FindingFilters,
    Id,
    IndicatorGroup,
    RegisterTestCaseRequest,
    SupersedeRelRequest,
    UserStoryInput,
    UtcDateTime,
)
from app.services import (
    agreement_service,
    baseline_service,
    ci_service,
    finding_service,
    functionality_service,
    indicator_service,
    rel_service,
    trace_service,
    verification_service,
)
from app.services.impact_service import analyze_ci_impact

mcp = FastMCP("cmdb-traceability", mask_error_details=True)

IdempotencyKey = Annotated[str, Field(min_length=8, max_length=128)]
Reason = Annotated[str | None, Field(max_length=500, description="Why the change is made; kept in the audit trail")]
ChangeKey = Annotated[ChangeRef | None, Field(description="Key of the change in the tool that manages them")]
Emergency = Annotated[bool, Field(description="Go ahead without a change; it stays pending until somebody gives one")]

identity: Principal | None = None  # over stdio
_request_id: ContextVar[str] = ContextVar("mcp_request_id")


def load_identity() -> Principal:
    name = required("MCP_ACTOR")
    if len(name) > 200:
        raise ConfigError("MCP_ACTOR is too long: at most 200 characters")
    roles = frozenset(r.strip() for r in required("MCP_ROLES").split(",") if r.strip())
    if not roles:
        raise ConfigError(f"MCP_ROLES is empty. Use {', '.join(ROLES)}")
    if unknown := roles - ROLES.keys():
        raise ConfigError(f"MCP_ROLES has unknown roles: {', '.join(sorted(unknown))}. Use {', '.join(ROLES)}")
    # The prefix keeps a server from passing for the user of a token.
    return Principal(f"mcp:{name}", name, roles)


def _caller() -> Principal | None:
    token = get_access_token()
    return token.claims["principal"] if token else identity


def _error_code(exc: BaseException) -> str:
    link: BaseException | None = exc
    while link is not None:
        if isinstance(link, DomainError):
            return link.code
        if type(link).__name__ == "ValidationError":
            return "INVALID_ARGUMENT"
        link = link.__cause__ or link.__context__
    # A ToolError with nothing behind it is one of our own argument checks.
    return "INVALID_ARGUMENT" if isinstance(exc, ToolError) else "INTERNAL_ERROR"


class CallLog(Middleware):
    """Logs every call, including those rejected before the tool runs."""

    async def on_call_tool(self, context, call_next):
        caller = _caller()
        request_id, started, error_code = new_request_id(), time.perf_counter(), None
        _request_id.set(request_id)
        try:
            return await call_next(context)
        except Exception as exc:
            error_code = _error_code(exc)
            raise
        finally:
            log_call(
                request_id=request_id, started=started, error_code=error_code,
                actor=caller and caller.subject, tool=context.message.name,
            )


mcp.add_middleware(CallLog())


def tool(permission: Permission):
    """Register a tool that needs `permission` and reports domain errors with their code."""

    def register(function):
        @functools.wraps(function)
        def wrapper(*args, **kwargs):
            try:
                caller = _caller()
                if caller is None or not caller.can(permission):
                    raise ForbiddenError(f"The caller lacks the '{permission}' permission")
                return function(*args, **kwargs)
            except DomainError as exc:
                retry = " (retryable=true)" if exc.retryable else ""
                raise ToolError(f"{exc.code}: {exc}{retry}") from exc

        return mcp.tool()(wrapper)

    return register


class _Change(NamedTuple):
    reason: str | None
    change_ref: str | None
    emergency: bool


def _write(operation, name: str, arguments: dict, change: _Change, key: str | None = None) -> dict:
    context = WriteContext(_caller(), "MCP", _request_id.get(), *change)
    return idempotent_write(operation, context=context, key=key, endpoint=f"MCP:{name}", payload=arguments)


@tool("write")
def tool_create_rel_atomic(
    payload: CreateRelRequest,
    idempotency_key: IdempotencyKey,
    reason: Reason = None,
    change_ref: ChangeKey = None,
    emergency: Emergency = False,
) -> dict:
    """Create a relation between two CIs, with both roles, in one transaction."""
    return _write(
        lambda s: rel_service.create_rel(s, payload),
        "tool_create_rel_atomic", payload.model_dump(mode="json"),
        _Change(reason, change_ref, emergency), idempotency_key,
    )


@tool("write")
def tool_supersede_rel(
    rel_guid: UUID,
    payload: SupersedeRelRequest,
    idempotency_key: IdempotencyKey,
    reason: Reason = None,
    change_ref: ChangeKey = None,
    emergency: Emergency = False,
) -> dict:
    """Close an open relation and create its successor in one transaction."""
    return _write(
        lambda s: rel_service.supersede_rel(s, str(rel_guid), payload),
        "tool_supersede_rel", {"rel_guid": str(rel_guid)} | payload.model_dump(mode="json"),
        _Change(reason, change_ref, emergency), idempotency_key,
    )


@tool("write")
def tool_link_functionality_edge(
    parent_id: int,
    child_id: int,
    reason: Reason = None,
    change_ref: ChangeKey = None,
    emergency: Emergency = False,
) -> dict:
    """Make child_id a sub-functionality of parent_id. Cycles are rejected."""
    return _write(
        lambda s: functionality_service.link_edge(s, parent_id, child_id),
        "tool_link_functionality_edge", {}, _Change(reason, change_ref, emergency),
    )


@tool("write")
def tool_create_user_story(
    payload: UserStoryInput,
    reason: Reason = None,
    change_ref: ChangeKey = None,
    emergency: Emergency = False,
) -> dict:
    """Create a user story of one functionality, with its acceptance criteria."""
    return _write(
        lambda s: trace_service.create_user_story(s, payload),
        "tool_create_user_story", {}, _Change(reason, change_ref, emergency),
    )


@tool("write")
def tool_register_test_case(
    payload: RegisterTestCaseRequest,
    reason: Reason = None,
    change_ref: ChangeKey = None,
    emergency: Emergency = False,
) -> dict:
    """Register a test case of a functionality, optionally traced to acceptance criteria."""
    return _write(
        lambda s: trace_service.register_test_case(s, payload),
        "tool_register_test_case", {}, _Change(reason, change_ref, emergency),
    )


@tool("read")
def tool_search_cis(filters: CiFilters | None = None) -> dict:
    """Find CIs and their ids, by text, type, stage, attributes or who answers for them."""
    with ReadSession() as session:
        return ci_service.search_cis(session, filters or CiFilters())


@tool("read")
def tool_analyze_change_impact(ci_id: int, as_of: UtcDateTime | None = None, max_depth: int = 5) -> dict:
    """Services (with offerings and path), CIs, functionalities, stories, criteria and tests a CI change affects."""
    if not 0 <= max_depth <= 20:
        raise ToolError("max_depth must be between 0 and 20")
    with ReadSession() as session:
        return analyze_ci_impact(session, ci_id=ci_id, as_of=as_of, max_depth=max_depth)


@tool("read")
def tool_list_discrepancies(filters: DiscrepancyFilters | None = None) -> dict:
    """Where the CMDB does not match a source or what a person found, and how each case was resolved."""
    with ReadSession() as session:
        return verification_service.discrepancies(session, filters or DiscrepancyFilters())


@tool("read")
def tool_compare_baseline(baseline_id: Id, against: Id | None = None) -> dict:
    """CIs and relations added, removed and changed since a baseline, up to another one or up to now."""
    with ReadSession() as session:
        return baseline_service.compare(session, baseline_id, against)


@tool("read")
def tool_list_agreements(filters: AgreementFilters | None = None) -> dict:
    """Agreements with suppliers, by status, supplier, CI covered or how soon they end."""
    with ReadSession() as session:
        return agreement_service.search(session, filters or AgreementFilters())


@tool("read")
def tool_list_findings(filters: FindingFilters | None = None) -> dict:
    """Findings of external tools on CIs, such as vulnerabilities, by CI, who answers for it or severity."""
    with ReadSession() as session:
        return finding_service.search(session, filters or FindingFilters())


@tool("read")
def tool_get_indicators(group_by: IndicatorGroup | None = None) -> dict:
    """How complete, accurate and current the information of the CIs in use is, with its formula."""
    with ReadSession() as session:
        return indicator_service.indicators(session, group_by)


if __name__ == "__main__":
    try:
        identity = load_identity()
    except ConfigError as exc:
        sys.exit(str(exc))
    mcp.run()  # stdio
