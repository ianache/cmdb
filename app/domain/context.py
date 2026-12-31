"""Who is asking, what they may do, and the context every write carries."""
from dataclasses import dataclass
from typing import Literal

Permission = Literal["read", "write", "catalog", "audit"]

ROLES: dict[str, frozenset[Permission]] = {
    "cmdb-reader": frozenset({"read"}),
    "cmdb-editor": frozenset({"read", "write"}),
    "cmdb-admin": frozenset({"read", "write", "catalog", "audit"}),
    "cmdb-auditor": frozenset({"read", "audit"}),
}


@dataclass(frozen=True)
class Principal:
    subject: str
    name: str | None
    roles: frozenset[str]

    def can(self, permission: Permission) -> bool:
        return any(permission in ROLES[role] for role in self.roles)


@dataclass(frozen=True)
class WriteContext:
    principal: Principal
    channel: Literal["REST", "MCP"]
    request_id: str
    reason: str | None = None
    change_ref: str | None = None  # key of the change in the tool that manages them
    emergency: bool = False
