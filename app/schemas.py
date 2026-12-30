from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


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
MAX_INT = 2**31 - 1
Code = Annotated[str, Field(min_length=1, max_length=64)]
LongText = Annotated[str, Field(max_length=16000)]  # fits a TEXT column even with 4-byte characters


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CiTypeInput(Strict):
    code: Code
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    is_service: bool = Field(default=False, description="Its CIs can have offerings and show up as impacted services")


# Each list is also a CHECK in the database: changing one takes a migration.
Stage = Literal["PLANNED", "BUILD", "ACTIVE", "MAINTENANCE", "RETIRED"]
Environment = Literal["PRODUCTION", "STAGING", "TEST", "DEVELOPMENT"]
Criticality = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
Classification = Literal["PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED"]
ResponsibleRole = Literal["OWNER", "CUSTODIAN", "SUPPORT"]
PartyKind = Literal["PERSON", "TEAM"]
ImpactDirection = Literal["BOTH", "TO_SLOT_1", "TO_SLOT_2"]
OfferingStatus = Literal["DRAFT", "PUBLISHED", "RETIRED"]


class CiAttributes(Strict):
    description: LongText | None = None
    environment: Environment | None = None
    criticality: Criticality | None = None
    classification: Classification | None = None


class CiInput(CiAttributes):
    ci_type_id: Id
    external_key: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=200)
    status: Literal["PLANNED", "BUILD"] = "PLANNED"  # active needs an owner, so it comes later


class CiPatch(CiAttributes):
    """A field that is missing or null keeps its value."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: Stage | None = None


class CiFilters(Strict):
    q: str | None = Field(default=None, min_length=1, max_length=200, description="Text in the name or external key")
    ci_type: Code | None = Field(default=None, description="Code of the CI type")
    status: Stage | None = None
    environment: Environment | None = None
    criticality: Criticality | None = None
    classification: Classification | None = None
    party_id: Id | None = Field(default=None, description="Who currently answers for it, in any role")
    responsible_role: ResponsibleRole | None = Field(default=None, description="Narrows party_id to one role")
    incomplete: bool | None = Field(default=None, description="Only CIs with, or without, missing information")
    cursor: Id | None = Field(default=None, description="next_cursor of the previous page")
    limit: int = Field(default=50, ge=1, le=200)

    @model_validator(mode="after")
    def _role_needs_party(self):
        if self.responsible_role and not self.party_id:
            raise ValueError("responsible_role needs party_id")
        return self


class PartyInput(Strict):
    kind: PartyKind
    external_key: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=200)


class PartyPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None


class ResponsibleInput(Strict):
    role: ResponsibleRole
    party_id: Id
    from_date: UtcDateTime | None = None  # now


class CloseResponsibleRequest(Strict):
    thru_date: UtcDateTime | None = None  # now


class OfferingInput(Strict):
    service_ci_id: Id
    code: Code
    name: str = Field(min_length=1, max_length=200)
    description: LongText | None = None
    availability_target: Decimal = Field(gt=0, le=100, decimal_places=3, description="Percentage")
    support_hours: str = Field(min_length=1, max_length=200)
    resolution_minutes: int = Field(gt=0, le=MAX_INT)


class OfferingPatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: LongText | None = None
    availability_target: Decimal | None = Field(default=None, gt=0, le=100, decimal_places=3)
    support_hours: str | None = Field(default=None, min_length=1, max_length=200)
    resolution_minutes: int | None = Field(default=None, gt=0, le=MAX_INT)
    status: OfferingStatus | None = None


class RelRoleTypeInput(Strict):
    role_slot: int
    allowed_ci_type_ids: list[Id] = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(max_length=500)


class RelTypeInput(Strict):
    code: Code
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(max_length=500)
    impact_direction: ImpactDirection = Field(default="BOTH", description="The role that a change in the other reaches")
    roles: list[RelRoleTypeInput] = Field(default_factory=list)  # arity is a domain rule, checked in the service


class RoleTypesInput(Strict):
    role_slot: Literal[1, 2]
    add_ci_type_ids: list[Id] = Field(min_length=1, max_length=100)


class RelTypePatch(Strict):
    impact_direction: ImpactDirection | None = None
    roles: list[RoleTypesInput] = Field(default_factory=list, max_length=2)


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


