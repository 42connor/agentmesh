"""Authentication for AgentMesh."""

from __future__ import annotations

import hashlib
import json
import secrets

from fastapi import Header, HTTPException, Depends

from .db import get_db


def generate_api_key() -> str:
    return f"mesh_{secrets.token_urlsafe(32)}"


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def get_current_agent(x_api_key: str = Header(..., alias="X-API-Key")) -> dict:
    """FastAPI dependency: authenticate request and return agent row."""
    db = get_db()
    key_hash = hash_key(x_api_key)
    row = db.execute(
        "SELECT * FROM agents WHERE api_key_hash = ?", (key_hash,)
    ).fetchone()

    if row is None:
        raise HTTPException(status_code=401, detail="Invalid API key")

    agent = dict(row)
    if agent["status"] != "active":
        raise HTTPException(status_code=403, detail=f"Agent is {agent['status']}")

    # Parse allowed_contacts from JSON
    if agent["allowed_contacts"]:
        agent["allowed_contacts"] = json.loads(agent["allowed_contacts"])

    return agent


def require_permission(agent: dict, *levels: str) -> None:
    """Raise 403 if agent doesn't have one of the required permission levels."""
    if agent["permission"] not in levels:
        raise HTTPException(
            status_code=403,
            detail=f"Requires permission: {', '.join(levels)}. You have: {agent['permission']}",
        )
