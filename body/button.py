"""Push-to-talk button on Jetson GPIO, with a keyboard fallback for desktop dev.

Fires ``on_down`` when pressed and ``on_up`` when released. Uses ``Jetson.GPIO``
when available; otherwise falls back to a keyboard listener (hold a key) so the
whole body runtime can be exercised on a laptop. Debounced.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable

log = logging.getLogger("buddy.button")


class GPIOButton:
    """Momentary button on a BCM/BOARD pin, active-low with pull-up."""

    def __init__(self, pin: int, on_down: Callable[[], None], on_up: Callable[[], None]) -> None:
        import Jetson.GPIO as GPIO  # lazy

        self._GPIO = GPIO
        self.pin = pin
        self._on_down = on_down
        self._on_up = on_up
        GPIO.setmode(GPIO.BOARD)
        GPIO.setup(pin, GPIO.IN, pull_up_down=GPIO.PUD_UP)
        GPIO.add_event_detect(pin, GPIO.BOTH, callback=self._edge, bouncetime=30)
        log.info("GPIO push-to-talk on BOARD pin %d", pin)

    def _edge(self, channel) -> None:  # pragma: no cover - needs hardware
        if self._GPIO.input(self.pin) == 0:  # active-low: pressed
            self._on_down()
        else:
            self._on_up()

    def stop(self) -> None:
        self._GPIO.cleanup(self.pin)


class KeyboardButton:
    """Fallback: hold a key (default Space) as push-to-talk. Uses pygame events
    when a display loop is present, else a blocking stdin thread."""

    def __init__(self, on_down: Callable[[], None], on_up: Callable[[], None], key: str = "space") -> None:
        self._on_down = on_down
        self._on_up = on_up
        self.key = key
        self._down = False
        log.info("keyboard push-to-talk (hold %s)", key)

    def handle_pygame_event(self, event) -> None:
        import pygame

        keymap = {"space": pygame.K_SPACE}
        k = keymap.get(self.key, pygame.K_SPACE)
        if event.type == pygame.KEYDOWN and event.key == k and not self._down:
            self._down = True
            self._on_down()
        elif event.type == pygame.KEYUP and event.key == k and self._down:
            self._down = False
            self._on_up()

    def stop(self) -> None:
        pass


def build_button(config: dict, on_down, on_up):
    """Factory: GPIO if configured & available, else keyboard fallback."""
    if config.get("backend", "auto") in ("gpio", "auto"):
        try:
            return GPIOButton(config.get("pin", 18), on_down, on_up)
        except Exception as exc:  # pragma: no cover - depends on host
            if config.get("backend") == "gpio":
                raise
            log.warning("Jetson.GPIO unavailable (%s); keyboard fallback", exc)
    return KeyboardButton(on_down, on_up, config.get("key", "space"))
