# Troubleshooting

## Nothing happens when I run the brain
- Run with mock backends to isolate the pipeline from the models:
  `make run-brain-mock`, then open `http://localhost:8000`. If the browser eyes
  react and you hear (silent) audio timing, the plumbing is fine and the issue
  is a model backend.
- Check `BUDDY_*_BACKEND` env vars aren't forcing `mock` unintentionally.

## LLM emits no emotion tags
- Confirm `brain/persona.md` is the loaded persona (`persona_path` in config).
- Smaller/quantised models sometimes forget the tag rule. The stripper tolerates
  this (it just won't change expression); nudge with a stronger instruction or a
  one-shot example, or switch to the Qwen 3 14B default which follows it well.

## Tags appear in the spoken audio
- The brain strips tags before TTS via `tags.TagRouter`. If you hear them, you
  are likely sending raw LLM text to TTS somewhere custom — route it through the
  `TagRouter` (see `brain/server.py`).

## Ping to the Jetson fails / high latency
- See `docs/networking.md`. Verify both static IPs, that the gadget interface is
  up on both ends, and that no firewall blocks the `192.168.55.0/24` subnet.

## Eyes don't open / Pygame can't find a display (Jetson)
- Under systemd there is no X session by default. Set the SDL video driver in
  `body/systemd/buddy-body.service`:
  - Framebuffer/DRM kiosk: `SDL_VIDEODRIVER=kmsdrm`
  - X session: `DISPLAY=:0` and run the unit in the graphical target.
- Test interactively first: `python body/tools/eye_test_harness.py` (windowed).

## No audio on the Jetson
- `python3 -c "import sounddevice; print(sounddevice.query_devices())"` to list
  devices; set the default input/output or pick the USB device.
- If PortAudio is missing the body falls back to `NullAudio` (eyes still run).
  Install with `sudo apt install libportaudio2`.

## GPIO button does nothing
- `Jetson.GPIO` must be installed (`make -C body gpio`) and the user in the
  `gpio` group. Check the pin number matches `body/config.yaml` (BOARD numbering)
  and that the button bridges the pin to GND.
- On a desktop the build falls back to keyboard PTT: hold **Space**.

## High voice-to-voice latency
- Read the `latency from PTT-up (ms)` line the brain logs for each turn: it shows
  whether STT, the LLM or TTS is the slow stage.
- `ollama ps` should show the model 100% on the GPU. If it is split with the CPU,
  pick a smaller one.
- Use greedy Whisper (`beam_size=1`, already set) and a quantised LLM.
- Keep the link on USB-Ethernet, not Bluetooth.

## Logs
Both services log JSON lines to the journal: `journalctl -u buddy-brain -f` /
`journalctl -u buddy-body -f`.
