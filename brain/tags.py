"""Brain-side emotion-tag handling.

Wraps the shared :class:`EmotionTagStripper` and turns the located tags into
``emotion`` wire messages. The server feeds the LLM token stream through
:class:`TagRouter`, then :class:`Phraser` groups the cleaned text into phrases
worth speaking, with each emotion placed in front of the words it applies to.
"""

from __future__ import annotations

import re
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


_SENTENCE_END = re.compile(r"""[.!?…]["')\]]*\s+|\n+""")
_FIRST_BREAK = re.compile(_SENTENCE_END.pattern + r"|(?<=.{12})[,;:—]\s+")


class Phraser:
    """Groups streamed text into phrases, in order with the emotions around them.

    TTS needs whole phrases for natural prosody, but waiting for the whole reply
    costs latency. So: speak per sentence, let the very first phrase go at a
    clause break, and always break where the emotion changes.

    shortcut: "Dr. Smith" splits after "Dr."; use a real sentence segmenter if
    the pause becomes noticeable.
    """

    def __init__(self) -> None:
        self._buf = ""
        self._seen = 0  # clean characters consumed so far
        self._started = False

    def feed(self, clean: str, emotions: list[dict[str, Any]]) -> list[str | dict[str, Any]]:
        out: list[str | dict[str, Any]] = []
        pos = 0
        for em in emotions:
            cut = em["at_text_offset"] - self._seen
            out += self._take(clean[pos:cut]) + self.flush() + [em]
            pos = cut
        out += self._take(clean[pos:])
        self._seen += len(clean)
        return out

    def flush(self) -> list[str]:
        phrase, self._buf = self._buf.strip(), ""
        if not re.search(r"\w", phrase):  # nothing pronounceable
            return []
        self._started = True
        return [phrase]

    def _take(self, text: str) -> list[str]:
        out: list[str] = []
        rest = self._buf + text
        while m := (_SENTENCE_END if self._started else _FIRST_BREAK).search(rest):
            self._buf, rest = rest[: m.end()], rest[m.end() :]
            out += self.flush()
        self._buf = rest
        return out


__all__ = ["TagRouter", "Phraser", "EmotionEvent", "EMOTION_TAGS"]
