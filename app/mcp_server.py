from fastmcp import FastMCP
from app.db.session import SessionLocal
from app.schemas import CreateRelRequest, RegisterTestCaseRequest
from app.services.impact_service import analyze_ci_impact
from app.services.rel_service import create_rel_atomic
from app.services.trace_service import register_test_case

mcp = FastMCP("cmdb-traceability")


@mcp.tool()
def tool_create_rel_atomic(payload: CreateRelRequest) -> dict:
    with SessionLocal() as session, session.begin():
        return create_rel_atomic(session, payload)


@mcp.tool()
def tool_register_test_case(payload: RegisterTestCaseRequest) -> dict:
    with SessionLocal() as session, session.begin():
        return register_test_case(session, payload)


@mcp.tool()
def tool_analyze_change_impact(ci_id: int, as_of: str | None = None, max_depth: int = 5) -> dict:
    with SessionLocal() as session:
        return analyze_ci_impact(session, ci_id=ci_id, as_of=as_of, max_depth=max_depth)


if __name__ == "__main__":
    mcp.run()  # stdio
