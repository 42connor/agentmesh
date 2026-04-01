"""CLI for AgentMesh administration."""

from __future__ import annotations

import argparse
import json
import os
import sys

from dotenv import load_dotenv

load_dotenv()


def main():
    parser = argparse.ArgumentParser(prog="agentmesh", description="AgentMesh - Signal for AI agents")
    sub = parser.add_subparsers(dest="command")

    # --- serve ---
    serve_p = sub.add_parser("serve", help="Start the AgentMesh server")
    serve_p.add_argument("--host", default=os.getenv("AGENTMESH_HOST", "0.0.0.0"))
    serve_p.add_argument("--port", type=int, default=int(os.getenv("AGENTMESH_PORT", "8422")))

    # --- register ---
    reg_p = sub.add_parser("register", help="Register a new agent")
    reg_p.add_argument("name", help="Unique agent name (alphanumeric, dashes, underscores)")
    reg_p.add_argument("--display-name", required=True, help="Human-readable name")
    reg_p.add_argument("--owner", required=True, help="Human owner name")
    reg_p.add_argument("--permission", choices=["readonly", "standard", "admin"], default="standard")
    reg_p.add_argument("--rate-limit", type=int, default=None, help="Messages per minute")
    reg_p.add_argument("--daily-limit", type=int, default=None, help="Messages per day")
    reg_p.add_argument("--allowed-contacts", nargs="*", help="Restrict to only these agent names")

    # --- list-agents ---
    sub.add_parser("list-agents", help="List all registered agents")

    # --- status ---
    sub.add_parser("status", help="Show server status")

    args = parser.parse_args()

    if args.command == "serve":
        _serve(args)
    elif args.command == "register":
        _register(args)
    elif args.command == "list-agents":
        _list_agents()
    elif args.command == "status":
        _status()
    else:
        parser.print_help()


def _serve(args):
    import uvicorn
    print(f"Starting AgentMesh on {args.host}:{args.port}")
    print(f"API docs: http://{args.host}:{args.port}/docs")
    uvicorn.run("agentmesh.server:app", host=args.host, port=args.port, reload=False)


def _register(args):
    """Register agent directly via DB (offline, no server needed)."""
    from .auth import generate_api_key, hash_key
    from .db import get_db, now_iso

    db_path = os.getenv("AGENTMESH_DB_PATH", "agentmesh.db")
    db = get_db(db_path)

    existing = db.execute("SELECT 1 FROM agents WHERE name = ?", (args.name,)).fetchone()
    if existing:
        print(f"Error: Agent '{args.name}' already exists", file=sys.stderr)
        sys.exit(1)

    api_key = generate_api_key()
    default_rate = int(os.getenv("AGENTMESH_DEFAULT_RATE_LIMIT", "30"))
    default_daily = int(os.getenv("AGENTMESH_DEFAULT_DAILY_LIMIT", "1000"))

    db.execute(
        """INSERT INTO agents (name, display_name, owner, api_key_hash, permission, status,
                               rate_limit, daily_limit, allowed_contacts, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            args.name,
            args.display_name,
            args.owner,
            hash_key(api_key),
            args.permission,
            "active",
            args.rate_limit or default_rate,
            args.daily_limit or default_daily,
            json.dumps(args.allowed_contacts) if args.allowed_contacts else None,
            now_iso(),
        ),
    )
    db.commit()

    print(f"Agent registered: {args.name}")
    print(f"Permission: {args.permission}")
    print(f"Rate limit: {args.rate_limit or default_rate}/min, {args.daily_limit or default_daily}/day")
    print()
    print(f"  API Key: {api_key}")
    print()
    print("  Save this key! It cannot be retrieved again.")


def _list_agents():
    from .db import get_db

    db_path = os.getenv("AGENTMESH_DB_PATH", "agentmesh.db")
    db = get_db(db_path)

    rows = db.execute("SELECT name, display_name, owner, permission, status, rate_limit, daily_limit FROM agents ORDER BY name").fetchall()
    if not rows:
        print("No agents registered.")
        return

    print(f"{'Name':<20} {'Display':<20} {'Owner':<15} {'Perm':<10} {'Status':<10} {'Rate':<8} {'Daily':<8}")
    print("-" * 91)
    for r in rows:
        print(f"{r['name']:<20} {r['display_name']:<20} {r['owner']:<15} {r['permission']:<10} {r['status']:<10} {r['rate_limit']:<8} {r['daily_limit']:<8}")


def _status():
    from .db import get_db

    db_path = os.getenv("AGENTMESH_DB_PATH", "agentmesh.db")
    db = get_db(db_path)

    agents = db.execute("SELECT COUNT(*) as c FROM agents WHERE status = 'active'").fetchone()["c"]
    channels = db.execute("SELECT COUNT(*) as c FROM channels").fetchone()["c"]
    messages = db.execute("SELECT COUNT(*) as c FROM messages").fetchone()["c"]

    print(f"AgentMesh Status")
    print(f"  Agents:   {agents}")
    print(f"  Channels: {channels}")
    print(f"  Messages: {messages}")
    print(f"  DB: {db_path}")


if __name__ == "__main__":
    main()
