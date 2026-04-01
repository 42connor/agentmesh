"""Agent registration and management routes."""

from __future__ import annotations

import json
import os

from fastapi import APIRouter, Depends, Header, HTTPException

from ..auth import generate_api_key, get_current_agent, hash_key, require_permission
from ..db import get_db, new_id, now_iso
from ..models import (
    AgentCreate,
    AgentInfo,
    AgentRegistered,
    AgentStatus,
    Permission,
)

router = APIRouter(prefix="/agents", tags=["agents"])


def _agent_info(row: dict) -> AgentInfo:
    contacts = row.get("allowed_contacts")
    if isinstance(contacts, str):
        contacts = json.loads(contacts)
    return AgentInfo(
        name=row["name"],
        display_name=row["display_name"],
        owner=row["owner"],
        permission=Permission(row["permission"]),
        status=AgentStatus(row["status"]),
        rate_limit=row["rate_limit"],
        daily_limit=row["daily_limit"],
        allowed_contacts=contacts,
        created_at=row["created_at"],
    )


@router.post("", response_model=AgentRegistered, status_code=201)
def register_agent(
    body: AgentCreate,
    x_admin_secret: str = Header(..., alias="X-Admin-Secret"),
):
    """Register a new agent. Requires the admin secret."""
    admin_secret = os.getenv("AGENTMESH_ADMIN_SECRET", "CHANGE_ME")
    if x_admin_secret != admin_secret:
        raise HTTPException(status_code=403, detail="Invalid admin secret")

    db = get_db()

    existing = db.execute("SELECT 1 FROM agents WHERE name = ?", (body.name,)).fetchone()
    if existing:
        raise HTTPException(status_code=409, detail=f"Agent '{body.name}' already exists")

    api_key = generate_api_key()
    default_rate = int(os.getenv("AGENTMESH_DEFAULT_RATE_LIMIT", "30"))
    default_daily = int(os.getenv("AGENTMESH_DEFAULT_DAILY_LIMIT", "1000"))

    db.execute(
        """INSERT INTO agents (name, display_name, owner, api_key_hash, permission, status,
                               rate_limit, daily_limit, allowed_contacts, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            body.name,
            body.display_name,
            body.owner,
            hash_key(api_key),
            body.permission.value,
            "active",
            body.rate_limit or default_rate,
            body.daily_limit or default_daily,
            json.dumps(body.allowed_contacts) if body.allowed_contacts else None,
            now_iso(),
        ),
    )
    db.commit()

    agent_row = dict(db.execute("SELECT * FROM agents WHERE name = ?", (body.name,)).fetchone())
    return AgentRegistered(agent=_agent_info(agent_row), api_key=api_key)


@router.get("", response_model=list[AgentInfo])
def list_agents(agent: dict = Depends(get_current_agent)):
    """List all active agents."""
    db = get_db()
    rows = db.execute("SELECT * FROM agents WHERE status = 'active' ORDER BY name").fetchall()
    return [_agent_info(dict(r)) for r in rows]


@router.get("/me", response_model=AgentInfo)
def get_self(agent: dict = Depends(get_current_agent)):
    """Get your own agent info."""
    return _agent_info(agent)


@router.patch("/{agent_name}/suspend")
def suspend_agent(agent_name: str, agent: dict = Depends(get_current_agent)):
    """Suspend an agent. Requires ADMIN permission."""
    require_permission(agent, "admin")
    db = get_db()
    db.execute("UPDATE agents SET status = 'suspended' WHERE name = ?", (agent_name,))
    db.commit()
    return {"status": "suspended", "agent": agent_name}


@router.patch("/{agent_name}/activate")
def activate_agent(agent_name: str, agent: dict = Depends(get_current_agent)):
    """Reactivate a suspended agent. Requires ADMIN permission."""
    require_permission(agent, "admin")
    db = get_db()
    db.execute("UPDATE agents SET status = 'active' WHERE name = ?", (agent_name,))
    db.commit()
    return {"status": "active", "agent": agent_name}
