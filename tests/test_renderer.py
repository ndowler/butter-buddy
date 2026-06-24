"""Smoke test for the Pygame eye renderer. Skipped where pygame isn't installed.

Runs headless via SDL's dummy video driver, so it needs no display.
"""

import os
import sys

import pytest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "body"))

pygame = pytest.importorskip("pygame")

import eye_states as es  # noqa: E402
from eyes import EyeRenderer  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _pg():
    pygame.init()
    yield
    pygame.quit()


def test_renders_every_state_without_error():
    surf = pygame.Surface((1024, 600))
    r = EyeRenderer({"width": 1024, "height": 600})
    for tag in es.STATE_CONFIGS:
        r.set_emotion(tag)
        for _ in range(15):  # let the 250ms transition run
            r.set_audio_level(0.6)
            r.update(1 / 60)
            r.render(surf)
    arr = pygame.surfarray.array3d(surf)
    nonbg = (arr != (8, 12, 20)).any(axis=2).sum()
    assert nonbg > 1000  # actually drew eyes


def test_runtime_states_and_decay():
    surf = pygame.Surface((1024, 600))
    r = EyeRenderer({"width": 1024, "height": 600})
    for st in ("idle", "listening", "thinking", "speaking"):
        r.set_runtime_state(st)
        r.update(1 / 60)
        r.render(surf)
    # surprised auto-decays back to neutral after its decay window
    r.set_emotion("surprised")
    for _ in range(120):  # ~2s
        r.update(1 / 60)
    assert r._target_name == "neutral"
