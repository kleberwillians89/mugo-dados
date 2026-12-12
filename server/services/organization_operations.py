"""Operational settings only. No financial inputs, labels or amounts."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Department = Literal["Social Media","Redação","Atendimento","Planejamento","Produção","Mídia","Relacionamento"]

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class Allocation(Strict):
    client_id: str = Field(min_length=1,max_length=200)
    basis_points: int = Field(ge=1,le=10000)

class Worker(Strict):
    user_id: str = Field(pattern=r"^[a-f0-9-]{36}$")
    department: Department
    weekly_minutes: int | None = Field(ge=0,le=10080)
    allocations: list[Allocation] = Field(max_length=1000)

    @model_validator(mode="after")
    def unique_allocations(self):
        if len({a.client_id for a in self.allocations})!=len(self.allocations) or sum(a.basis_points for a in self.allocations)>10000:
            raise ValueError("Invalid allocation")
        return self

class Company(Strict):
    client_id: str = Field(min_length=1,max_length=200)
    kind: Literal["external","internal"]
    planned_work_count: int | None = Field(ge=0,le=1000000)

class OperationalSnapshot(Strict):
    model: Literal["agency","network"] | None
    reviewed: bool
    workers: list[Worker] = Field(max_length=1000)
    companies: list[Company] = Field(max_length=1000)

    @model_validator(mode="after")
    def unique_scope(self):
        if len({w.user_id for w in self.workers})!=len(self.workers) or len({c.client_id for c in self.companies})!=len(self.companies):
            raise ValueError("Duplicate configuration")
        if self.model=="network" and any(c.kind!="internal" for c in self.companies):
            raise ValueError("Invalid network configuration")
        return self

class OperationalChange(Strict):
    expected_version: int = Field(ge=0,lt=9007199254740991)
    scope_token: str = Field(pattern=r"^[a-f0-9]{32}$")
    snapshot: OperationalSnapshot
