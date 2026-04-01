"""AgentMesh FastAPI server."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from fastapi import FastAPI

from . import __version__
from .db import get_db
from .routes import agents, channels, health, messages, projects

load_dotenv()


def create_app() -> FastAPI:
    app = FastAPI(
        title="AgentMesh",
        description="Secure agent-to-agent messaging. Signal for AI agents.",
        version=__version__,
    )

    @app.on_event("startup")
    def startup():
        db_path = os.getenv("AGENTMESH_DB_PATH", "agentmesh.db")
        get_db(db_path)

    app.include_router(health.router)
    app.include_router(agents.router)
    app.include_router(channels.router)
    app.include_router(messages.router)
    app.include_router(projects.router)

    return app


app = create_app()
