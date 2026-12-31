from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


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
PartyKind = Literal["PERSON", "TEAM", "SUPPLIER"]
ImpactDirection = Literal["BOTH", "TO_SLOT_1", "TO_SLOT_2"]
OfferingStatus = Literal["DRAFT", "PUBLISHED", "RETIRED"]
FindingStatus = Literal["OPEN", "ACCEPTED", "FIXED", "FALSE_POSITIVE"]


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


class _ByResponsible(Strict):
    party_id: Id | None = Field(default=None, description="Who currently answers for the CI, in any role")
    responsible_role: ResponsibleRole | None = Field(default=None, description="Narrows party_id to one role")

    @model_validator(mode="after")
    def _role_needs_party(self):
        if self.responsible_role and not self.party_id:
            raise ValueError("responsible_role needs party_id")
        return self


class CiCriteria(_ByResponsible):
    q: str | None = Field(default=None, min_length=1, max_length=200, description="Text in the name or external key")
    ci_type: Code | None = Field(default=None, description="Code of the CI type")
    status: Stage | None = None
    environment: Environment | None = None
    criticality: Criticality | None = None
    classification: Classification | None = None
    incomplete: bool | None = Field(default=None, description="Only CIs with, or without, missing information")


class CiFilters(CiCriteria):
    overdue: bool | None = Field(default=None, description="Only CIs in use whose verification is, or is not, overdue")
    in_use: bool | None = Field(default=None, description="Only CIs in ACTIVE or MAINTENANCE, or in any other stage")
    owned: bool | None = Field(default=None, description="Only CIs with, or without, an owner")
    discrepant: bool | None = Field(default=None, description="Only CIs with, or without, open discrepancies")
    covered: bool | None = Field(default=None, description="Only CIs with, or without, an agreement in force")
    underclassified: bool | None = Field(
        default=None, description="Only CIs whose classification is, or is not, below that of the data they handle"
    )
    agreement_id: Id | None = Field(default=None, description="Only the CIs in this agreement")
    cursor: Id | None = Field(default=None, description="next_cursor of the previous page")
    limit: int = Field(default=50, ge=1, le=200)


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
    handles_data: bool = Field(default=False, description="The CI in role 1 handles the data in role 2")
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
    from_date: UtcDateTime | None = Field(default=None, description="Of the anchor; since always if missing")


class FunctionalityPatch(Strict):
    anchor_ci_id: Id
    from_date: UtcDateTime | None = None  # now


class EdgeChildInput(Strict):
    child_functionality_id: Id
    from_date: UtcDateTime | None = None  # now


class CloseEdgeRequest(Strict):
    thru_date: UtcDateTime | None = None  # now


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


ChangeRef = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Attribute = Literal["name", "description", "environment", "criticality", "classification"]
Priority = Annotated[int, Field(ge=1, le=1000)]


class ChangeRule(Strict):
    environment: Environment
    criticality: Criticality
    required: bool


class ChangePolicyInput(Strict):
    """Only the given pairs change."""

    rules: list[ChangeRule] = Field(min_length=1, max_length=16)


class RegularizeRequest(Strict):
    change_ref: ChangeRef


class SourceInput(Strict):
    code: Code
    name: str = Field(min_length=1, max_length=200)
    priority: Priority = Field(default=100, description="The lowest number wins")
    attribute_priorities: dict[Attribute, Priority] = Field(default_factory=dict)


class SourcePatch(Strict):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    priority: Priority | None = None
    attribute_priorities: dict[Attribute, Priority] = Field(default_factory=dict)


class LoadItem(CiAttributes):
    """A field that is missing, null or empty says nothing about the CI."""

    source_key: str = Field(min_length=1, max_length=128, description="Its key in the source")
    external_key: str | None = Field(
        default=None, min_length=1, max_length=128, description="Its key here, the first time; source_key if missing"
    )
    ci_type: Code
    name: str = Field(min_length=1, max_length=200)

    @field_validator("external_key", "description", "environment", "criticality", "classification", mode="before")
    @classmethod
    def _empty_is_missing(cls, value):
        return None if value == "" else value


class LoadInput(Strict):
    items: list[LoadItem] = Field(min_length=1, max_length=1000)
    dry_run: bool = Field(default=False, description="Tell what it would do, without doing it")

    @model_validator(mode="after")
    def _once_each(self):
        for keys in (
            [item.source_key for item in self.items],
            [(item.external_key or item.source_key).casefold() for item in self.items],
        ):
            if repeated := sorted({key for key, times in Counter(keys).items() if times > 1}):
                raise ValueError(f"Repeated keys: {', '.join(repeated[:5])}")
        return self


