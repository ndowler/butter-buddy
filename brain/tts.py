"""Text-to-speech: Kokoro streaming (default) with a mock fallback.

Exposes ``async def stream(text) -> AsyncIterator[bytes]`` yielding 16 kHz mono
int16 PCM chunks. The mock emits short silence buffers so audio plumbing,
sequencing, and the speaking-pulse animation can be tested without a TTS model.

Swapping to a voice-cloning backend (XTTS v2) means implementing this same
``stream`` interface — see docs/swapping-models.md.
"""

from __future__ import annotations

import asyncio
import logging
from typing import AsyncIterator

log = logging.getLogger("buddy.tts")

SAMPLE_RATE = 16000


class MockTTS:
    """Emits silence sized to roughly mimic speech timing (~75ms/word)."""

    def __init__(self, sample_rate: int = SAMPLE_RATE) -> None:
        self.sample_rate = sample_rate

    async def stream(self, text: str) -> AsyncIterator[bytes]:
        words = max(1, len(text.split()))
        chunk_samples = int(self.sample_rate * 0.075)
        silence = b"\x00\x00" * chunk_samples
        for _ in range(words):
            await asyncio.sleep(0.01)
            yield silence


class KokoroTTS:
    """Kokoro streaming backend. Resamples to 16 kHz mono int16 if needed."""

    def __init__(
        self,
        voice: str = "af_heart",
        lang_code: str = "a",
        speed: float = 1.0,
        sample_rate: int = SAMPLE_RATE,
    ) -> None:
        from kokoro import KPipeline  # lazy

        self.voice = voice
        self.speed = speed
        self.sample_rate = sample_rate
        self._pipeline = KPipeline(lang_code=lang_code)
        log.info("Kokoro TTS voice=%s speed=%.2f", voice, speed)

    async def stream(self, text: str) -> AsyncIterator[bytes]:
        import numpy as np  # lazy

        # Kokoro yields float32 @ 24kHz. Each step is synchronous inference, so it
        # runs off the event loop: an interrupt has to be able to land meanwhile.
        chunks = self._pipeline(text, voice=self.voice, speed=self.speed)
        while (chunk := await asyncio.to_thread(next, chunks, None)) is not None:
            _, _, audio = chunk
            arr = np.asarray(audio, dtype=np.float32)
            if self.sample_rate != 24000:
                arr = _resample(arr, 24000, self.sample_rate)
            pcm = np.clip(arr * 32767.0, -32768, 32767).astype(np.int16)
            yield pcm.tobytes()


def _resample(arr, src_hz: int, dst_hz: int):
    import numpy as np

    if src_hz == dst_hz:
        return arr
    n_dst = int(round(len(arr) * dst_hz / src_hz))
    x_src = np.linspace(0.0, 1.0, num=len(arr), endpoint=False)
    x_dst = np.linspace(0.0, 1.0, num=n_dst, endpoint=False)
    return np.interp(x_dst, x_src, arr).astype(np.float32)


def build_tts(cfg: dict) -> object:
    backend = cfg.get("backend", "auto")
    if backend == "mock":
        return MockTTS(cfg.get("sample_rate", SAMPLE_RATE))
    try:
        return KokoroTTS(
            voice=cfg.get("voice", "af_heart"),
            lang_code=cfg.get("lang_code", "a"),
            speed=cfg.get("speed", 1.0),
            sample_rate=cfg.get("sample_rate", SAMPLE_RATE),
        )
    except Exception as exc:  # pragma: no cover - depends on host
        if backend == "kokoro":
            raise
        log.warning("Kokoro unavailable (%s); using MockTTS", exc)
        return MockTTS(cfg.get("sample_rate", SAMPLE_RATE))
