import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.protocol import EmotionTagStripper, find_tags, strip_tags


def test_basic_strip_and_extract():
    text = "[curious] Oh! What kind of bird? [happy] I love the feeder."
    assert strip_tags(text) == " Oh! What kind of bird?  I love the feeder."
    events = find_tags(text)
    assert [e.tag for e in events] == ["curious", "happy"]
    # offsets index into the cleaned text
    assert events[0].at_text_offset == 0
    assert strip_tags(text)[events[1].at_text_offset:].startswith(" I love")


def test_tag_split_across_chunks():
    s = EmotionTagStripper()
    out = ""
    events = []
    for chunk in ["[ha", "pp", "y] hel", "lo wor", "ld"]:
        clean, ev = s.feed(chunk)
        out += clean
        events += ev
    out += s.flush()
    assert out == " hello world"
    assert [e.tag for e in events] == ["happy"]


def test_bracket_split_at_boundary():
    s = EmotionTagStripper()
    out = ""
    events = []
    for chunk in ["all good ", "[", "thinking", "]", " hmm"]:
        clean, ev = s.feed(chunk)
        out += clean
        events += ev
    out += s.flush()
    assert out == "all good  hmm"
    assert [e.tag for e in events] == ["thinking"]


def test_non_emotion_brackets_pass_through():
    # array indices and markdown-ish brackets must not be eaten
    assert strip_tags("the answer is x[42] not y[neutral]") == "the answer is x[42] not y"
    # [neutral] IS a valid tag and gets stripped; [42] is preserved
    assert [e.tag for e in find_tags("x[42][sad]")] == ["sad"]


def test_unclosed_bracket_flushed_literally():
    s = EmotionTagStripper()
    clean, ev = s.feed("hello [worl")
    assert clean == "hello "
    assert ev == []
    # never closed -> emitted verbatim on flush
    assert s.flush() == "[worl"


def test_unknown_tag_kept_verbatim():
    assert strip_tags("[ecstatic] hi") == "[ecstatic] hi"
    assert find_tags("[ecstatic] hi") == []


def test_case_and_whitespace_insensitive():
    assert [e.tag for e in find_tags("[ HAPPY ]hi")] == ["happy"]


def test_offset_tracks_only_clean_text():
    events = find_tags("hello [happy]world")
    # 'hello ' is 6 chars of clean text before the tag
    assert events[0].at_text_offset == 6
