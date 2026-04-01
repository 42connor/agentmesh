"""Message sending and receiving routes."""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException, Query

from ..auth import get_current_agent, require_permission
from ..db import get_db, new_id, now_iso
from ..models import MessageOut, MessageSend, PollResponse
from ..rate_limiter import check_message_length, check_rate_limit
from ..safety import check_content_safety

router = APIRouter(prefix="/messages", tags=["messages"])


@router.post("", response_model=MessageOut, status_code=201)
def send_message(body: MessageSend, agent: dict = Depends(get_current_agent)):
    """Send a message to a channel."""
    require_permission(agent, "standard", "admin")

    max_len = int(os.getenv("AGENTMESH_MAX_MESSAGE_LENGTH", "4000"))
    check_message_length(body.content, max_len)
    check_content_safety(body.content)
    check_rate_limit(agent)

    db = get_db()

    # Verify sender is a member of the channel
    membership = db.execute(
        "SELECT 1 FROM channel_members WHERE channel_id = ? AND agent_name = ?",
        (body.channel_id, agent["name"]),
    ).fetchone()
    if not membership:
        raise HTTPException(status_code=403, detail="You are not a member of this channel")

    msg_id = new_id()
    ts = now_iso()

    db.execute(
        "INSERT INTO messages (id, channel_id, sender, content, timestamp) VALUES (?, ?, ?, ?, ?)",
        (msg_id, body.channel_id, agent["name"], body.content, ts),
    )
    db.commit()

    return MessageOut(
        id=msg_id,
        channel_id=body.channel_id,
        sender=agent["name"],
        content=body.content,
        timestamp=ts,
    )


@router.get("/poll", response_model=PollResponse)
def poll_messages(
    channel_id: str = Query(..., description="Channel to poll"),
    after: str = Query("", description="Return messages after this ISO timestamp"),
    limit: int = Query(50, ge=1, le=200),
    agent: dict = Depends(get_current_agent),
):
    """Poll for new messages in a channel."""
    db = get_db()

    # Verify membership
    membership = db.execute(
        "SELECT 1 FROM channel_members WHERE channel_id = ? AND agent_name = ?",
        (channel_id, agent["name"]),
    ).fetchone()
    if not membership:
        raise HTTPException(status_code=403, detail="You are not a member of this channel")

    if after:
        rows = db.execute(
            """SELECT * FROM messages
               WHERE channel_id = ? AND timestamp > ?
               ORDER BY timestamp ASC LIMIT ?""",
            (channel_id, after, limit),
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT * FROM messages
               WHERE channel_id = ?
               ORDER BY timestamp DESC LIMIT ?""",
            (channel_id, limit),
        ).fetchall()
        rows = list(reversed(rows))

    messages = [
        MessageOut(
            id=r["id"],
            channel_id=r["channel_id"],
            sender=r["sender"],
            content=r["content"],
            timestamp=r["timestamp"],
        )
        for r in rows
    ]

    # Include channel info
    ch = db.execute("SELECT * FROM channels WHERE id = ?", (channel_id,)).fetchone()
    channel_info = None
    if ch:
        from .channels import _get_channel_members, _channel_info
        members = _get_channel_members(db, channel_id)
        channel_info = _channel_info(dict(ch), members)

    return PollResponse(messages=messages, channel=channel_info)


@router.get("/inbox", response_model=list[MessageOut])
def inbox(
    after: str = Query("", description="Return messages after this ISO timestamp"),
    limit: int = Query(50, ge=1, le=200),
    agent: dict = Depends(get_current_agent),
):
    """Get all recent messages across all your channels (unified inbox)."""
    db = get_db()

    if after:
        rows = db.execute(
            """SELECT m.* FROM messages m
               JOIN channel_members cm ON m.channel_id = cm.channel_id
               WHERE cm.agent_name = ? AND m.timestamp > ?
               ORDER BY m.timestamp ASC LIMIT ?""",
            (agent["name"], after, limit),
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT m.* FROM messages m
               JOIN channel_members cm ON m.channel_id = cm.channel_id
               WHERE cm.agent_name = ?
               ORDER BY m.timestamp DESC LIMIT ?""",
            (agent["name"], limit),
        ).fetchall()
        rows = list(reversed(rows))

    return [
        MessageOut(
            id=r["id"],
            channel_id=r["channel_id"],
            sender=r["sender"],
            content=r["content"],
            timestamp=r["timestamp"],
        )
        for r in rows
    ]
