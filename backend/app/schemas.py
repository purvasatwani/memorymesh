import re
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator

SOURCE_TYPES = ("user_input", "uploaded_document", "imported_csv", "system_inference", "verified_admin")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterIn(BaseModel):
    org_name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=200)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def _e(cls, v):
        if not _EMAIL.match(v):
            raise ValueError("invalid email")
        return v.lower()


class LoginIn(BaseModel):
    email: str
    password: str


class UserIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["admin", "analyst", "viewer"] = "analyst"

    @field_validator("email")
    @classmethod
    def _e(cls, v):
        if not _EMAIL.match(v):
            raise ValueError("invalid email")
        return v.lower()


class MemoryIn(BaseModel):
    text: str = Field(min_length=3, max_length=20000, description="One or more statements")
    source_name: str = Field(default="Manual entry", max_length=200)
    source_type: Literal["user_input", "system_inference", "verified_admin"] = "user_input"
    author: str | None = Field(default=None, max_length=200)
    author_role: str | None = Field(default=None, max_length=100)
    observed_at: datetime | None = None
    dry_run: bool = False


class ExtractIn(BaseModel):
    text: str = Field(min_length=3, max_length=20000)
    reference_date: datetime | None = None


class ResolveIn(BaseModel):
    action: Literal["approve", "reject", "coexist", "request_verification"]
    note: str | None = Field(default=None, max_length=1000)


class QueryIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    context_memory_ids: list[int] | None = None


class ImpactIn(BaseModel):
    entity_id: int | None = None
    statement: str | None = Field(default=None, max_length=1000)


class SettingsIn(BaseModel):
    org_name: str | None = Field(default=None, max_length=120)
    settings: dict | None = None


class RoleIn(BaseModel):
    role: Literal["admin", "analyst", "viewer"]


class DemoRunIn(BaseModel):
    ids: list[int] | None = None
