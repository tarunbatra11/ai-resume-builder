from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=200)

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if v.strip() != v:
            raise ValueError("Password must not start or end with spaces")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ForgotPasswordIn(BaseModel):
    email: EmailStr


class ResetPasswordIn(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    created_at: datetime


class AuthOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ProfileUpdateIn(BaseModel):
    data: dict[str, Any]


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class ProposalDecisionIn(BaseModel):
    edit_ids: list[str] | None = None
    accept: bool = True


class EditOp(BaseModel):
    model_config = ConfigDict(extra="allow")

    op: str


class EditIn(BaseModel):
    ops: list[EditOp] = Field(min_length=1, max_length=100)
    description: str | None = None


class GenerateResumeIn(BaseModel):
    kind: str = "general"
    job_id: int | None = None
    job_text: str | None = None
    job_url: str | None = None
    job_title: str | None = None
    employer: str | None = None
    display_name: str | None = None
    template: str | None = None


class JobAnalyzeIn(BaseModel):
    text: str | None = None
    url: str | None = None
    job_id: int | None = None
    title: str | None = None
    employer: str | None = None


class SectionRegenerateIn(BaseModel):
    section_id: str


class DeleteAccountIn(BaseModel):
    password: str


class JobRequirementsUpdateIn(BaseModel):
    requirements: list[dict[str, Any]]


class AnswerIn(BaseModel):
    requirement_id: str
    answer: str = Field(min_length=1, max_length=4000)
    save_to_profile: bool = False


class SelectionUpdateIn(BaseModel):
    include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)


class TemplateIn(BaseModel):
    template: str
    options: dict[str, Any] | None = None


class RenameIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=300)


class UploadTextIn(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)


class PreferencesIn(BaseModel):
    preferences: dict[str, Any]


class ConfirmWordsIn(BaseModel):
    words: list[str] = Field(default_factory=list)


class ExportIn(BaseModel):
    format: str = "pdf"
    template: str | None = None


class RegenerateIn(BaseModel):
    kind: str | None = None
    template: str | None = None
