# Changelog

All notable decisions and changes to Buddy.

## [0.1.0] — 2026-06-24

First software build of Buddy: the complete `brain/` + `body/` + `shared/`
stack, the procedural eye system, the WebSocket protocol, configs, systemd
units, docs, and a pure-logic test suite. Every model/hardware component has a
mock/fallback path so the system runs on a plain desktop today and on the real
hardware as it comes online.

### Decisions on the PRD §9 open questions

1. **VAD vs. PTT vs. wake word** — **PTT is the default.** Push-to-talk is the
   simplest path to the latency target and the cleanest privacy story (the mic
   only forwards audio between PTT-down and PTT-up). VAD is wired as an opt-in
   config (`brain/config.yaml` `listening.mode: vad`, with `vad_silence_ms`) for
   hands-free use. Wake word is deferred entirely (PRD non-goal).

2. **Voice cloning** — **Kokoro stock voice (`af_heart`) by default.** TTS sits
   behind a `stream(text) -> PCM chunks` interface (`brain/tts.py`), so cloning
   later means adding an `XttsTTS` class implementing that one method and a
   config branch — no orchestrator changes. Documented in
   `docs/swapping-models.md`.

3. **Tool use / MCP** — **Out of scope for v1, hook left in place.**
   `brain/tools/__init__.py` defines a `Tool` protocol, an empty `REGISTRY`, and
   `maybe_handle_tools()`, which the server already calls after each turn. Adding
   a skill is additive.

4. **Eye colour shifts per emotion** — **Yes, subtly.** Each state carries its
   own iris colour (warm blue default, red-orange on `angry`, dimmed on
   `sad`/`sleepy`, brighter on `surprised`/`listening`) and the renderer
   interpolates colour along with geometry over the 250 ms transition. It can be
   turned off with `body/config.yaml` `eyes.color_per_emotion: false`.

5. **Mouth / face elements beyond eyes** — **Mouth-glow strip added** (a soft
   LED-like bar below the eyes that pulses with TTS amplitude; toggle with
   `eyes.mouth_glow`). Eyebrows were left out of v1 to keep the eye geometry the
   focus; the lid-slope system already carries most brow-like expression and
   eyebrows can be layered on later.

### Added

- **shared/** — `protocol.py`: wire message builders/validators, PCM base64
  helpers, and the streaming `EmotionTagStripper` (handles tags split across
  token boundaries; passes non-emotion brackets through untouched).
- **brain/** — FastAPI WebSocket server with an interruptible STT→LLM→TTS turn
  loop; faster-whisper / Ollama / Kokoro wrappers each with a mock fallback;
  `persona.md`; tag-routing; config loader with `${ENV}` overrides; browser test
  client; systemd unit.
- **body/** — pure `eye_states.py` (10-state table, easeInOutCubic, config
  lerp); `eyes.py` Pygame renderer (blink, saccade, breathing, speaking pulse,
  mouth-glow, listening bar); `audio_io.py` (ring-buffered 16 kHz I/O + RMS);
  `ws_client.py` (reconnect/backoff); `button.py` (Jetson.GPIO PTT + keyboard
  fallback); `main.py` (asyncio + Pygame wiring); `tools/eye_test_harness.py`;
  systemd unit with boot/connection-lost UX (sleepy→neutral, sad on disconnect).
- **docs/** — architecture, hardware/BOM, USB-Ethernet networking, model
  swapping, troubleshooting.
- **tests/** — 27 tests covering the protocol, emotion-tag stripping (incl.
  split-boundary and non-emotion-bracket cases), the body tag parser, and the
  eye-state math.

### Notes / deferred

Hardware-dependent PRD acceptance items (BOM purchase, 3D-printed enclosure,
on-device <800 ms latency measurement, the 1-minute demo video) are documented
with reproduction steps in `docs/` but require the physical robot and are not
produced in this software build.
