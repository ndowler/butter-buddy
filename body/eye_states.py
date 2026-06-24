"""Pure (no-pygame) model of Buddy's eye expressions and the math to blend them.

Everything here is side-effect free and unit-tested. ``eyes.py`` consumes this
module to do the actual rendering. Keeping the model separate means the
expression table, easing curves, and interpolation can be verified on a machine
with no display and no GPU.

Coordinate / unit conventions
------------------------------
* ``eye_height``       scale factor on the resting eye height (1.0 == 100%).
* ``*_lid_slope``      curvature of an eyelid. Positive arcs the lid *upward*
                       (away from pupil); negative droops it down over the eye.
                       Range roughly [-0.6, +0.4]; see the PRD table.
* ``pupil_dilation``   multiplier on resting pupil radius (1.0 == normal).
* ``iris_color``       (r, g, b) ints 0-255.
* ``look``             (dx, dy) gaze offset in normalised eye-radii; +y is down.
* ``asymmetry``        right-eye height multiplier relative to left (1.05 == the
                       right eye is 5% larger, used by ``curious``).
* ``pupil_skew``       horizontal pupil misalignment in normalised radii applied
                       with opposite sign per eye (``confused``).
* ``blink_rate``       multiplier on the idle blink frequency (sleepy < 1).
* ``decays_to``        optional state name this expression relaxes into after
                       ``decay_after`` seconds (``surprised`` -> ``neutral``).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional

# Default warm blue, per PRD §8. Overridable via body/config.yaml.
WARM_BLUE = (74, 158, 255)  # #4A9EFF
DIM_BLUE = (52, 110, 178)
BRIGHT_BLUE = (122, 192, 255)
BRIGHTER_BLUE = (150, 205, 255)
RED_ORANGE = (255, 92, 44)

# Default transition time and easing window, per PRD §5.
TRANSITION_MS = 250


@dataclass(frozen=True)
class EyeConfig:
    """Target parameters for one expression. Two eyes share one config; the
    per-eye differences (asymmetry, pupil_skew, look mirroring) are derived at
    render time."""

    eye_height: float = 1.0
    top_lid_slope: float = 0.0
    bottom_lid_slope: float = 0.0
    pupil_dilation: float = 1.0
    iris_color: tuple[int, int, int] = WARM_BLUE
    look: tuple[float, float] = (0.0, 0.0)
    asymmetry: float = 1.0
    pupil_skew: float = 0.0
    blink_rate: float = 1.0
    iris_brightness: float = 1.0
    decays_to: Optional[str] = None
    decay_after: float = 1.2  # seconds


# The 10 canonical states from the PRD §5 table.
STATE_CONFIGS: dict[str, EyeConfig] = {
    "neutral": EyeConfig(),
    "happy": EyeConfig(
        eye_height=1.0,
        bottom_lid_slope=0.3,  # arc up -> "smiling" eyes
    ),
    "sad": EyeConfig(
        eye_height=0.7,
        top_lid_slope=-0.2,  # droop
        pupil_dilation=0.85,
        iris_color=DIM_BLUE,
        look=(0.0, 0.18),  # look down
        iris_brightness=0.8,
    ),
    "angry": EyeConfig(
        eye_height=0.6,
        top_lid_slope=-0.5,  # inward/down
        pupil_dilation=0.8,
        iris_color=RED_ORANGE,
    ),
    "thinking": EyeConfig(
        eye_height=0.9,
        look=(-0.18, -0.16),  # up-left, slow drift added by renderer
        iris_color=WARM_BLUE,
    ),
    "curious": EyeConfig(
        eye_height=1.1,
        top_lid_slope=0.1,
        pupil_dilation=1.25,
        asymmetry=1.05,  # one eye 5% larger
    ),
    "confused": EyeConfig(
        eye_height=0.9,
        top_lid_slope=-0.1,
        pupil_skew=0.12,  # pupils slightly misaligned, opposite per eye
    ),
    "sleepy": EyeConfig(
        eye_height=0.3,
        top_lid_slope=-0.4,
        pupil_dilation=0.85,
        iris_color=DIM_BLUE,
        iris_brightness=0.7,
        blink_rate=0.4,  # slow blink
    ),
    "surprised": EyeConfig(
        eye_height=1.3,
        top_lid_slope=0.2,
        bottom_lid_slope=-0.1,
        pupil_dilation=1.5,
        iris_color=BRIGHT_BLUE,
        iris_brightness=1.15,
        decays_to="neutral",  # brief, then relax
        decay_after=0.9,
    ),
    "listening": EyeConfig(
        eye_height=1.0,
        pupil_dilation=1.25,
        iris_color=BRIGHTER_BLUE,
        iris_brightness=1.2,
        # bottom audio-level bar drawn by the renderer when state == listening
    ),
}

DEFAULT_STATE = "neutral"


# --- easing & interpolation -------------------------------------------------
def clamp01(t: float) -> float:
    return 0.0 if t < 0.0 else 1.0 if t > 1.0 else t


def ease_in_out_cubic(t: float) -> float:
    """Smooth S-curve on [0, 1], per PRD transition spec."""
    t = clamp01(t)
    if t < 0.5:
        return 4 * t * t * t
    f = 2 * t - 2
    return 0.5 * f * f * f + 1


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_color(
    a: tuple[int, int, int], b: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    return (
        int(round(lerp(a[0], b[0], t))),
        int(round(lerp(a[1], b[1], t))),
        int(round(lerp(a[2], b[2], t))),
    )


def lerp_config(a: EyeConfig, b: EyeConfig, t: float) -> EyeConfig:
    """Blend two expressions. ``t`` should already be eased by the caller.

    Non-numeric fields (``decays_to``) snap to the target once we are past the
    half-way point so a decaying state hands off cleanly.
    """
    return EyeConfig(
        eye_height=lerp(a.eye_height, b.eye_height, t),
        top_lid_slope=lerp(a.top_lid_slope, b.top_lid_slope, t),
        bottom_lid_slope=lerp(a.bottom_lid_slope, b.bottom_lid_slope, t),
        pupil_dilation=lerp(a.pupil_dilation, b.pupil_dilation, t),
        iris_color=lerp_color(a.iris_color, b.iris_color, t),
        look=(lerp(a.look[0], b.look[0], t), lerp(a.look[1], b.look[1], t)),
        asymmetry=lerp(a.asymmetry, b.asymmetry, t),
        pupil_skew=lerp(a.pupil_skew, b.pupil_skew, t),
        blink_rate=lerp(a.blink_rate, b.blink_rate, t),
        iris_brightness=lerp(a.iris_brightness, b.iris_brightness, t),
        decays_to=b.decays_to if t >= 0.5 else a.decays_to,
        decay_after=b.decay_after,
    )


def get_config(state: str) -> EyeConfig:
    """Look up a state config, falling back to neutral for unknown tags."""
    return STATE_CONFIGS.get(state, STATE_CONFIGS[DEFAULT_STATE])


def with_iris_color(cfg: EyeConfig, color: tuple[int, int, int]) -> EyeConfig:
    """Return a copy with the iris color replaced (used when config.yaml
    overrides the base palette but a state keeps its mood color)."""
    return replace(cfg, iris_color=color)
