# Buddy — local AI desk companion

Buddy is a physical desk-companion robot with a conversational AI powered by a
**100% local** LLM. It has no mobility — all of its expressiveness lives in a
high-fidelity animated face whose eyes react in real time to conversational
state and to emotion cues parsed from the LLM's output stream.

![Buddy listening with bright eyes, glancing up while thinking, and smiling with raised lower lids.](docs/expressions.svg)

*Illustrated motion study based on [Buddy’s eye states](body/eye_states.py).* Listening brightens the irises. Thinking shifts the gaze up and left. For a smile, the lower lids lift.

**[Try the browser mock](#try-it-with-no-hardware-and-no-models)** · [Test the eyes alone](#eyes-only-phase-3) · [Explore the architecture](docs/architecture.md)

## How the two halves talk

- **buddy-brain** (PC, RTX 4090): Whisper STT → local LLM → Kokoro TTS, served
  over a WebSocket.
- **buddy-body** (Jetson Orin Nano): microphone, speaker, push-to-talk button,
  and a 60 fps procedural eye renderer.
- The two are tethered over **USB-Ethernet** (<2 ms) so the latency budget
  (target 500 ms voice-to-voice) survives.

```
brain/   PC side: STT + LLM + TTS WebSocket server, persona, browser test client
body/    Jetson side: eyes (Pygame), audio I/O, PTT button, WebSocket client
shared/  the wire protocol both sides import (zero dependencies)
docs/    architecture, hardware, networking, model-swapping, troubleshooting
tests/   protocol, tag parsing, eye-state math, turn loop, playback
```

## Quick start

### Try it with no hardware and no models

The whole pipeline runs with mock backends, so you can see the conversation flow
and the eyes react in your browser before any model is downloaded:

```bash
make install-brain          # full install, includes the speech model libraries
make run-brain-mock         # mock STT + LLM + TTS, no GPU needed
# open http://localhost:8000  — hold the button (or Space) and "talk"
```

Without `make`, or to skip the large speech libraries, this is enough for the mock:

```bash
pip install fastapi "uvicorn[standard]" pyyaml
BUDDY_STT_BACKEND=mock BUDDY_LLM_BACKEND=mock BUDDY_TTS_BACKEND=mock python -m brain.server
```

Run the tests anytime:

```bash
make test
```

### Brain (PC / RTX 4090)

```bash
make install-brain                 # creates brain/.venv, installs deps
make -C brain models               # ollama pull qwen3:14b-q8_0
make -C brain run                  # serves ws://0.0.0.0:8000/ws  (+ test client at /)
```

The brain loads the LLM at startup, so expect a wait before it accepts connections.
Requires CUDA 12.x, a CUDA build of PyTorch (see `brain/requirements.txt`), and
[Ollama](https://ollama.com). Models: `large-v3-turbo` via faster-whisper (STT),
Qwen 3 14B Q8 via Ollama (LLM), Kokoro (TTS) — all swappable, see below.

### Body (Jetson Orin Nano)

```bash
make install-body                  # creates body/.venv, installs deps
make -C body gpio                  # install Jetson.GPIO (on the Jetson)
make -C body run                   # fullscreen eyes + audio + PTT
```

Set up the USB-Ethernet tether first — see **[docs/networking.md](docs/networking.md)**.

### Eyes only (Phase 3)

No brain required — verify all 10 expressions and transitions:

```bash
make demo-eyes                                   # auto-cycle every state
python body/tools/eye_test_harness.py            # interactive: 0-9 keys, or TCP
echo happy | nc 127.0.0.1 8770                   # drive it over the network
```

## How it works

The LLM is prompted (see `brain/persona.md`) to emit inline emotion tags like
`[curious]` / `[happy]`. The brain strips these out of the spoken text and sends
them to the body as discrete `emotion` messages, time-aligned to the audio, so
the face changes exactly when the matching words are spoken. Full sequence and
latency breakdown in **[docs/architecture.md](docs/architecture.md)**.

### Emotion → eye expressions

Ten states, each a target eye configuration that the renderer blends to over
250 ms with easeInOutCubic; idle blink/saccade/breathing run continuously on top.

`neutral · happy · sad · angry · thinking · curious · confused · sleepy · surprised · listening`

The full parameter table (lid slopes, pupil dilation, iris colour per mood) lives
in `body/eye_states.py` and mirrors the PRD §5 table.

## Configuration knobs

| What | Where |
|---|---|
| Models (STT/LLM/TTS backend + names) | `brain/config.yaml` |
| Persona / character | `brain/persona.md` |
| Server bind host/port | `brain/config.yaml` `server:` |
| How long the LLM stays in VRAM when idle | `brain/config.yaml` `llm.keep_alive` |
| Eye colour, mouth-glow, transition time | `body/config.yaml` `eyes:` |
| Display resolution / fullscreen | `body/config.yaml` `display:` |
| Button pin / keyboard fallback | `body/config.yaml` `button:` |
| Brain URL the body connects to | `body/config.yaml` `brain.url` |

Set `backend: mock` (or `BUDDY_*_BACKEND=mock`) on any model to run without it.
Swapping models, voices (incl. XTTS voice cloning), and personas:
**[docs/swapping-models.md](docs/swapping-models.md)**.

## Build status against the PRD phases

| Phase | What this repo delivers |
|---|---|
| 0 Bootstrap | Monorepo, README, mock-mode bring-up, test suite |
| 1 Brain | WebSocket STT→LLM→TTS server, persona, emotion-tag stripping, browser test client |
| 2 Networking | USB CDC-NCM gadget setup + static-IP guide (`docs/networking.md`) |
| 3 Eyes | All 10 states, 250 ms easeInOutCubic transitions, blink/saccade/breathing, mouth-glow, TCP+keyboard test harness |
| 4 Audio | 16 kHz ring-buffered capture/playback (`body/audio_io.py`) |
| 5 Integration | `body/main.py` wires WS + PTT + audio + tag-driven eyes |
| 6 Polish | systemd units (autostart/restart), boot UX (sleepy→neutral), connection-lost UX (sad) |

> **Note on the physical deliverables.** This repository is the complete
> software build. The hardware-dependent acceptance items from the PRD — BOM
> procurement, the 3D-printed enclosure, on-device latency measurements, and the
> demo video — require the physical robot and are documented (with repro steps)
> in `docs/` rather than produced here. The code is structured so each phase's
> acceptance test can be run on the real hardware as it comes online; every
> component also has a mock/fallback path so it runs today on a plain desktop.

## Troubleshooting

See **[docs/troubleshooting.md](docs/troubleshooting.md)**. Start with
`make run-brain-mock` to isolate plumbing from models.

## Decisions on the PRD's open questions

Recorded in **[CHANGELOG.md](CHANGELOG.md)** (§9): push-to-talk only,
Kokoro stock voice with an XTTS seam, tool-use hook only, subtle per-emotion iris
colour shifts, and a mouth-glow strip.
