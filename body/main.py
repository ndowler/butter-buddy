"""buddy-body entrypoint: wires eyes + audio + button + WebSocket via asyncio.

Threading model: the asyncio event loop (WebSocket I/O) runs on a background
thread; Pygame owns the main thread for its render loop (the platform-safe
arrangement). The two communicate through thread-safe primitives — renderer
methods just set attributes, the playback queue is a ``queue.Queue``, and
outbound sends are marshalled with ``run_coroutine_threadsafe``.

Run on the Jetson:  python body/main.py
Desktop dev (no GPIO/PortAudio):  hold SPACE for push-to-talk.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from shared import protocol as P  # noqa: E402
from body.config import load_config  # noqa: E402
from body import audio_io  # noqa: E402
from body.button import build_button, KeyboardButton  # noqa: E402
from body.eyes import EyeRenderer  # noqa: E402
from body.ws_client import WSClient  # noqa: E402

log = logging.getLogger("buddy.body")


class Body:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.renderer = EyeRenderer({**cfg.get("display", {}), **cfg.get("eyes", {})})
        self.audio = audio_io.build_audio(cfg.get("audio", {}).get("sample_rate", 16000))
        self.audio.on_capture(self._on_capture)
        self.loop: asyncio.AbstractEventLoop | None = None
        self.ws = WSClient(
            cfg["brain"]["url"],
            on_message=self._on_message,
            on_connect=self._on_connect,
            on_disconnect=self._on_disconnect,
        )
        self._seq = 0
        # boot UX: sleepy until the brain says hello
        self.renderer.set_emotion("sleepy")

    # --- WebSocket callbacks (run on the asyncio thread) -------------------
    async def _on_connect(self) -> None:
        self.renderer.set_emotion("neutral")  # wake up

    async def _on_disconnect(self) -> None:
        self.renderer.set_emotion("sad")  # connection-lost UX

    async def _on_message(self, msg: dict) -> None:
        t = msg.get("type")
        if t == P.MSG_EMOTION:
            self.renderer.set_emotion(msg["tag"])
        elif t == P.MSG_STATE:
            self.renderer.set_runtime_state(msg["state"])
            if msg["state"] == "listening":
                self.renderer.set_emotion("listening")
        elif t == P.MSG_AUDIO_CHUNK:
            pcm = P.decode_pcm(msg["data"])
            self.audio.play(pcm)
            self.renderer.set_audio_level(audio_io.rms_level(pcm))
        elif t == P.MSG_AUDIO_DONE:
            self.renderer.set_audio_level(0.0)

    # --- audio capture (PortAudio callback thread) -------------------------
    def _on_capture(self, pcm: bytes) -> None:
        if self.loop is None:
            return
        self._seq += 1
        asyncio.run_coroutine_threadsafe(
            self.ws.send(P.audio_chunk(self._seq, pcm)), self.loop
        )
        self.renderer.set_audio_level(audio_io.rms_level(pcm))

    # --- push-to-talk (main thread) ----------------------------------------
    def ptt_down(self) -> None:
        if self.loop is None:
            return
        self._seq = 0
        self.audio.flush_playback()
        self.audio.begin_capture()
        asyncio.run_coroutine_threadsafe(self.ws.send(P.ptt(P.PTT_DOWN)), self.loop)

    def ptt_up(self) -> None:
        if self.loop is None:
            return
        self.audio.end_capture()
        asyncio.run_coroutine_threadsafe(self.ws.send(P.ptt(P.PTT_UP)), self.loop)

    # --- threads ------------------------------------------------------------
    def start_network_thread(self) -> None:
        def runner() -> None:
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)
            self.loop.run_until_complete(self.ws.run())

        threading.Thread(target=runner, daemon=True, name="buddy-net").start()

    def run(self) -> None:
        import pygame

        try:
            self.audio.start()
        except Exception as exc:  # pragma: no cover - depends on host
            log.warning("audio start failed: %s", exc)

        self.start_network_thread()
        button = build_button(self.cfg.get("button", {}), self.ptt_down, self.ptt_up)

        pygame.init()
        disp = self.cfg.get("display", {})
        flags = pygame.FULLSCREEN if disp.get("fullscreen", True) else 0
        screen = pygame.display.set_mode((disp.get("width", 1024), disp.get("height", 600)), flags)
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
                elif isinstance(button, KeyboardButton):
                    button.handle_pygame_event(ev)
            self.renderer.update(dt)
            self.renderer.render(screen)
            pygame.display.flip()

        button.stop()
        self.audio.stop()
        pygame.quit()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format='{"ts":"%(asctime)s","lvl":"%(levelname)s","mod":"%(name)s","msg":"%(message)s"}',
    )
    Body(load_config()).run()


if __name__ == "__main__":
    main()
