"""Body-side emotion-tag parser.

In the normal pipeline the brain strips tags and sends discrete ``emotion``
messages, so the body rarely has to parse text itself. This module is the
belt-and-suspenders path: if the body is ever fed raw tagged text (a local
demo, a different brain, or the test harness), it extracts ``[tag]`` markers and
fires a state-change callback for each one.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.protocol import EMOTION_TAGS, EmotionTagStripper  # noqa: E402


class TagParser:
    """Streaming parser that invokes ``on_emotion(tag)`` as tags arrive.

    ``on_emotion`` is called immediately for every recognised tag (the PRD
    requires emotion changes be applied without buffering). The cleaned,
    speakable text is returned from :meth:`feed` for optional captioning.
    """

    def __init__(self, on_emotion: Callable[[str], None]) -> None:
        self._stripper = EmotionTagStripper(EMOTION_TAGS)
        self._on_emotion = on_emotion

    def feed(self, text: str) -> str:
        clean, events = self._stripper.feed(text)
        for ev in events:
            self._on_emotion(ev.tag)
        return clean

    def flush(self) -> str:
        return self._stripper.flush()


__all__ = ["TagParser", "EMOTION_TAGS"]
