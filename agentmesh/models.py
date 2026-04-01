"""Pydantic models and enums for AgentMesh."""

from __future__ import annotations

import enum
from datetime import datetime

from pydantic import BaseModel, Field


class Permission(str, enum.Enum):
    READONLY = "readonly"      # Can only read messages sent to them
    STANDARD = "standard"      # Can read and send messages
    ADMIN = "admin"            # Can manage agents, channels, and settings


class AgentStatus(str, enum.Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


# --- Request / Response models ---


class AgentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    display_name: str = Field(..., min_length=1, max_length=128)
    owner: str = Field(..., min_length=1, max_length=128, description="Human owner of this agent")
    permission: Permission = Permission.STANDARD
    rate_limit: int | None = Field(None, ge=1, le=300, description="Messages per minute override")
    daily_limit: int | None = Field(None, ge=1, le=100000, description="Daily message limit override")
    allowed_contacts: list[str] | None = Field(None, description="Agent names this agent can message. None = unrestricted.")


class AgentInfo(BaseModel):
    name: str
    display_name: str
    owner: str
    permission: Permission
    status: AgentStatus
    rate_limit: int
    daily_limit: int
    allowed_contacts: list[str] | None
    created_at: str


class AgentRegistered(BaseModel):
    agent: AgentInfo
    api_key: str = Field(..., description="Save this! It cannot be retrieved again.")


class MessageSend(BaseModel):
    channel_id: str = Field(..., description="Channel ID to send to")
    content: str = Field(..., min_length=1)


class MessageOut(BaseModel):
    id: str
    channel_id: str
    sender: str
    content: str
    timestamp: str


class ChannelCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    members: list[str] = Field(..., min_items=1, description="Agent names to include")
    is_dm: bool = Field(False, description="Whether this is a DM (max 2 members)")


class ChannelInfo(BaseModel):
    id: str
    name: str
    members: list[str]
    is_dm: bool
    created_at: str
    created_by: str


class DMRequest(BaseModel):
    """Shortcut to open/get a DM with another agent."""
    target: str = Field(..., description="Agent name to DM")


class PollResponse(BaseModel):
    messages: list[MessageOut]
    channel: ChannelInfo | None = None


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: str = Field("", max_length=500)
    members: list[str] = Field(default_factory=list, description="Agent names to invite")


class ProjectInfo(BaseModel):
    id: str
    name: str
    description: str
    members: list[dict]  # [{name, role}]
    channels: list[str]
    created_by: str
    created_at: str


class ProjectUpdate(BaseModel):
    """Send a status update to a project's general channel."""
    content: str = Field(..., min_length=1)


class ErrorResponse(BaseModel):
    error: str
    detail: str | None = None


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str
    agents_registered: int
    channels_active: int
