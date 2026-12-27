"""Body playback: no lost audio, and the face follows what is being heard."""

import asyncio
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "body")]
pytest.importorskip("numpy")
pytest.importorskip("yaml")

from body.audio_io import AudioIO
from body.main import Body
from shared import protocol as P


def playing_audio():
    a = AudioIO()
    a._out_stream = object()  # pretend the speaker is open
    return a


def pull(a, nbytes):
    out = bytearray(nbytes)
    a._play_cb(out, nbytes // 2, None, None)
    return bytes(out)


def test_chunks_longer_than_a_block_are_played_in_full():
    a, pcm = playing_audio(), bytes(range(1, 251)) * 10
    a.play(pcm)
    heard = b"".join(pull(a, 512) for _ in range(6))
    assert heard[: len(pcm)] == pcm
    assert not any(heard[len(pcm):])


def test_mark_fires_after_the_audio_before_it():
    a, fired = playing_audio(), []
    a.play(b"\1\1" * 512)
    a.mark(lambda: fired.append(1))
    pull(a, 512)
    assert not fired
    pull(a, 512)
    pull(a, 512)
    assert fired == [1]


def test_flush_drops_the_partly_played_chunk_too():
    a = playing_audio()
    a.play(b"\1\1" * 5000)
    pull(a, 512)
    a.flush_playback()
    assert not any(pull(a, 512))


def test_mark_is_immediate_without_a_speaker():
    fired = []
    AudioIO().mark(lambda: fired.append(1))
    assert fired == [1]


def test_interrupted_reply_is_dropped_until_brain_acknowledges():
    b = Body({"brain": {"url": "ws://unused"}})
    b.audio = playing_audio()
    b.loop = asyncio.new_event_loop()
    seen = []
    b.renderer.set_emotion = seen.append
    b.renderer.set_runtime_state = lambda s: setattr(b.renderer, "runtime_state", s)

    def recv(*msgs):
        for m in msgs:
            asyncio.run(b._on_message(m))

    recv(P.emotion("happy"), P.audio_chunk(1, b"\1\1" * 5000))
    b.ptt_down()
    b.audio.end_capture()
    recv(P.audio_chunk(2, b"\1\1" * 5000), P.emotion("angry"), P.state("idle"))
    assert not any(pull(b.audio, 512))
    recv(P.state("listening"), P.state("thinking"), P.state("idle"))
    pull(b.audio, 512)
    assert seen == ["listening", "thinking", "neutral"]
