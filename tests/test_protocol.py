import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared import protocol as p


def test_pcm_roundtrip():
    raw = bytes(range(256)) * 4
    assert p.decode_pcm(p.encode_pcm(raw)) == raw


def test_builders_have_type():
    assert p.audio_chunk(1, b"\x00\x01")["type"] == p.MSG_AUDIO_CHUNK
    assert p.emotion("happy", 5) == {
        "type": "emotion",
        "tag": "happy",
        "at_text_offset": 5,
    }
    assert p.state("speaking")["state"] == "speaking"
    assert p.ptt("down")["state"] == "down"
    assert p.ready()["protocol"] == p.PROTOCOL_VERSION


def test_builders_reject_bad_values():
    with pytest.raises(ValueError):
        p.emotion("ecstatic")
    with pytest.raises(ValueError):
        p.state("dreaming")
    with pytest.raises(ValueError):
        p.ptt("sideways")


def test_dumps_loads_roundtrip():
    msg = p.emotion("curious", 12)
    assert p.loads(p.dumps(msg)) == msg


def test_loads_rejects_non_object():
    with pytest.raises(ValueError):
        p.loads("[1, 2, 3]")


def test_validate_catches_bad_emotion():
    with pytest.raises(ValueError):
        p.validate({"type": "emotion", "tag": "nope"})
    # unknown extra fields are tolerated
    assert p.validate({"type": "emotion", "tag": "happy", "extra": 1})


def test_all_ten_emotion_tags_present():
    assert len(p.EMOTION_TAGS) == 10
    assert "listening" in p.EMOTION_TAGS
