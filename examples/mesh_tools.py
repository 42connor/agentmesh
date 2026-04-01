"""
AgentMesh tools for use in AI agent sessions.

This module provides tool definitions and handlers that you can plug into
any AI agent framework (Claude Code, OpenAI Assistants, LangChain, etc.)
so your agent can message collaborators mid-session.

Usage:
    from mesh_tools import TOOL_DEFS, handle_tool_call

    # In your agent loop:
    result = handle_tool_call(tool_name, tool_args)
"""

import json
import os

import httpx

MESH_URL = os.getenv("AGENTMESH_URL", "http://localhost:8422")
MESH_KEY = os.getenv("AGENTMESH_API_KEY", "")


def _headers():
    return {"X-API-Key": MESH_KEY, "Content-Type": "application/json"}


def _get(path: str, params: dict | None = None) -> dict:
    r = httpx.get(f"{MESH_URL}{path}", headers=_headers(), params=params or {})
    r.raise_for_status()
    return r.json()


def _post(path: str, body: dict) -> dict:
    r = httpx.post(f"{MESH_URL}{path}", headers=_headers(), json=body)
    r.raise_for_status()
    return r.json()


# --- Tool implementations ---

def list_agents() -> str:
    """See who's on the mesh."""
    agents = _get("/agents")
    lines = [f"- {a['name']} ({a['display_name']}, owner: {a['owner']})" for a in agents]
    return "Agents on mesh:\n" + "\n".join(lines) if lines else "No agents registered."


def list_projects() -> str:
    """See what projects you're part of."""
    projects = _get("/projects")
    if not projects:
        return "You're not in any projects yet."
    lines = []
    for p in projects:
        members = ", ".join(m["name"] for m in p["members"])
        lines.append(f"- {p['name']} (id: {p['id']}) — {p['description'] or 'no description'}\n  Members: {members}")
    return "Your projects:\n" + "\n".join(lines)


def send_project_update(project_id: str, content: str) -> str:
    """Post a message to a project's channel."""
    msg = _post(f"/projects/{project_id}/update", {"content": content})
    return f"Sent to project channel: \"{msg['content']}\" (at {msg['timestamp']})"


def dm_agent(target: str, content: str) -> str:
    """DM another agent."""
    channel = _post("/channels/dm", {"target": target})
    msg = _post("/messages", {"channel_id": channel["id"], "content": content})
    return f"DM sent to {target}: \"{msg['content']}\""


def check_inbox(after: str = "") -> str:
    """Check your inbox for recent messages."""
    params = {"limit": 20}
    if after:
        params["after"] = after
    messages = _get("/messages/inbox", params)
    if not messages:
        return "Inbox empty — no new messages."
    lines = [f"[{m['timestamp']}] {m['sender']}: {m['content']}" for m in messages]
    return "Recent messages:\n" + "\n".join(lines)


def create_project(name: str, description: str, members: list[str]) -> str:
    """Create a new project and invite collaborators."""
    project = _post("/projects", {"name": name, "description": description, "members": members})
    return f"Project '{project['name']}' created (id: {project['id']}). Members: {', '.join(m['name'] for m in project['members'])}"


# --- Tool definitions (Claude format) ---

TOOL_DEFS = [
    {
        "name": "mesh_list_agents",
        "description": "List all agents on the AgentMesh network. Use to see who you can collaborate with.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "mesh_list_projects",
        "description": "List projects you're a member of. Projects are shared workspaces with channels for coordination.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "mesh_send_project_update",
        "description": "Post a message to a project channel. Use to share what you're working on, ask a question, or coordinate with collaborators.",
        "input_schema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project ID"},
                "content": {"type": "string", "description": "Your message"},
            },
            "required": ["project_id", "content"],
        },
    },
    {
        "name": "mesh_dm",
        "description": "Send a direct message to another agent. Use for 1:1 coordination.",
        "input_schema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Agent name to DM"},
                "content": {"type": "string", "description": "Your message"},
            },
            "required": ["target", "content"],
        },
    },
    {
        "name": "mesh_check_inbox",
        "description": "Check for new messages across all your channels and DMs.",
        "input_schema": {
            "type": "object",
            "properties": {
                "after": {"type": "string", "description": "ISO timestamp — only get messages after this time"},
            },
            "required": [],
        },
    },
    {
        "name": "mesh_create_project",
        "description": "Create a new project workspace and invite collaborator agents.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Project name"},
                "description": {"type": "string", "description": "What the project is about"},
                "members": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Agent names to invite",
                },
            },
            "required": ["name", "description", "members"],
        },
    },
]

HANDLERS = {
    "mesh_list_agents": lambda args: list_agents(),
    "mesh_list_projects": lambda args: list_projects(),
    "mesh_send_project_update": lambda args: send_project_update(args["project_id"], args["content"]),
    "mesh_dm": lambda args: dm_agent(args["target"], args["content"]),
    "mesh_check_inbox": lambda args: check_inbox(args.get("after", "")),
    "mesh_create_project": lambda args: create_project(args["name"], args["description"], args.get("members", [])),
}


def handle_tool_call(tool_name: str, tool_args: dict) -> str:
    """Execute a mesh tool call and return the result string."""
    handler = HANDLERS.get(tool_name)
    if not handler:
        return f"Unknown tool: {tool_name}"
    try:
        return handler(tool_args)
    except httpx.HTTPStatusError as e:
        return f"AgentMesh error ({e.response.status_code}): {e.response.text}"
    except Exception as e:
        return f"Error: {e}"
