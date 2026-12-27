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
   the `[emotion]` markers and `tags.Phraser` groups the cleaned text into
   phrases for Kokoro: one per sentence, except that the first may end at a
   clause break so speech starts sooner, and an emotion change always starts a
   new one. Each `emotion` message is sent just before the audio it belongs to.
4. The first audio chunk flips state to `speaking`; PCM streams back as
   `audio_chunk` messages, faster than real time. The body queues emotion and
   state changes in line with the audio, so the face changes when the words are
   heard, and the eyes pulse with the level of what is playing.
5. `audio_done` + state `idle` close the turn.

A new PTT-down or an explicit `interrupt` cancels any in-flight turn (barge-in).

## Interruptibility

Each turn runs as a single asyncio `Task` on the brain. Cancelling it
(`Session._cancel_turn`) tears down the LLM stream and TTS generation together,
so the user can talk over Buddy without waiting for it to finish. Whisper and
Kokoro run in worker threads, which keeps the event loop free to receive the
interrupt. The body empties its speaker queue at once on PTT-down and ignores
everything until the brain answers with state `listening`, because parts of the
old reply may still be in flight. What Buddy had said so far stays in the
conversation history.

## Latency budget (target 500 ms)

| Stage | Budget |
|---|---|
| Audio capture + USB send | 30 ms |
| Whisper STT | 150 ms |
| LLM time-to-first-token | 120 ms |
| TTS first chunk | 100 ms |
| USB return + playback | 50 ms |

The design choices that protect this budget: greedy Whisper decoding, streaming
the LLM token-by-token with thinking turned off, keeping the model loaded,
speaking phrase by phrase, and USB-Ethernet instead of Bluetooth A2DP
(which alone would burn 150–250 ms).

The brain logs where each turn's time went, in milliseconds since PTT-up:
`latency from PTT-up (ms): {'stt': …, 'first_token': …, 'first_audio': …}`. These
budgets are targets; they have not been measured on the finished robot.

See `protocol.py` for the exact wire contract.
