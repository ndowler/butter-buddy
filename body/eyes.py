"""Procedural eye renderer for Buddy's face (Pygame, 60 fps, fullscreen).

Draws two eyes from the layered model in PRD §5, blends between expressions with
easeInOutCubic over 250 ms, and layers idle life on top (blink, saccade,
breathing, speaking pulse). The expression math lives in ``eye_states.py`` so it
can be unit-tested; this file is purely the rendering + animation loop.

``pygame`` is imported lazily so this module can be imported on a headless box
(the test harness and CI import :class:`EyeRenderer` without opening a window).
"""

from __future__ import annotations

import math
import random
from dataclasses import replace
from typing import Optional

import eye_states as es


class EyeRenderer:
    """Stateful eye animator. Drive it with :meth:`set_emotion` /
    :meth:`set_runtime_state` / :meth:`set_audio_level`, call :meth:`update(dt)`
    each frame, then :meth:`render(surface)`."""

    def __init__(self, config: Optional[dict] = None) -> None:
        config = config or {}
        self.width = config.get("width", 1024)
        self.height = config.get("height", 600)
        self.bg = tuple(config.get("background", (8, 12, 20)))
        self.base_iris = tuple(config.get("iris_color", es.WARM_BLUE))
        self.color_per_emotion = config.get("color_per_emotion", True)
        self.mouth_glow = config.get("mouth_glow", True)
        self.transition_s = config.get("transition_ms", es.TRANSITION_MS) / 1000.0

        # expression blend state
        self._current = es.get_config("neutral")
        self._from = self._current
        self._target = self._current
        self._target_name = "neutral"
        self._t = 1.0  # transition progress (1 == settled)
        self._held = 0.0  # seconds the target has been settled (for decays_to)

        # runtime + idle state
        self.runtime_state = "idle"
        self.audio_level = 0.0  # 0..1, smoothed RMS for pulse / listening bar
        self._blink = 1.0  # 1 == open, 0 == shut
        self._blink_timer = self._next_blink_interval()
        self._blinking = False
        self._blink_phase = 0.0
        self._saccade = [0.0, 0.0]
        self._saccade_timer = random.uniform(8, 15)
        self._clock = 0.0

    # --- public control -----------------------------------------------------
    def set_emotion(self, tag: str) -> None:
        target = es.get_config(tag)
        if not self.color_per_emotion:
            target = replace(target, iris_color=self.base_iris)
        self._from = self._current
        self._target = target
        self._target_name = tag
        self._t = 0.0
        self._held = 0.0

    def set_runtime_state(self, state: str) -> None:
        self.runtime_state = state

    def set_audio_level(self, level: float) -> None:
        # exponential smoothing keeps the pulse from jittering
        self.audio_level += (max(0.0, min(1.0, level)) - self.audio_level) * 0.4

    # --- per-frame update ---------------------------------------------------
    def update(self, dt: float) -> None:
        self._clock += dt

        # expression blend
        if self._t < 1.0:
            self._t = min(1.0, self._t + dt / self.transition_s)
            eased = es.ease_in_out_cubic(self._t)
            self._current = es.lerp_config(self._from, self._target, eased)
        else:
            self._current = self._target
            self._held += dt
            # auto-decay (e.g. surprised -> neutral)
            if self._target.decays_to and self._held >= self._target.decay_after:
                self.set_emotion(self._target.decays_to)

        self._update_blink(dt)
        self._update_saccade(dt)

    def _next_blink_interval(self) -> float:
        return random.uniform(3.0, 7.0)

    def _update_blink(self, dt: float) -> None:
        rate = max(0.05, self._current.blink_rate)
        if self._blinking:
            self._blink_phase += dt / 0.18  # full blink ~180ms
            # 0 -> shut at 0.5 -> open at 1.0
            self._blink = abs(math.cos(self._blink_phase * math.pi))
            if self._blink_phase >= 1.0:
                self._blinking = False
                self._blink = 1.0
        else:
            self._blink_timer -= dt * rate
            if self._blink_timer <= 0:
                self._blinking = True
                self._blink_phase = 0.0
                self._blink_timer = self._next_blink_interval()

    def _update_saccade(self, dt: float) -> None:
        self._saccade_timer -= dt
        if self._saccade_timer <= 0:
            self._saccade = [random.uniform(-0.12, 0.12), random.uniform(-0.08, 0.08)]
            self._saccade_timer = random.uniform(8, 15)
        # decay the offset back toward zero
        self._saccade[0] *= (1 - dt * 1.5)
        self._saccade[1] *= (1 - dt * 1.5)

    # --- rendering ----------------------------------------------------------
    def render(self, surface) -> None:
        import pygame

        surface.fill(self.bg)
        cfg = self._current

        # breathing: subtle ±2% scale at 0.5 Hz
        breathe = 1.0 + 0.02 * math.sin(2 * math.pi * 0.5 * self._clock)
        eye_w = int(self.width * 0.18)
        eye_h_base = int(self.height * 0.34)
        cy = int(self.height * 0.46)
        gap = int(self.width * 0.26)
        centers = [self.width // 2 - gap // 2, self.width // 2 + gap // 2]

        for i, cx in enumerate(centers):
            asym = cfg.asymmetry if i == 1 else 1.0
            h = eye_h_base * cfg.eye_height * asym * breathe * max(0.04, self._blink)
            self._draw_eye(pygame, surface, cx, cy, eye_w, int(h), cfg, eye_index=i)

        if self.mouth_glow:
            self._draw_mouth_glow(pygame, surface)
        if self.runtime_state == "listening":
            self._draw_audio_bar(pygame, surface)

    def _draw_eye(self, pygame, surface, cx, cy, w, h, cfg, eye_index) -> None:
        h = max(2, h)
        sclera_rect = pygame.Rect(cx - w // 2, cy - h // 2, w, h)

        # 1. sclera
        pygame.draw.ellipse(surface, (240, 246, 255), sclera_rect)

        # iris colour, optionally brightened
        ir, ig, ib = cfg.iris_color
        b = cfg.iris_brightness
        if self.runtime_state == "speaking":
            b *= 1.0 + 0.10 * self.audio_level  # speaking pulse
        iris_col = (min(255, int(ir * b)), min(255, int(ig * b)), min(255, int(ib * b)))

        # gaze offset (look + saccade), with confused pupil skew mirrored per eye
        skew = cfg.pupil_skew * (1 if eye_index == 0 else -1)
        gx = (cfg.look[0] + self._saccade[0] + skew) * (w * 0.28)
        gy = (cfg.look[1] + self._saccade[1]) * (h * 0.28)
        px, py = int(cx + gx), int(cy + gy)

        # 2. iris
        iris_r = int(min(w, h) * 0.30)
        pygame.draw.circle(surface, iris_col, (px, py), iris_r)
        # 3. pupil (dilation)
        pupil_r = max(2, int(iris_r * 0.55 * cfg.pupil_dilation))
        pygame.draw.circle(surface, (8, 12, 20), (px, py), pupil_r)
        # 6. highlight (fixed upper-left reflection)
        hl = max(2, iris_r // 4)
        pygame.draw.circle(surface, (255, 255, 255), (px - iris_r // 3, py - iris_r // 3), hl)

        # 4 & 5. eyelids — background-coloured wedges whose inner edge slope
        # encodes the expression. Positive slope arcs the lid away from the eye.
        self._draw_lid(pygame, surface, sclera_rect, cfg.top_lid_slope, top=True)
        self._draw_lid(pygame, surface, sclera_rect, cfg.bottom_lid_slope, top=False)

    def _draw_lid(self, pygame, surface, rect, slope, top) -> None:
        # slope shifts one corner of a covering quad up/down relative to the
        # other, producing droops (negative) and arcs (positive).
        x, y, w, h = rect
        drop = int(slope * h * 0.6)
        if top:
            base = y - 1
            pts = [(x - 2, y - h), (x + w + 2, y - h),
                   (x + w + 2, base - drop), (x - 2, base + drop)]
        else:
            base = y + h + 1
            pts = [(x - 2, base + drop), (x + w + 2, base - drop),
                   (x + w + 2, y + 2 * h), (x - 2, y + 2 * h)]
        pygame.draw.polygon(surface, self.bg, pts)

    def _draw_mouth_glow(self, pygame, surface) -> None:
        # soft horizontal bar below the eyes, brightness follows audio level
        level = self.audio_level if self.runtime_state == "speaking" else 0.12
        col = self._current.iris_color
        w = int(self.width * 0.30 * (0.6 + 0.4 * level))
        h = max(6, int(self.height * 0.04 * (0.5 + level)))
        x = (self.width - w) // 2
        y = int(self.height * 0.84)
        glow = pygame.Surface((w, h), pygame.SRCALPHA)
        alpha = int(60 + 160 * level)
        pygame.draw.ellipse(glow, (*col, alpha), glow.get_rect())
        surface.blit(glow, (x, y))

    def _draw_audio_bar(self, pygame, surface) -> None:
        w = int(self.width * 0.5 * self.audio_level)
        h = max(4, int(self.height * 0.02))
        x = (self.width - int(self.width * 0.5)) // 2
        y = int(self.height * 0.9)
        pygame.draw.rect(surface, (150, 205, 255), (x, y, max(2, w), h), border_radius=h // 2)

    # --- standalone run loop ------------------------------------------------
    def run(self, fullscreen: bool = True) -> None:  # pragma: no cover - needs display
        import pygame

        pygame.init()
        flags = pygame.FULLSCREEN if fullscreen else 0
        screen = pygame.display.set_mode((self.width, self.height), flags)
        pygame.display.set_caption("Buddy")
        pygame.mouse.set_visible(False)
        clock = pygame.time.Clock()
        running = True
        while running:
            dt = clock.tick(60) / 1000.0
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT or (
                    ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE
                ):
                    running = False
            self.update(dt)
            self.render(screen)
            pygame.display.flip()
        pygame.quit()


if __name__ == "__main__":  # pragma: no cover
    import itertools
    import sys

    r = EyeRenderer({"width": 1024, "height": 600})
    # quick local demo: cycle through every state on a timer
    if "--demo" in sys.argv:
        import pygame

        pygame.init()
        screen = pygame.display.set_mode((1024, 600))
        clock = pygame.time.Clock()
        states = itertools.cycle(es.STATE_CONFIGS.keys())
        r.set_emotion(next(states))
        t = 0.0
        running = True
        while running:
            dt = clock.tick(60) / 1000.0
            t += dt
            if t > 1.6:
                t = 0.0
                r.set_emotion(next(states))
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    running = False
            r.set_audio_level(0.5 + 0.5 * math.sin(t * 8))
            r.update(dt)
            r.render(screen)
            pygame.display.flip()
        pygame.quit()
    else:
        r.run(fullscreen=True)