class DifferenceInput(Strict):
    attribute: Attribute | Literal["other"] = Field(description="`other` for what no attribute holds")
    found: LongText = Field(min_length=1)

    @model_validator(mode="after")
    def _fits_the_attribute(self):
        if self.attribute != "other":
            CiPatch(**{self.attribute: self.found})
        return self


class VerificationInput(Strict):
    result: Literal["MATCH", "MISMATCH"]
    verified_at: UtcDateTime | None = None  # now
    note: Note | None = None
    differences: list[DifferenceInput] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _differences_only_if_it_differs(self):
        if (self.result == "MISMATCH") != bool(self.differences):
            raise ValueError("MISMATCH needs differences, and MATCH has none")
        attributes = [d.attribute for d in self.differences if d.attribute != "other"]
        if len(attributes) != len(set(attributes)):
            raise ValueError("An attribute can only differ in one way")
        return self


class VerificationPolicyInput(Strict):
    """Only the given criticalities change."""

    days: dict[Criticality, Annotated[int, Field(ge=1, le=3650)]] = Field(min_length=1)


class DiscrepancyFilters(Strict):
    open: bool | None = Field(default=True, description="Only the ones without, or with, a resolution")
    ci_id: Id | None = None
    source: Code | None = None
    cursor: Id | None = Field(default=None, description="next_cursor of the previous page")
    limit: int = Field(default=50, ge=1, le=200)


class ResolveRequest(Strict):
    resolution: Literal["ACCEPT", "KEEP", "FIXED"] = Field(
        description="ACCEPT writes the value found, KEEP leaves the recorded one, FIXED was corrected otherwise"
    )
    note: Note


class BaselineInput(Strict):
    code: Code
    name: str = Field(min_length=1, max_length=200)
    ci_ids: list[Id] | None = Field(default=None, min_length=1, max_length=10_000)
    filters: CiCriteria | None = Field(default=None, description="Every CI, if it is empty")

    @model_validator(mode="after")
    def _one_scope(self):
        if (self.ci_ids is None) == (self.filters is None):
            raise ValueError("Give either ci_ids or filters")
        return self


class AgreementInput(Strict):
    code: Code
    name: str = Field(min_length=1, max_length=200)
    supplier_id: Id
    start_date: date
    end_date: date | None = Field(default=None, description="Last day it is in force; indefinite if missing")


class AgreementPatch(Strict):
    """A field that is missing or null keeps its value."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    start_date: date | None = None
    end_date: date | None = None


class CoverInput(Strict):
    ci_ids: list[Id] = Field(min_length=1, max_length=1000)


class AgreementFilters(Strict):
    status: Literal["UPCOMING", "ACTIVE", "EXPIRED"] | None = None
    supplier_id: Id | None = None
    ci_id: Id | None = Field(default=None, description="Only the ones that cover this CI")
    expires_within_days: int | None = Field(default=None, ge=0, le=3650, description="From today; 0 is only today")
    cursor: Id | None = Field(default=None, description="next_cursor of the previous page")
    limit: int = Field(default=50, ge=1, le=200)


class FindingItem(Strict):
    """The CI goes in ci_id or in ci_key. A missing reference or url says nothing about it."""

    finding_key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)] = Field(
        description="Its key in the source"
    )
    ci_id: Id | None = None
    ci_key: str | None = Field(
        default=None, min_length=1, max_length=128, description="Key of the CI in the source, or else its external_key"
    )
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    severity: Criticality
    status: FindingStatus
    reference: str | None = Field(default=None, min_length=1, max_length=128, description="Such as a CVE")
    url: str | None = Field(default=None, max_length=500, pattern="^https?://")

    @model_validator(mode="after")
    def _one_ci(self):
        if (self.ci_id is None) == (self.ci_key is None):
            raise ValueError("Give either ci_id or ci_key")
        return self


class FindingsInput(Strict):
    items: list[FindingItem] = Field(min_length=1, max_length=1000)


class FindingFilters(_ByResponsible):
    open: bool | None = Field(default=True, description="Only the ones in OPEN, or in any other status")
    ci_id: Id | None = None
    severity: Criticality | None = None
    source: Code | None = None
    cursor: Id | None = Field(default=None, description="next_cursor of the previous page")
    limit: int = Field(default=50, ge=1, le=200)


IndicatorGroup = Literal["ci_type", "owner"]
