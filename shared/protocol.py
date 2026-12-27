"""Wire protocol shared between buddy-brain (PC) and buddy-body (Jetson).

Both sides import this module so the message contract stays in lockstep. It has
zero third-party dependencies on purpose: copy ``shared/`` alongside either
deployment and it just works.

The transport is a JSON WebSocket (``ws://192.168.55.1:8000/ws``). Audio rides
inside ``audio_chunk`` messages as base64 PCM (16 kHz mono int16). See
``docs/architecture.md`` for the full sequence diagrams.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any, Callable, Iterable

PROTOCOL_VERSION = 1

# Canonical emotion tag set. The LLM persona is instructed to emit ONLY these
# (see brain/persona.md). The body maps each tag to an eye configuration.
EMOTION_TAGS: tuple[str, ...] = (
    "neutral",
    "happy",
    "sad",
    "angry",
    "thinking",
    "curious",
    "confused",
    "sleepy",
    "surprised",
    "listening",
)

# High-level runtime states (distinct from per-utterance emotion tags). These
# drive idle behaviour and the speaking pulse, not the expression itself.
RUNTIME_STATES: tuple[str, ...] = ("idle", "listening", "thinking", "speaking")

# --- message type names -----------------------------------------------------
# brain -> body
MSG_AUDIO_CHUNK = "audio_chunk"
MSG_EMOTION = "emotion"
MSG_TEXT_PARTIAL = "text_partial"
MSG_TEXT_FINAL = "text_final"
MSG_STATE = "state"
MSG_AUDIO_DONE = "audio_done"
# body -> brain
MSG_PTT = "ptt"
MSG_INTERRUPT = "interrupt"
MSG_READY = "ready"

PTT_DOWN = "down"
PTT_UP = "up"


# --- PCM helpers ------------------------------------------------------------
def encode_pcm(pcm_bytes: bytes) -> str:
    """Base64-encode raw little-endian int16 PCM for JSON transport."""
    return base64.b64encode(pcm_bytes).decode("ascii")


def decode_pcm(data: str) -> bytes:
    """Inverse of :func:`encode_pcm`."""
    return base64.b64decode(data)


# --- message builders -------------------------------------------------------
def audio_chunk(seq: int, pcm_bytes: bytes) -> dict[str, Any]:
    return {"type": MSG_AUDIO_CHUNK, "seq": seq, "data": encode_pcm(pcm_bytes)}


def emotion(tag: str, at_text_offset: int = 0) -> dict[str, Any]:
    if tag not in EMOTION_TAGS:
        raise ValueError(f"unknown emotion tag: {tag!r}")
    return {"type": MSG_EMOTION, "tag": tag, "at_text_offset": at_text_offset}


def text_partial(text: str) -> dict[str, Any]:
    return {"type": MSG_TEXT_PARTIAL, "text": text}


def text_final(text: str) -> dict[str, Any]:
    return {"type": MSG_TEXT_FINAL, "text": text}


def state(value: str) -> dict[str, Any]:
    if value not in RUNTIME_STATES:
        raise ValueError(f"unknown state: {value!r}")
    return {"type": MSG_STATE, "state": value}


def audio_done() -> dict[str, Any]:
    return {"type": MSG_AUDIO_DONE}


def ptt(value: str) -> dict[str, Any]:
    if value not in (PTT_DOWN, PTT_UP):
        raise ValueError(f"ptt state must be 'down' or 'up', got {value!r}")
    return {"type": MSG_PTT, "state": value}


def interrupt() -> dict[str, Any]:
    return {"type": MSG_INTERRUPT}


def ready() -> dict[str, Any]:
    return {"type": MSG_READY, "protocol": PROTOCOL_VERSION}


# --- (de)serialisation ------------------------------------------------------
def dumps(msg: dict[str, Any]) -> str:
    return json.dumps(msg, separators=(",", ":"))


def loads(raw: str | bytes) -> dict[str, Any]:
    msg = json.loads(raw)
    if not isinstance(msg, dict) or "type" not in msg:
        raise ValueError("message must be a JSON object with a 'type' field")
    return msg


def validate(msg: dict[str, Any]) -> dict[str, Any]:
    """Light structural validation. Raises ``ValueError`` on a malformed message.

    Kept intentionally permissive: unknown extra fields are allowed so the
    protocol can evolve without breaking older peers.
    """
    t = msg.get("type")
    if t == MSG_EMOTION and msg.get("tag") not in EMOTION_TAGS:
        raise ValueError(f"emotion message with bad tag: {msg.get('tag')!r}")
    if t == MSG_AUDIO_CHUNK and not isinstance(msg.get("data"), str):
        raise ValueError("audio_chunk message without base64 'data'")
    if t == MSG_STATE and msg.get("state") not in RUNTIME_STATES:
        raise ValueError(f"state message with bad state: {msg.get('state')!r}")
    if t == MSG_PTT and msg.get("state") not in (PTT_DOWN, PTT_UP):
        raise ValueError(f"ptt message with bad state: {msg.get('state')!r}")
    return msg


# --- streaming emotion-tag extraction --------------------------------------
@dataclass(frozen=True)
class EmotionEvent:
    """A single ``[tag]`` occurrence located in the cleaned text stream.

    ``at_text_offset`` is the character offset into the *spoken* (tag-stripped)
    text at which the emotion takes effect, matching the wire field of the same
    name. The body uses it to time-align face changes with the audio.
    """

    tag: str
    at_text_offset: int


class EmotionTagStripper:
    """Pulls ``[emotion]`` tags out of a token stream as text arrives.

    The hard part of doing this on a streamed LLM response is that a tag can be
    split across token boundaries (``"[hap"`` then ``"py] hi"``). This class
    buffers the minimum needed: only an open ``[`` whose ``]`` has not arrived
    yet is held back. Brackets that turn out not to be emotion tags (markdown
    links, array indices, ``[42]``) are passed through to the spoken text
    verbatim, so we never silently eat the user's content.

    Usage::

        s = EmotionTagStripper()
        for token in llm_stream:
            clean, events = s.feed(token)
            ...                       # speak `clean`, apply `events`
        tail = s.flush()              # any dangling, never-closed '[' text
    """

    def __init__(self, valid_tags: Iterable[str] = EMOTION_TAGS) -> None:
        self._valid = {t.lower() for t in valid_tags}
        self._pending = ""  # holds an in-progress, unclosed '[...'
        self._offset = 0  # running offset into emitted clean text

    @property
    def offset(self) -> int:
        return self._offset

    def feed(self, chunk: str) -> tuple[str, list[EmotionEvent]]:
        """Consume a chunk; return (clean_text, emotion_events)."""
        s = self._pending + chunk
        self._pending = ""
        clean: list[str] = []
        events: list[EmotionEvent] = []
        i, n = 0, len(s)
        while i < n:
            if s[i] == "[":
                close = s.find("]", i)
                if close == -1:
                    # Unclosed bracket: might be a tag still arriving. Hold it.
                    self._pending = s[i:]
                    break
                token = s[i + 1 : close].strip().lower()
                if token in self._valid:
                    events.append(EmotionEvent(token, self._offset))
                else:
                    literal = s[i : close + 1]
                    clean.append(literal)
                    self._offset += len(literal)
                i = close + 1
            else:
                nxt = s.find("[", i)
                if nxt == -1:
                    nxt = n
                seg = s[i:nxt]
                clean.append(seg)
                self._offset += len(seg)
                i = nxt
        return "".join(clean), events

    def flush(self) -> str:
        """Emit any dangling unclosed-bracket text at end of stream."""
        rest = self._pending
        self._pending = ""
        if rest:
            self._offset += len(rest)
        return rest


def strip_tags(text: str, valid_tags: Iterable[str] = EMOTION_TAGS) -> str:
    """One-shot convenience: strip emotion tags from a complete string."""
    s = EmotionTagStripper(valid_tags)
    clean, _ = s.feed(text)
    return clean + s.flush()


def find_tags(text: str, valid_tags: Iterable[str] = EMOTION_TAGS) -> list[EmotionEvent]:
    """One-shot convenience: list emotion events in a complete string."""
    s = EmotionTagStripper(valid_tags)
    _, events = s.feed(text)
    return events
