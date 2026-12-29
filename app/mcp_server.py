"""MCP tools. Same services and write path as the REST API."""
import functools
import time
from typing import Annotated
from uuid import UUID

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware
from pydantic import Field

from app.db.session import SessionLocal
from app.db.tx import idempotent_write
from app.domain.exceptions import DomainError
from app.observability import log_call, new_request_id
from app.schemas import (
    CreateRelRequest,
    RegisterTestCaseRequest,
    SupersedeRelRequest,
    UserStoryInput,
    UtcDateTime,
)
from app.services import functionality_service, rel_service, trace_service
from app.services.impact_service import analyze_ci_impact

mcp = FastMCP("cmdb-traceability", mask_error_details=True)

IdempotencyKey = Annotated[str, Field(min_length=8, max_length=128)]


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
        request_id, started, error_code = new_request_id(), time.perf_counter(), None
        try:
            return await call_next(context)
        except Exception as exc:
            error_code = _error_code(exc)
            raise
        finally:
            log_call(request_id=request_id, started=started, error_code=error_code, tool=context.message.name)


mcp.add_middleware(CallLog())


def tool(function):
    """Register a tool that reports domain errors with their code."""

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except DomainError as exc:
            retry = " (retryable=true)" if exc.retryable else ""
            raise ToolError(f"{exc.code}: {exc}{retry}") from exc

    return mcp.tool()(wrapper)


def _write(operation, name: str, arguments: dict, key: str | None = None) -> dict:
    return idempotent_write(operation, key=key, endpoint=f"MCP:{name}", payload=arguments)


@tool
def tool_create_rel_atomic(payload: CreateRelRequest, idempotency_key: IdempotencyKey) -> dict:
    """Create a relation between two CIs, with both roles, in one transaction."""
    return _write(
        lambda s: rel_service.create_rel(s, payload),
        "tool_create_rel_atomic", payload.model_dump(mode="json"), idempotency_key,
    )


@tool
def tool_supersede_rel(rel_guid: UUID, payload: SupersedeRelRequest, idempotency_key: IdempotencyKey) -> dict:
    """Close an open relation and create its successor in one transaction."""
    return _write(
        lambda s: rel_service.supersede_rel(s, str(rel_guid), payload),
        "tool_supersede_rel", {"rel_guid": str(rel_guid)} | payload.model_dump(mode="json"), idempotency_key,
    )


@tool
def tool_link_functionality_edge(parent_id: int, child_id: int) -> dict:
    """Make child_id a sub-functionality of parent_id. Cycles are rejected."""
    return _write(
        lambda s: functionality_service.link_edge(s, parent_id, child_id), "tool_link_functionality_edge", {}
    )


@tool
def tool_create_user_story(payload: UserStoryInput) -> dict:
    """Create a user story of one functionality, with its acceptance criteria."""
    return _write(lambda s: trace_service.create_user_story(s, payload), "tool_create_user_story", {})


@tool
def tool_register_test_case(payload: RegisterTestCaseRequest) -> dict:
    """Register a test case of a functionality, optionally traced to acceptance criteria."""
    return _write(lambda s: trace_service.register_test_case(s, payload), "tool_register_test_case", {})


@tool
def tool_analyze_change_impact(ci_id: int, as_of: UtcDateTime | None = None, max_depth: int = 5) -> dict:
    """CIs, functionalities, stories, criteria and test cases affected by changing a CI."""
    if not 0 <= max_depth <= 20:
        raise ToolError("max_depth must be between 0 and 20")
    with SessionLocal() as session:
        return analyze_ci_impact(session, ci_id=ci_id, as_of=as_of, max_depth=max_depth)


if __name__ == "__main__":
    mcp.run()  # stdio
