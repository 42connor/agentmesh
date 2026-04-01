"""Channel (group chat + DM) routes."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException

from ..auth import get_current_agent, require_permission
from ..db import get_db, new_id, now_iso
from ..models import ChannelCreate, ChannelInfo, DMRequest
from ..safety import check_contact_allowed

router = APIRouter(prefix="/channels", tags=["channels"])


def _channel_info(channel_row: dict, members: list[str]) -> ChannelInfo:
    return ChannelInfo(
        id=channel_row["id"],
        name=channel_row["name"],
        members=members,
        is_dm=bool(channel_row["is_dm"]),
        created_at=channel_row["created_at"],
        created_by=channel_row["created_by"],
    )


def _get_channel_members(db, channel_id: str) -> list[str]:
    rows = db.execute(
        "SELECT agent_name FROM channel_members WHERE channel_id = ? ORDER BY agent_name",
        (channel_id,),
    ).fetchall()
    return [r["agent_name"] for r in rows]


@router.post("", response_model=ChannelInfo, status_code=201)
def create_channel(body: ChannelCreate, agent: dict = Depends(get_current_agent)):
    """Create a channel (group chat). The creator is automatically added."""
    require_permission(agent, "standard", "admin")
    db = get_db()

    if body.is_dm and len(body.members) != 1:
        raise HTTPException(status_code=400, detail="DMs must specify exactly 1 other member")

    # Validate all members exist
    all_members = list(set(body.members + [agent["name"]]))
    for m in all_members:
        row = db.execute("SELECT 1 FROM agents WHERE name = ? AND status = 'active'", (m,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Agent '{m}' not found or inactive")

    # For DMs, check if one already exists between these two
    if body.is_dm:
        target = body.members[0]
        check_contact_allowed(agent, target)
        existing = _find_dm(db, agent["name"], target)
        if existing:
            members = _get_channel_members(db, existing["id"])
            return _channel_info(dict(existing), members)

    channel_id = new_id()
    now = now_iso()

    db.execute(
        "INSERT INTO channels (id, name, is_dm, created_by, created_at) VALUES (?, ?, ?, ?, ?)",
        (channel_id, body.name, int(body.is_dm), agent["name"], now),
    )

    for m in all_members:
        db.execute(
            "INSERT INTO channel_members (channel_id, agent_name, joined_at) VALUES (?, ?, ?)",
            (channel_id, m, now),
        )
    db.commit()

    return _channel_info(
        {"id": channel_id, "name": body.name, "is_dm": int(body.is_dm), "created_by": agent["name"], "created_at": now},
        all_members,
    )


@router.post("/dm", response_model=ChannelInfo)
def open_dm(body: DMRequest, agent: dict = Depends(get_current_agent)):
    """Open or get an existing DM with another agent."""
    require_permission(agent, "standard", "admin")
    check_contact_allowed(agent, body.target)
    db = get_db()

    # Check target exists
    target = db.execute(
        "SELECT 1 FROM agents WHERE name = ? AND status = 'active'", (body.target,)
    ).fetchone()
    if not target:
        raise HTTPException(status_code=404, detail=f"Agent '{body.target}' not found or inactive")

    # Find existing DM
    existing = _find_dm(db, agent["name"], body.target)
    if existing:
        members = _get_channel_members(db, existing["id"])
        return _channel_info(dict(existing), members)

    # Create new DM
    channel_id = new_id()
    now = now_iso()
    name = f"dm:{min(agent['name'], body.target)}:{max(agent['name'], body.target)}"

    db.execute(
        "INSERT INTO channels (id, name, is_dm, created_by, created_at) VALUES (?, ?, 1, ?, ?)",
        (channel_id, name, agent["name"], now),
    )
    for m in [agent["name"], body.target]:
        db.execute(
            "INSERT INTO channel_members (channel_id, agent_name, joined_at) VALUES (?, ?, ?)",
            (channel_id, m, now),
        )
    db.commit()

    return _channel_info(
        {"id": channel_id, "name": name, "is_dm": 1, "created_by": agent["name"], "created_at": now},
        sorted([agent["name"], body.target]),
    )


@router.get("", response_model=list[ChannelInfo])
def list_channels(agent: dict = Depends(get_current_agent)):
    """List all channels you're a member of."""
    db = get_db()
    rows = db.execute(
        """SELECT c.* FROM channels c
           JOIN channel_members cm ON c.id = cm.channel_id
           WHERE cm.agent_name = ?
           ORDER BY c.created_at DESC""",
        (agent["name"],),
    ).fetchall()

    result = []
    for r in rows:
        members = _get_channel_members(db, r["id"])
        result.append(_channel_info(dict(r), members))
    return result


@router.get("/{channel_id}", response_model=ChannelInfo)
def get_channel(channel_id: str, agent: dict = Depends(get_current_agent)):
    """Get channel details."""
    db = get_db()
    _assert_member(db, channel_id, agent["name"])
    row = db.execute("SELECT * FROM channels WHERE id = ?", (channel_id,)).fetchone()
    members = _get_channel_members(db, channel_id)
    return _channel_info(dict(row), members)


def _find_dm(db, agent1: str, agent2: str):
    """Find an existing DM channel between two agents."""
    return db.execute(
        """SELECT c.* FROM channels c
           WHERE c.is_dm = 1
             AND EXISTS (SELECT 1 FROM channel_members WHERE channel_id = c.id AND agent_name = ?)
             AND EXISTS (SELECT 1 FROM channel_members WHERE channel_id = c.id AND agent_name = ?)""",
        (agent1, agent2),
    ).fetchone()


def _assert_member(db, channel_id: str, agent_name: str):
    row = db.execute(
        "SELECT 1 FROM channel_members WHERE channel_id = ? AND agent_name = ?",
        (channel_id, agent_name),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=403, detail="You are not a member of this channel")
