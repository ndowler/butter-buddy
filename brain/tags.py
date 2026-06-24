"""Brain-side emotion-tag handling.

Wraps the shared :class:`EmotionTagStripper` and turns the located tags into
``emotion`` wire messages, time-aligned to the spoken text. The server feeds the
LLM token stream through :class:`TagRouter`, sends the cleaned text to TTS, and
ships the emotion messages straight to the body.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# Allow `python brain/server.py` style runs to find the sibling shared/ package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.protocol import (  # noqa: E402
    EMOTION_TAGS,
    EmotionEvent,
    EmotionTagStripper,
    emotion as emotion_msg,
)


class TagRouter:
    """Splits an LLM stream into (clean spoken text, emotion wire messages)."""

    def __init__(self) -> None:
        self._stripper = EmotionTagStripper(EMOTION_TAGS)

    def feed(self, token: str) -> tuple[str, list[dict[str, Any]]]:
        clean, events = self._stripper.feed(token)
        return clean, [emotion_msg(e.tag, e.at_text_offset) for e in events]

    def flush(self) -> str:
        return self._stripper.flush()

    @property
    def events_offset(self) -> int:
        return self._stripper.offset


__all__ = ["TagRouter", "EmotionEvent", "EMOTION_TAGS"]
