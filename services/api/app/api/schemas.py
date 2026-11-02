import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class LoginInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    client_name: str = Field(default='NexaHORECA', min_length=1, max_length=100)

    @field_validator('email')
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class RefreshInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    refresh_token: str = Field(min_length=40, max_length=200)


class UserInfo(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    company_id: uuid.UUID
    company_name: str
    roles: list[str]
    permissions: list[str]


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal['bearer'] = 'bearer'
    expires_in: int
    refresh_expires_in: int
    user: UserInfo


class NotePayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=2000)

    @field_validator('text')
    @classmethod
    def strip_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('Note cannot be blank')
        return value.strip()


class SyncInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    client_id: uuid.UUID
    user_id: uuid.UUID
    company_id: uuid.UUID
    operation_type: Literal['platform.note']
    client_created_at: datetime
    payload: NotePayload

    @field_validator('client_created_at')
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError('Timestamp must include a timezone')
        return value


class SyncResult(BaseModel):
    id: uuid.UUID
    client_id: uuid.UUID
    status: Literal['accepted', 'duplicate']
    created_at: datetime


class ModuleInfo(BaseModel):
    id: str
    name: str
    description: str
    permission: str


class PlatformOverview(BaseModel):
    company_name: str
    modules: list[ModuleInfo]
    sync_note_count: int
    foundation_status: str


class SyncedNote(BaseModel):
    id: uuid.UUID
    client_id: uuid.UUID
    text: str
    created_at: datetime
