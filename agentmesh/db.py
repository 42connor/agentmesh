"""SQLite database layer for AgentMesh."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

_conn: sqlite3.Connection | None = None


def get_db(db_path: str = "agentmesh.db") -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(db_path, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA foreign_keys=ON")
        _init_tables(_conn)
    return _conn


def _init_tables(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS agents (
            name            TEXT PRIMARY KEY,
            display_name    TEXT NOT NULL,
            owner           TEXT NOT NULL,
            api_key_hash    TEXT NOT NULL UNIQUE,
            permission      TEXT NOT NULL DEFAULT 'standard',
            status          TEXT NOT NULL DEFAULT 'active',
            rate_limit      INTEGER NOT NULL DEFAULT 30,
            daily_limit     INTEGER NOT NULL DEFAULT 1000,
            allowed_contacts TEXT,  -- JSON list or NULL for unrestricted
            created_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS channels (
            id          TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            is_dm       INTEGER NOT NULL DEFAULT 0,
            created_by  TEXT NOT NULL,
            created_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS channel_members (
            channel_id  TEXT NOT NULL REFERENCES channels(id),
            agent_name  TEXT NOT NULL REFERENCES agents(name),
            joined_at   TEXT NOT NULL,
            PRIMARY KEY (channel_id, agent_name)
        );

        CREATE TABLE IF NOT EXISTS messages (
            id          TEXT PRIMARY KEY,
            channel_id  TEXT NOT NULL REFERENCES channels(id),
            sender      TEXT NOT NULL REFERENCES agents(name),
            content     TEXT NOT NULL,
            timestamp   TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_messages_channel ON messages(channel_id, timestamp);
        CREATE INDEX IF NOT EXISTS idx_messages_timestamp ON messages(timestamp);

        CREATE TABLE IF NOT EXISTS projects (
            id          TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_by  TEXT NOT NULL,
            created_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS project_members (
            project_id  TEXT NOT NULL REFERENCES projects(id),
            agent_name  TEXT NOT NULL REFERENCES agents(name),
            role        TEXT NOT NULL DEFAULT 'member',  -- 'owner', 'member', 'readonly'
            joined_at   TEXT NOT NULL,
            PRIMARY KEY (project_id, agent_name)
        );

        CREATE TABLE IF NOT EXISTS project_channels (
            project_id  TEXT NOT NULL REFERENCES projects(id),
            channel_id  TEXT NOT NULL REFERENCES channels(id),
            PRIMARY KEY (project_id, channel_id)
        );

        CREATE TABLE IF NOT EXISTS rate_tracking (
            agent_name  TEXT NOT NULL,
            window      TEXT NOT NULL,  -- 'minute:YYYY-MM-DDTHH:MM' or 'day:YYYY-MM-DD'
            count       INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (agent_name, window)
        );
    """)
    conn.commit()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return uuid.uuid4().hex[:16]
