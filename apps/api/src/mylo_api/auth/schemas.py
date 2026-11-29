from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

# Long passphrases welcome; the cap stops multi-megabyte bodies hitting Argon2.
Password = Field(min_length=12, max_length=256)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Password


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    locale: str
    style_preferences: dict[str, Any] | None
    sizing_preferences: dict[str, Any] | None
    settings: dict[str, Any]
    updated_at: datetime


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    status: str
    created_at: datetime


class MeOut(BaseModel):
    user: UserOut
    profile: ProfileOut | None


class LoginOut(BaseModel):
    user: UserOut
    # Also set as a readable cookie; returned here for non-browser clients.
    csrf_token: str
