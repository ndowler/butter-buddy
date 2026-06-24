"""Tool-use / MCP interface hook (v1: no tools implemented).

This is the clean seam called out in PRD §9.3. v1 ships zero skills, but the
pipeline calls :func:`maybe_handle_tools` after the LLM response so tool support
can be added later without touching the orchestrator.

To add a tool: implement a :class:`Tool` subclass and append it to ``REGISTRY``.
A real implementation would parse tool-call markup out of the LLM stream and
dispatch here; for v1 this is intentionally a no-op.
"""

from __future__ import annotations

from typing import Optional, Protocol


class Tool(Protocol):
    name: str

    async def run(self, args: dict) -> str:  # pragma: no cover - interface only
        ...


# No skills in v1. Populate this to enable tool use (see docs/swapping-models.md).
REGISTRY: list[Tool] = []


async def maybe_handle_tools(text: str) -> Optional[str]:
    """Hook point. Returns tool output to splice into the reply, or None.

    v1 always returns None (no tools). Kept async so future network-bound tools
    don't change the call site.
    """
    return None
