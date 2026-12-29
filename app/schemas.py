from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def to_utc_naive(value: datetime) -> datetime:
    """The database stores UTC without offset; inputs without offset are taken as UTC."""
    if value.tzinfo is None:
        return value
    try:
        return value.astimezone(UTC).replace(tzinfo=None)
    except OverflowError as exc:
        raise ValueError("datetime is out of range") from exc


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


UtcDateTime = Annotated[datetime, AfterValidator(to_utc_naive)]
Id = Annotated[int, Field(gt=0)]
Code = Annotated[str, Field(min_length=1, max_length=64)]
LongText = Annotated[str, Field(max_length=16000)]  # fits a TEXT column even with 4-byte characters


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CiTypeInput(Strict):
    code: Code
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)


class CiInput(Strict):
    ci_type_id: Id
    external_key: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=200)
    status: str = Field(default="ACTIVE", min_length=1, max_length=32)


class CiPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: str | None = Field(default=None, min_length=1, max_length=32)


class RelRoleTypeInput(Strict):
    role_slot: int
    allowed_ci_type_id: Id
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(max_length=500)


class RelTypeInput(Strict):
    code: Code
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(max_length=500)
    roles: list[RelRoleTypeInput] = Field(default_factory=list)  # arity is a domain rule, checked in the service


class RelRoleInput(Strict):
    role_slot: int
    rel_role_type_id: Id
    ci_id: Id


class CreateRelRequest(Strict):
    guid: UUID
    rel_type_id: Id
    from_date: UtcDateTime
    thru_date: UtcDateTime | None = None
    roles: list[RelRoleInput]


class CloseRelRequest(Strict):
    thru_date: UtcDateTime


class SupersedeRelRequest(Strict):
    effective_date: UtcDateTime
    new_guid: UUID
    new_roles: list[RelRoleInput]


class FunctionalityInput(Strict):
    code: Code
    name: str = Field(min_length=1, max_length=200)
    description: LongText | None = None
    anchor_ci_id: Id


class EdgeChildInput(Strict):
    child_functionality_id: Id


class EpicInput(Strict):
    external_key: Code
    title: str = Field(min_length=1, max_length=255)


class AcInput(Strict):
    code: Code
    description: LongText = Field(min_length=1)


class UserStoryInput(Strict):
    external_key: Code
    title: str = Field(min_length=1, max_length=255)
    functionality_id: Id
    epic_id: Id | None = None
    acceptance_criteria: list[AcInput] = Field(default_factory=list)


class RegisterTestCaseRequest(Strict):
    code: Code
    title: str = Field(min_length=1, max_length=255)
    functionality_id: Id
    ac_ids: list[int] = Field(default_factory=list)
    steps_ref: str | None = Field(default=None, max_length=500)


