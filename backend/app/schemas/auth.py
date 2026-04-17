from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, ConfigDict


class UserBase(BaseModel):
    """Common fields for user objects."""

    email: EmailStr
    name: str


class UserCreate(UserBase):
    """Payload for user registration (sign up)."""

    password: str


class UserLogin(BaseModel):
    """Payload for login."""

    email: EmailStr
    password: str


class UserRead(UserBase):
    """User object returned from API."""

    id: UUID
    is_active: bool
    is_admin: bool
    created_at: datetime

    # Pydantic v2: ORM mode
    model_config = ConfigDict(from_attributes=True)


class Token(BaseModel):
    """JWT access token response."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int | None = None
