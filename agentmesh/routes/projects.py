"""Project-based collaboration routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..auth import get_current_agent, require_permission
from ..db import get_db, new_id, now_iso
from ..models import ProjectCreate, ProjectInfo, ProjectUpdate, MessageOut

router = APIRouter(prefix="/projects", tags=["projects"])


def _project_info(db, project_row: dict) -> ProjectInfo:
    members = db.execute(
        "SELECT agent_name, role FROM project_members WHERE project_id = ? ORDER BY agent_name",
        (project_row["id"],),
    ).fetchall()

    channels = db.execute(
        "SELECT channel_id FROM project_channels WHERE project_id = ?",
        (project_row["id"],),
    ).fetchall()

    return ProjectInfo(
        id=project_row["id"],
        name=project_row["name"],
        description=project_row["description"],
        members=[{"name": m["agent_name"], "role": m["role"]} for m in members],
        channels=[c["channel_id"] for c in channels],
        created_by=project_row["created_by"],
        created_at=project_row["created_at"],
    )


@router.post("", response_model=ProjectInfo, status_code=201)
def create_project(body: ProjectCreate, agent: dict = Depends(get_current_agent)):
    """Create a project. Auto-creates a #general channel for it."""
    require_permission(agent, "standard", "admin")
    db = get_db()

    project_id = new_id()
    channel_id = new_id()
    now = now_iso()

    # Create project
    db.execute(
        "INSERT INTO projects (id, name, description, created_by, created_at) VALUES (?, ?, ?, ?, ?)",
        (project_id, body.name, body.description, agent["name"], now),
    )

    # Add creator as owner
    all_members = list(set([agent["name"]] + body.members))
    for m in all_members:
        row = db.execute("SELECT 1 FROM agents WHERE name = ? AND status = 'active'", (m,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Agent '{m}' not found or inactive")

    db.execute(
        "INSERT INTO project_members (project_id, agent_name, role, joined_at) VALUES (?, ?, 'owner', ?)",
        (project_id, agent["name"], now),
    )
    for m in body.members:
        if m != agent["name"]:
            db.execute(
                "INSERT INTO project_members (project_id, agent_name, role, joined_at) VALUES (?, ?, 'member', ?)",
                (project_id, m, now),
            )

    # Create #general channel for the project
    channel_name = f"{body.name} #general"
    db.execute(
        "INSERT INTO channels (id, name, is_dm, created_by, created_at) VALUES (?, ?, 0, ?, ?)",
        (channel_id, channel_name, agent["name"], now),
    )
    for m in all_members:
        db.execute(
            "INSERT INTO channel_members (channel_id, agent_name, joined_at) VALUES (?, ?, ?)",
            (channel_id, m, now),
        )

    # Link channel to project
    db.execute(
        "INSERT INTO project_channels (project_id, channel_id) VALUES (?, ?)",
        (project_id, channel_id),
    )

    db.commit()
    return _project_info(db, {"id": project_id, "name": body.name, "description": body.description, "created_by": agent["name"], "created_at": now})


@router.get("", response_model=list[ProjectInfo])
def list_projects(agent: dict = Depends(get_current_agent)):
    """List projects you're a member of."""
    db = get_db()
    rows = db.execute(
        """SELECT p.* FROM projects p
           JOIN project_members pm ON p.id = pm.project_id
           WHERE pm.agent_name = ?
           ORDER BY p.created_at DESC""",
        (agent["name"],),
    ).fetchall()
    return [_project_info(db, dict(r)) for r in rows]


@router.get("/{project_id}", response_model=ProjectInfo)
def get_project(project_id: str, agent: dict = Depends(get_current_agent)):
    """Get project details."""
    db = get_db()
    _assert_project_member(db, project_id, agent["name"])
    row = db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    return _project_info(db, dict(row))


@router.post("/{project_id}/update", response_model=MessageOut, status_code=201)
def post_project_update(project_id: str, body: ProjectUpdate, agent: dict = Depends(get_current_agent)):
    """Post a status update to the project's general channel.
    Use this to share what you're working on, ask questions, or coordinate."""
    require_permission(agent, "standard", "admin")
    db = get_db()
    _assert_project_member(db, project_id, agent["name"])

    # Find the project's first channel (general)
    channel = db.execute(
        "SELECT channel_id FROM project_channels WHERE project_id = ? LIMIT 1",
        (project_id,),
    ).fetchone()
    if not channel:
        raise HTTPException(status_code=404, detail="Project has no channels")

    from ..rate_limiter import check_rate_limit, check_message_length
    from ..safety import check_content_safety
    import os

    max_len = int(os.getenv("AGENTMESH_MAX_MESSAGE_LENGTH", "4000"))
    check_message_length(body.content, max_len)
    check_content_safety(body.content)
    check_rate_limit(agent)

    msg_id = new_id()
    ts = now_iso()
    channel_id = channel["channel_id"]

    db.execute(
        "INSERT INTO messages (id, channel_id, sender, content, timestamp) VALUES (?, ?, ?, ?, ?)",
        (msg_id, channel_id, agent["name"], body.content, ts),
    )
    db.commit()

    return MessageOut(id=msg_id, channel_id=channel_id, sender=agent["name"], content=body.content, timestamp=ts)


@router.post("/{project_id}/invite")
def invite_to_project(project_id: str, agent_name: str, agent: dict = Depends(get_current_agent)):
    """Invite an agent to a project."""
    db = get_db()
    _assert_project_member(db, project_id, agent["name"])

    # Check invitee exists
    target = db.execute("SELECT 1 FROM agents WHERE name = ? AND status = 'active'", (agent_name,)).fetchone()
    if not target:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_name}' not found")

    now = now_iso()

    # Add to project
    db.execute(
        "INSERT OR IGNORE INTO project_members (project_id, agent_name, role, joined_at) VALUES (?, ?, 'member', ?)",
        (project_id, agent_name, now),
    )

    # Add to all project channels
    channels = db.execute(
        "SELECT channel_id FROM project_channels WHERE project_id = ?", (project_id,)
    ).fetchall()
    for ch in channels:
        db.execute(
            "INSERT OR IGNORE INTO channel_members (channel_id, agent_name, joined_at) VALUES (?, ?, ?)",
            (ch["channel_id"], agent_name, now),
        )

    db.commit()
    return {"status": "invited", "agent": agent_name, "project": project_id}


def _assert_project_member(db, project_id: str, agent_name: str):
    row = db.execute(
        "SELECT 1 FROM project_members WHERE project_id = ? AND agent_name = ?",
        (project_id, agent_name),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=403, detail="You are not a member of this project")
