import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "body"))

import eye_states as es
from shared.protocol import EMOTION_TAGS


def test_all_emotion_tags_have_a_config():
    for tag in EMOTION_TAGS:
        assert tag in es.STATE_CONFIGS, f"missing eye config for {tag}"
    assert len(es.STATE_CONFIGS) == len(EMOTION_TAGS)


def test_easing_endpoints_and_monotonicity():
    assert es.ease_in_out_cubic(0.0) == 0.0
    assert es.ease_in_out_cubic(1.0) == 1.0
    assert abs(es.ease_in_out_cubic(0.5) - 0.5) < 1e-9
    prev = -1.0
    for i in range(101):
        v = es.ease_in_out_cubic(i / 100)
        assert v >= prev  # non-decreasing
        prev = v


def test_easing_clamps_out_of_range():
    assert es.ease_in_out_cubic(-1.0) == 0.0
    assert es.ease_in_out_cubic(2.0) == 1.0


def test_lerp_config_endpoints():
    a = es.STATE_CONFIGS["neutral"]
    b = es.STATE_CONFIGS["surprised"]
    assert es.lerp_config(a, b, 0.0).eye_height == a.eye_height
    assert es.lerp_config(a, b, 1.0).eye_height == b.eye_height
    mid = es.lerp_config(a, b, 0.5)
    assert min(a.eye_height, b.eye_height) <= mid.eye_height <= max(a.eye_height, b.eye_height)


def test_lerp_color_midpoint():
    assert es.lerp_color((0, 0, 0), (10, 20, 30), 0.5) == (5, 10, 15)


def test_surprised_decays_to_neutral():
    assert es.STATE_CONFIGS["surprised"].decays_to == "neutral"


def test_angry_is_red_orange_and_narrow():
    cfg = es.STATE_CONFIGS["angry"]
    assert cfg.iris_color[0] > cfg.iris_color[2]  # more red than blue
    assert cfg.eye_height < 1.0


def test_curious_is_asymmetric_and_dilated():
    cfg = es.STATE_CONFIGS["curious"]
    assert cfg.asymmetry != 1.0
    assert cfg.pupil_dilation > 1.0


def test_get_config_falls_back_to_neutral():
    assert es.get_config("not-a-state") is es.STATE_CONFIGS["neutral"]


def test_sleepy_blinks_slower():
    assert es.STATE_CONFIGS["sleepy"].blink_rate < 1.0
