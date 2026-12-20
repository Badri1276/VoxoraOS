"""Pydantic request and response schemas for employee endpoints."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class EmployeeCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    role: str = Field(min_length=1, max_length=100)
    instructions: str = Field(min_length=1, max_length=5000)
    language: str = Field(default="te-IN", min_length=2, max_length=35)
    code_mixing: StrictBool = False
    voice: str = Field(default="Shivani", min_length=1, max_length=80)
    tts_model: str | None = Field(default=None, pattern=r"^timbre-v(?:2\.5|3\.0)$")
    stt_model: str = Field(default="prisma-v3.0", pattern=r"^prisma-v(?:2\.5|3\.0)$")


class EmployeeUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=80)
    role: str | None = Field(default=None, min_length=1, max_length=100)
    instructions: str | None = Field(default=None, min_length=1, max_length=5000)
    language: str | None = Field(default=None, min_length=2, max_length=35)
    code_mixing: StrictBool | None = None
    voice: str | None = Field(default=None, min_length=1, max_length=80)
    tts_model: str | None = Field(default=None, pattern=r"^timbre-v(?:2\.5|3\.0)$")
    stt_model: str | None = Field(default=None, pattern=r"^prisma-v(?:2\.5|3\.0)$")


class EmployeeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    role: str
    instructions: str
    language: str
    code_mixing: bool
    voice: str
    tts_model: str = "timbre-v2.5"
    stt_model: str = "prisma-v3.0"
    is_active: bool = True
    created_at: datetime
    updated_at: datetime


class EmployeeListResponse(BaseModel):
    employees: list[EmployeeRead]

