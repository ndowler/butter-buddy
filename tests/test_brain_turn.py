"""The brain's turn loop, driven through a fake WebSocket and fake models."""

import asyncio
import json
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
pytest.importorskip("yaml")

from brain.llm import MockLLM
from brain.server import MAX_HISTORY, Session
from brain.stt import MockSTT, WhisperSTT
from brain.tags import Phraser, TagRouter
from brain.tts import KokoroTTS, MockTTS
from shared import protocol as P


class FakeWS:
    def __init__(self):
        self.sent = []

    async def send_text(self, raw):
        self.sent.append(json.loads(raw))


class RecordingTTS(MockTTS):
    def __init__(self):
        super().__init__()
        self.phrases = []

    async def stream(self, text):
        self.phrases.append(text)
        async for pcm in super().stream(text):
            yield pcm


def phrases_of(text, size):
    """Run text through router + phraser in chunks of `size` characters."""
    router, phraser, out = TagRouter(), Phraser(), []
    for i in range(0, len(text), size):
        out += phraser.feed(*router.feed(text[i : i + size]))
    out += phraser.feed(router.flush(), []) + phraser.flush()
    return [x if isinstance(x, str) else f"[{x['tag']}]" for x in out]


@pytest.mark.parametrize("size", [1, 3, 7, 1000])
def test_phrases_do_not_depend_on_token_boundaries(size):
    text = '[curious] Oh, what a lovely bird, really! It weighs 3.5 oz, wow. [happy] I love it [sad] but it left'
    assert phrases_of(text, size) == [
        "[curious]", "Oh, what a lovely bird,", "really!", "It weighs 3.5 oz, wow.",
        "[happy]", "I love it", "[sad]", "but it left",
    ]


def test_phraser_never_speaks_bare_punctuation():
    assert phrases_of("[happy] ... [sad] - Hi there.", 4) == ["[happy]", "[sad]", "- Hi there."]


def test_turn_speaks_phrases_and_keeps_order():
    async def go():
        ws, tts = FakeWS(), RecordingTTS()
        s = Session(ws, MockSTT(), MockLLM("[happy] Hello there. How are [curious] you"), tts, "persona")
        await s.handle(P.ptt("down"))
        await s.handle(P.ptt("up"))
        await s.turn
        return ws.sent, tts.phrases, s.history

    sent, phrases, history = asyncio.run(go())
    assert phrases == ["Hello there.", "How are", "you"]  # not one call per token
    kinds = [m.get("state") or m.get("tag") or m["type"] for m in sent if m["type"] != "audio_chunk"]
    assert kinds == ["listening", "thinking", "happy", "text_partial", "speaking", "text_partial",
                     "curious", "text_partial", "text_final", "audio_done", "idle"]
    assert history[-1] == {"role": "assistant", "content": "[happy] Hello there. How are [curious] you"}


def test_barge_in_lands_while_models_block_and_keeps_what_was_said():
    class SlowPipeline:  # synchronous, like Kokoro
        def __call__(self, text, voice, speed):
            for _ in range(20):
                time.sleep(0.1)
                yield None, None, [0.0] * 240

    async def go():
        ws = FakeWS()
        tts = KokoroTTS.__new__(KokoroTTS)
        tts.voice, tts.speed, tts.sample_rate, tts._pipeline = "v", 1.0, 16000, SlowPipeline()
        s = Session(ws, MockSTT(), MockLLM("[happy] A long story. The end."), tts, "persona")
        await s.handle(P.ptt("up"))
        while not any(m["type"] == "audio_chunk" for m in ws.sent):
            await asyncio.sleep(0.01)
        t = time.perf_counter()
        await s.handle(P.ptt("down"))
        took = time.perf_counter() - t
        n = len(ws.sent)
        await asyncio.sleep(0.3)
        assert len(ws.sent) == n and ws.sent[-1] == P.state("listening")  # nothing trails in
        return took, s.history

    pytest.importorskip("numpy")
    took, history = asyncio.run(go())
    assert took < 0.08  # less than one inference step: the loop was never blocked
    assert history[-1] == {"role": "assistant", "content": "[happy] A long story."}


def test_whisper_does_not_block_the_event_loop():
    class SlowModel:
        def transcribe(self, *a, **k):
            time.sleep(0.3)
            return [], None

    async def go():
        stt = WhisperSTT.__new__(WhisperSTT)
        stt.language, stt._model = "en", SlowModel()
        job = asyncio.create_task(stt.transcribe(b"\0\0" * 160))
        t = time.perf_counter()
        await asyncio.sleep(0.02)
        assert time.perf_counter() - t < 0.2
        await job

    pytest.importorskip("numpy")
    asyncio.run(go())


def test_history_is_bounded_and_keeps_persona():
    async def go():
        s = Session(FakeWS(), MockSTT("hi"), MockLLM("Hey."), MockTTS(), "persona")
        for _ in range(MAX_HISTORY):
            await s.handle(P.ptt("up"))
            await s.turn
            assert len(s.history) <= MAX_HISTORY + 2
        return s.history

    history = asyncio.run(go())
    assert history[0] == {"role": "system", "content": "persona"}
    assert history[-1]["content"] == "Hey."


def test_app_serves_a_turn_from_any_directory(tmp_path, monkeypatch):
    pytest.importorskip("httpx")
    testclient = pytest.importorskip("fastapi.testclient")
    from brain.server import create_app

    monkeypatch.chdir(tmp_path)
    for part in ("STT", "LLM", "TTS"):
        monkeypatch.setenv(f"BUDDY_{part}_BACKEND", "mock")
    with testclient.TestClient(create_app()).websocket_connect("/ws") as ws:
        ws.send_text('{"type":"audio_chunk"}')  # malformed: ignored, connection survives
        ws.send_text('{"type":"audio_chunk","data":"abc"}')
        ws.send_text(P.dumps(P.ptt("up")))
        types = []
        while not types or types[-1] != "audio_done":
            types.append(ws.receive_json()["type"])
    assert "emotion" in types and "audio_chunk" in types
