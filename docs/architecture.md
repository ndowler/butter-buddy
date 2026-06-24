# Architecture

Buddy is split across two machines connected by a USB-Ethernet tether:

- **buddy-brain** runs on the desktop PC (RTX 4090). It does all the heavy
  inference: speech-to-text, the LLM, and text-to-speech. It is a FastAPI
  WebSocket server.
- **buddy-body** runs on the Jetson Orin Nano inside the robot. It owns the
  hardware: microphone, speaker, push-to-talk button, and the animated-eye
  display. It is a single asyncio + Pygame process.

```
        PC (4090) — buddy-brain                 Jetson — buddy-body
   ┌──────────────────────────────┐        ┌──────────────────────────────┐
   │ Whisper ─► LLM ─► Kokoro TTS  │  USB   │ audio_io   eyes (Pygame)     │
   │      │       │        │       │  eth   │   ▲           ▲              │
   │  FastAPI WebSocket server  ◄──┼────────┼─► ws_client ──┘ tag/state    │
   └──────────────────────────────┘  ws://  │   button (PTT)               │
                                            └──────────────────────────────┘
```

## Why this split

The 4090 has the VRAM and throughput for low-latency local inference; the Jetson
is just enough to render a 60 fps face and move audio. Putting the models on the
PC and the I/O on the robot keeps each side doing what it is good at, and the
USB-Ethernet link (<2 ms RTT) is fast enough that the split costs almost nothing
against the latency budget.

## The turn lifecycle

1. User holds the PTT button → body sends `{"type":"ptt","state":"down"}` and
   streams mic PCM as `audio_chunk` messages. Brain sets state `listening`; the
   eyes switch to the `listening` expression with an audio-level bar.
2. User releases → body sends `ptt up`. Brain runs Whisper on the buffered
   audio, sets state `thinking`.
3. Brain streams the LLM response. As tokens arrive, `tags.TagRouter` pulls out
   `[emotion]` markers and forwards them as `emotion` messages (applied to the
   face immediately), while the cleaned text goes to Kokoro.
4. The first audio chunk flips state to `speaking`; PCM streams back as
   `audio_chunk` messages and the eyes pulse with the audio RMS.
5. `audio_done` + state `idle` close the turn.

A new PTT-down or an explicit `interrupt` cancels any in-flight turn (barge-in).

## Interruptibility

Each turn runs as a single asyncio `Task` on the brain. Cancelling it
(`Session._cancel_turn`) tears down the LLM stream and TTS generation together,
so the user can talk over Buddy without waiting for it to finish.

## Latency budget (target 500 ms)

| Stage | Budget |
|---|---|
| Audio capture + USB send | 30 ms |
| VAD / endpointing | 50 ms |
| Whisper STT | 150 ms |
| LLM time-to-first-token | 120 ms |
| TTS first chunk | 100 ms |
| USB return + playback | 50 ms |

The design choices that protect this budget: greedy Whisper decoding, streaming
the LLM token-by-token, streaming TTS phrase-by-phrase (first audio leaves before
the full sentence is generated), and USB-Ethernet instead of Bluetooth A2DP
(which alone would burn 150–250 ms).

See `protocol.py` for the exact wire contract.
