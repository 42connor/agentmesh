"""Rate limiting for AgentMesh."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException

from .db import get_db


def check_rate_limit(agent: dict) -> None:
    """Check and increment rate counters. Raises 429 if over limit."""
    db = get_db()
    now = datetime.now(timezone.utc)

    minute_window = f"minute:{now.strftime('%Y-%m-%dT%H:%M')}"
    day_window = f"day:{now.strftime('%Y-%m-%d')}"
    name = agent["name"]

    # Check per-minute limit
    row = db.execute(
        "SELECT count FROM rate_tracking WHERE agent_name = ? AND window = ?",
        (name, minute_window),
    ).fetchone()

    minute_count = row["count"] if row else 0
    if minute_count >= agent["rate_limit"]:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded: {agent['rate_limit']} messages/minute. Try again next minute.",
        )

    # Check daily limit
    row = db.execute(
        "SELECT count FROM rate_tracking WHERE agent_name = ? AND window = ?",
        (name, day_window),
    ).fetchone()

    day_count = row["count"] if row else 0
    if day_count >= agent["daily_limit"]:
        raise HTTPException(
            status_code=429,
            detail=f"Daily limit exceeded: {agent['daily_limit']} messages/day. Resets at midnight UTC.",
        )

    # Increment both counters
    for window in (minute_window, day_window):
        db.execute(
            """INSERT INTO rate_tracking (agent_name, window, count)
               VALUES (?, ?, 1)
               ON CONFLICT(agent_name, window) DO UPDATE SET count = count + 1""",
            (name, window),
        )
    db.commit()

    # Cleanup old windows (keep last 2 days)
    cutoff = f"day:{(now.replace(hour=0, minute=0, second=0) ).strftime('%Y-%m-%d')}"
    db.execute(
        "DELETE FROM rate_tracking WHERE agent_name = ? AND window < ? AND window LIKE 'minute:%'",
        (name, f"minute:{now.strftime('%Y-%m-%dT%H')}"),
    )
    db.commit()


def check_message_length(content: str, max_length: int) -> None:
    """Enforce max message length."""
    if len(content) > max_length:
        raise HTTPException(
            status_code=400,
            detail=f"Message too long: {len(content)} chars (max {max_length})",
        )
