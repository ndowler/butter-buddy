"""Speech-to-text: faster-whisper (large-v3-turbo) with a mock fallback.

The real backend lazily imports ``faster_whisper`` so the module loads on a box
without CUDA. If the import fails (or ``backend: mock`` is configured), a
deterministic mock transcriber is used instead, which keeps the whole pipeline
exercisable in CI and on the Jetson during bring-up.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

log = logging.getLogger("buddy.stt")


class MockSTT:
    """Returns a fixed transcript. Lets the pipeline run with no model."""

    def __init__(self, canned: str = "Hello Buddy, how are you today?") -> None:
        self.canned = canned

    async def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str:
        log.info("MockSTT.transcribe(%d bytes) -> %r", len(pcm), self.canned)
        return self.canned


class WhisperSTT:
    """faster-whisper backend. Model loads once and is reused."""

    def __init__(
        self,
        model: str = "large-v3-turbo",
        device: str = "cuda",
        compute_type: str = "float16",
        language: str = "en",
    ) -> None:
        from faster_whisper import WhisperModel  # lazy: needs CUDA

        self.language = language
        self._model = WhisperModel(model, device=device, compute_type=compute_type)
        log.info("loaded faster-whisper %s on %s/%s", model, device, compute_type)

    async def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str:
        # Off the event loop, so an interrupt can land while Whisper is working.
        return await asyncio.to_thread(self._transcribe, pcm)

    def _transcribe(self, pcm: bytes) -> str:
        import numpy as np  # lazy

        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        segments, _ = self._model.transcribe(
            audio,
            language=self.language,
            beam_size=1,  # greedy: lowest latency
            vad_filter=True,
        )
        return "".join(seg.text for seg in segments).strip()


def build_stt(cfg: dict) -> object:
    """Factory honouring ``stt.backend`` with graceful degradation to mock."""
    backend = cfg.get("backend", "auto")
    if backend == "mock":
        return MockSTT(cfg.get("mock_transcript", "Hello Buddy, how are you today?"))
    try:
        return WhisperSTT(
            model=cfg.get("model", "large-v3-turbo"),
            device=cfg.get("device", "cuda"),
            compute_type=cfg.get("compute_type", "float16"),
            language=cfg.get("language", "en"),
        )
    except Exception as exc:  # pragma: no cover - depends on host
        if backend == "whisper":
            raise
        log.warning("faster-whisper unavailable (%s); using MockSTT", exc)
        return MockSTT(cfg.get("mock_transcript", "Hello Buddy, how are you today?"))
