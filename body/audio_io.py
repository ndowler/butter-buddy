"""Audio capture + playback on the Jetson (sounddevice), 16 kHz mono int16.

Capture is pushed to a callback while PTT is held; playback queues PCM chunks
arriving from the brain, interleaved with callbacks (:meth:`AudioIO.mark`) so the
face changes when the words are heard rather than when they arrive.
``sounddevice`` is imported lazily so this module loads on a box without
PortAudio (CI / desktop dev), where :class:`NullAudio` provides a no-op stand-in.
"""

from __future__ import annotations

import logging
import queue
import threading
from typing import Callable, Optional

log = logging.getLogger("buddy.audio")

SAMPLE_RATE = 16000
BLOCK = 1024  # frames per callback (~64ms at 16kHz)


def rms_level(pcm: bytes) -> float:
    """Normalised RMS (0..1) of int16 PCM, for the speaking pulse / level bar."""
    import numpy as np

    if not pcm:
        return 0.0
    a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if a.size == 0:
        return 0.0
    return float(min(1.0, (a * a).mean() ** 0.5 * 3.0))


class AudioIO:
    def __init__(self, sample_rate: int = SAMPLE_RATE) -> None:
        self.sample_rate = sample_rate
        self._sd = None
        self._in_stream = None
        self._out_stream = None
        self._play_q: "queue.Queue[bytes | Callable[[], None]]" = queue.Queue()
        self._tail = b""  # audio dequeued but not yet played
        self._play_lock = threading.Lock()  # so a flush can't race the callback
        self._on_level: Optional[Callable[[float], None]] = None
        self._on_capture: Optional[Callable[[bytes], None]] = None
        self._capturing = False

    def start(self) -> None:
        import sounddevice as sd  # lazy

        self._sd = sd
        # Speaker first: Buddy can still talk if there is no microphone.
        out = sd.RawOutputStream(
            samplerate=self.sample_rate, channels=1, dtype="int16",
            blocksize=BLOCK, callback=self._play_cb,
        )
        out.start()
        self._out_stream = out
        self._in_stream = sd.RawInputStream(
            samplerate=self.sample_rate, channels=1, dtype="int16",
            blocksize=BLOCK, callback=self._capture_cb,
        )
        self._in_stream.start()
        log.info("audio started @ %d Hz", self.sample_rate)

    def _capture_cb(self, indata, frames, time_info, status) -> None:  # pragma: no cover
        if status:
            log.debug("capture status: %s", status)
        if self._capturing and self._on_capture:
            self._on_capture(bytes(indata))

    def _play_cb(self, outdata, frames, time_info, status) -> None:
        need = len(outdata)
        with self._play_lock:
            buf = self._tail
            while len(buf) < need:
                try:
                    item = self._play_q.get_nowait()
                except queue.Empty:
                    break
                if callable(item):
                    item()
                else:
                    buf += item
            block, self._tail = buf[:need], buf[need:]
        outdata[:] = block.ljust(need, b"\x00")  # underrun -> silence
        if self._on_level and not self._capturing:  # the mic owns the level while held
            self._on_level(rms_level(block))

    # --- control ------------------------------------------------------------
    def on_capture(self, cb: Callable[[bytes], None]) -> None:
        self._on_capture = cb

    def on_level(self, cb: Callable[[float], None]) -> None:
        """``cb`` gets the level of each block as it plays (0 when silent)."""
        self._on_level = cb

    def begin_capture(self) -> None:
        self._capturing = True

    def end_capture(self) -> None:
        self._capturing = False

    def play(self, pcm: bytes) -> None:
        if self._out_stream:
            self._play_q.put(pcm)

    def mark(self, cb: Callable[[], None]) -> None:
        """Run ``cb`` once everything queued so far has been played."""
        if self._out_stream:
            self._play_q.put(cb)
        else:
            cb()

    def flush_playback(self) -> None:
        with self._play_lock:
            self._tail = b""
            try:
                while True:
                    self._play_q.get_nowait()
            except queue.Empty:
                pass

    def stop(self) -> None:
        for s in (self._in_stream, self._out_stream):
            if s:
                s.stop()
                s.close()


class NullAudio(AudioIO):
    """No-op audio for hosts without PortAudio. Lets main.py run headless."""

    def start(self) -> None:
        log.warning("NullAudio: no PortAudio; capture/playback disabled")

    def play(self, pcm: bytes) -> None:
        pass

    def stop(self) -> None:
        pass


def build_audio(sample_rate: int = SAMPLE_RATE) -> AudioIO:
    try:
        import sounddevice  # noqa: F401
        return AudioIO(sample_rate)
    except Exception as exc:  # pragma: no cover - depends on host
        log.warning("sounddevice unavailable (%s); using NullAudio", exc)
        return NullAudio(sample_rate)
