"""buddy-brain: FastAPI WebSocket server orchestrating STT -> LLM -> TTS.

Implements the body<->brain contract from PRD §6. One WebSocket connection ==
one Buddy. The pipeline is fully interruptible: an ``interrupt`` message (or a
new PTT-down) cancels any in-flight LLM + TTS generation.

Run:
    python -m brain.server                 # from repo root
    BUDDY_LLM_BACKEND=mock python -m brain.server   # no models needed
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

# Make sibling packages importable when run as a script or module.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared import protocol as P  # noqa: E402
from brain.config import load_config, load_persona  # noqa: E402
from brain.llm import build_llm  # noqa: E402
from brain.stt import build_stt  # noqa: E402
from brain.tts import build_tts  # noqa: E402
from brain.tags import TagRouter  # noqa: E402
from brain.tools import maybe_handle_tools  # noqa: E402

log = logging.getLogger("buddy.server")


class Session:
    """Per-connection conversation state and the interruptible turn task."""

    def __init__(self, ws, stt, llm, tts, persona: str) -> None:
        self.ws = ws
        self.stt = stt
        self.llm = llm
        self.tts = tts
        self.history: list[dict] = [{"role": "system", "content": persona}]
        self.capture = bytearray()  # incoming mic PCM during PTT-down
        self.turn: asyncio.Task | None = None

    async def send(self, msg: dict) -> None:
        await self.ws.send_text(P.dumps(msg))

    # --- inbound message handling ------------------------------------------
    async def handle(self, msg: dict) -> None:
        t = msg.get("type")
        if t == P.MSG_READY:
            log.info("body ready (protocol %s)", msg.get("protocol"))
        elif t == P.MSG_AUDIO_CHUNK:
            self.capture += P.decode_pcm(msg["data"])
        elif t == P.MSG_PTT:
            await self._on_ptt(msg["state"])
        elif t == P.MSG_INTERRUPT:
            await self._cancel_turn()
            await self.send(P.state("idle"))
        else:
            log.warning("ignoring unknown message type: %r", t)

    async def _on_ptt(self, state: str) -> None:
        if state == P.PTT_DOWN:
            await self._cancel_turn()         # barge-in
            self.capture = bytearray()
            await self.send(P.state("listening"))
        elif state == P.PTT_UP:
            audio = bytes(self.capture)
            self.capture = bytearray()
            self.turn = asyncio.create_task(self._run_turn(audio))

    async def _cancel_turn(self) -> None:
        if self.turn and not self.turn.done():
            self.turn.cancel()
            try:
                await self.turn
            except asyncio.CancelledError:
                pass
        self.turn = None

    # --- the turn: STT -> LLM -> TTS ---------------------------------------
    async def _run_turn(self, audio: bytes) -> None:
        try:
            await self.send(P.state("thinking"))
            transcript = await self.stt.transcribe(audio)
            log.info("user: %s", transcript)
            if not transcript.strip():
                await self.send(P.state("idle"))
                return
            self.history.append({"role": "user", "content": transcript})

            router = TagRouter()
            spoken_parts: list[str] = []
            seq = 0
            started_speaking = False

            async for token in self.llm.stream(self.history):
                clean, emotions = router.feed(token)
                for em in emotions:
                    await self.send(em)        # apply immediately, no buffering
                if clean:
                    spoken_parts.append(clean)
                    await self.send(P.text_partial(clean))
                    if not started_speaking:
                        await self.send(P.state("speaking"))
                        started_speaking = True
                    async for pcm in self.tts.stream(clean):
                        seq += 1
                        await self.send(P.audio_chunk(seq, pcm))

            tail = router.flush()
            if tail:
                spoken_parts.append(tail)

            spoken = "".join(spoken_parts).strip()
            await self.send(P.text_final(spoken))
            await self.send(P.audio_done())
            await self.send(P.state("idle"))

            self.history.append(
                {"role": "assistant", "content": spoken}
            )
            await maybe_handle_tools(spoken)  # v1: no-op hook
            log.info("buddy: %s", spoken)
        except asyncio.CancelledError:
            log.info("turn interrupted")
            raise
        except Exception:  # pragma: no cover - runtime robustness
            log.exception("turn failed")
            await self.send(P.state("idle"))


def create_app():
    """Build the FastAPI app. Imported lazily so non-server tooling can import
    this module without FastAPI installed."""
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect
    from fastapi.responses import HTMLResponse
    from fastapi.staticfiles import StaticFiles

    cfg = load_config()
    persona = load_persona(cfg.get("persona_path"))
    stt = build_stt(cfg.get("stt", {}))
    llm = build_llm(cfg.get("llm", {}))
    tts = build_tts(cfg.get("tts", {}))

    app = FastAPI(title="buddy-brain")
    web_dir = Path(__file__).resolve().parent / "web"

    @app.get("/")
    async def index() -> HTMLResponse:
        return HTMLResponse((web_dir / "index.html").read_text(encoding="utf-8"))

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        session = Session(ws, stt, llm, tts, persona)
        log.info("client connected")
        try:
            while True:
                raw = await ws.receive_text()
                try:
                    msg = P.validate(P.loads(raw))
                except ValueError as exc:
                    log.warning("bad message: %s", exc)
                    continue
                await session.handle(msg)
        except WebSocketDisconnect:
            log.info("client disconnected")
        finally:
            await session._cancel_turn()

    return app


def main() -> None:
    cfg = load_config()
    logging.basicConfig(
        level=logging.INFO,
        format='{"ts":"%(asctime)s","lvl":"%(levelname)s","mod":"%(name)s","msg":"%(message)s"}',
    )
    import uvicorn

    srv = cfg.get("server", {})
    uvicorn.run(
        create_app(),
        host=srv.get("host", "0.0.0.0"),
        port=int(srv.get("port", 8000)),
        log_level="info",
    )


if __name__ == "__main__":
    main()
