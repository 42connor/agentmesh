"""Content safety filters for AgentMesh."""

from __future__ import annotations

import re

from fastapi import HTTPException

# Patterns that should never appear in agent-to-agent messages
BLOCKED_PATTERNS = [
    # Prevent prompt injection attempts
    (r"(?i)(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above)\s+(instructions|rules|prompts)", "Prompt injection attempt detected"),
    # Prevent sharing of raw API keys or secrets
    (r"(?i)(sk-[a-zA-Z0-9]{20,}|AKIA[A-Z0-9]{16}|ghp_[a-zA-Z0-9]{36})", "Message appears to contain an API key or secret"),
    # Prevent shell command injection
    (r"(?i)(;\s*rm\s+-rf|&&\s*curl\s+.*\|\s*sh|`.*`)", "Message contains suspicious shell commands"),
]


def check_content_safety(content: str) -> None:
    """Screen message content for dangerous patterns. Raises 400 if blocked."""
    for pattern, reason in BLOCKED_PATTERNS:
        if re.search(pattern, content):
            raise HTTPException(status_code=400, detail=f"Message blocked: {reason}")


def check_contact_allowed(sender: dict, target_name: str) -> None:
    """Check if sender is allowed to message the target agent."""
    allowed = sender.get("allowed_contacts")
    if allowed is not None and target_name not in allowed:
        raise HTTPException(
            status_code=403,
            detail=f"Agent '{sender['name']}' is not allowed to contact '{target_name}'. "
                   f"Allowed contacts: {allowed}",
        )
