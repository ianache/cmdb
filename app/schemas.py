from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator


class RelRoleInput(BaseModel):
    role_slot: Literal[1, 2]
    rel_role_type_id: int = Field(gt=0)
    ci_id: int = Field(gt=0)


class CreateRelRequest(BaseModel):
    guid: UUID
    rel_type_id: int = Field(gt=0)
    from_date: datetime
    thru_date: datetime | None = None
    roles: list[RelRoleInput] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def validate_dates_and_slots(self) -> "CreateRelRequest":
        if self.thru_date is not None and self.from_date > self.thru_date:
            raise ValueError("from_date must be <= thru_date")
        slots = {r.role_slot for r in self.roles}
        if slots != {1, 2}:
            raise ValueError("roles must contain exact slots 1 and 2")
        return self


class SupersedeRelRequest(BaseModel):
    effective_date: datetime
    new_guid: UUID
    new_roles: list[RelRoleInput] = Field(min_length=2, max_length=2)


class FunctionalityEdgeInput(BaseModel):
    parent_functionality_id: int = Field(gt=0)
    child_functionality_id: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_non_self(self) -> "FunctionalityEdgeInput":
        if self.parent_functionality_id == self.child_functionality_id:
            raise ValueError("parent and child functionality must differ")
        return self


class RegisterTestCaseRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=255)
    functionality_id: int = Field(gt=0)
    ac_ids: list[int] = Field(default_factory=list)
    steps_ref: str | None = Field(default=None, max_length=500)
