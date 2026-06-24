"""WebSocket client to the brain, with reconnect-on-drop and message routing.

Wraps the ``websockets`` library. On disconnect it retries with capped backoff
and fires ``on_disconnect`` / ``on_connect`` so the renderer can show the
connection-lost (sad) and back-online states described in PRD §6 / Phase 6.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from typing import Awaitable, Callable, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared import protocol as P  # noqa: E402

log = logging.getLogger("buddy.ws")


class WSClient:
    def __init__(
        self,
        url: str,
        on_message: Callable[[dict], Awaitable[None]],
        on_connect: Optional[Callable[[], Awaitable[None]]] = None,
        on_disconnect: Optional[Callable[[], Awaitable[None]]] = None,
    ) -> None:
        self.url = url
        self._on_message = on_message
        self._on_connect = on_connect
        self._on_disconnect = on_disconnect
        self._ws = None
        self._connected = asyncio.Event()

    async def send(self, msg: dict) -> None:
        if self._ws is not None:
            try:
                await self._ws.send(P.dumps(msg))
            except Exception as exc:  # pragma: no cover - network dependent
                log.debug("send failed: %s", exc)

    async def run(self) -> None:
        import websockets  # lazy

        backoff = 1.0
        while True:
            try:
                async with websockets.connect(self.url, max_size=None) as ws:
                    self._ws = ws
                    self._connected.set()
                    backoff = 1.0
                    log.info("connected to %s", self.url)
                    if self._on_connect:
                        await self._on_connect()
                    await self.send(P.ready())
                    async for raw in ws:
                        try:
                            msg = P.validate(P.loads(raw))
                        except ValueError as exc:
                            log.warning("bad message: %s", exc)
                            continue
                        await self._on_message(msg)
            except Exception as exc:  # pragma: no cover - network dependent
                log.warning("ws disconnected: %s", exc)
            finally:
                self._ws = None
                self._connected.clear()
                if self._on_disconnect:
                    await self._on_disconnect()
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 16.0)
