import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "body"))

from body.tag_parser import TagParser


def test_parser_fires_callback_per_tag():
    seen = []
    tp = TagParser(on_emotion=seen.append)
    clean = tp.feed("[surprised] whoa [neutral] ok")
    clean += tp.flush()
    assert seen == ["surprised", "neutral"]
    assert clean == " whoa  ok"


def test_parser_streams_callbacks_immediately():
    seen = []
    tp = TagParser(on_emotion=seen.append)
    tp.feed("[listen")  # partial, nothing yet
    assert seen == []
    tp.feed("ing] go")  # completes -> fires now
    assert seen == ["listening"]
