"""One JSON line per REST request or MCP call, on stderr (stdout belongs to the MCP protocol)."""
import json
import logging
import sys
import time
import uuid

logger = logging.getLogger("cmdb")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    logger.addHandler(logging.StreamHandler(sys.stderr))


def new_request_id(incoming: str | None = None) -> str:
    """Keep a caller's id if it is short and printable."""
    if incoming and len(incoming) <= 128 and incoming.isascii() and incoming.isprintable():
        return incoming
    return uuid.uuid4().hex


def log_call(
    *, request_id: str, started: float, error_code: str | None, actor: str | None = None, **target: str
) -> None:
    """`target` is endpoint=... for REST or tool=... for MCP."""
    entry = {
        "request_id": request_id,
        **target,
        "actor": actor,
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        "error_code": error_code,
    }
    logger.info(json.dumps(entry))
