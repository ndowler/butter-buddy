# Hardware

## Bill of materials (target <$300, excluding the PC and Jetson you own)

| Component | Recommended part | Notes |
|---|---|---|
| Display | 7" 1024×600 HDMI IPS LCD (Waveshare 7DP-CAPLCD or similar) | Single landscape panel showing both eyes — most pixel budget for expression. **Default (Option A).** |
| Mic | ReSpeaker USB 4-mic array **or** INMP441 I2S MEMS | USB is fastest to bring up; I2S is cleaner long-term. |
| Speaker | USB powered speaker **or** Adafruit 3W 4Ω + MAX98357A I2S amp | USB is simplest. |
| Button | Adafruit 30mm arcade momentary, to Jetson GPIO | Push-to-talk. |
| USB cable | USB-C ↔ USB-A/C, ≤2 m | Jetson ↔ PC tether. |
| Enclosure | 3D-printed | Remix an "AI desk companion" / "Wall-E head" model from Printables. |
| Power | Jetson 19V barrel PSU + display PSU | Per device specs. |

### Display options
- **Option A (default):** single 7" 1024×600 landscape. Chosen because the PRD
  prioritises expressiveness and this gives the most pixels.
- Option B: 2× 2.1" 480×480 round TFT (ST7701S) — literal "two eyes" form factor.
- Option C: 2× 1.28" 240×240 round (GC9A01, SPI) — cheap fallback.

The renderer is resolution-driven (`body/config.yaml` `display.width/height`), so
Option A works out of the box; B/C need a second display surface and a per-eye
blit (left as a small change in `eyes.render`).

## Wiring

- **Display** → Jetson HDMI + its own PSU.
- **USB mic / speaker** → Jetson USB ports.
- **Button** → one leg to a Jetson GPIO header pin (default BOARD pin 18), the
  other to GND. The code uses the internal pull-up and treats the pin as
  active-low, so no external resistor is needed.
- **Tether** → Jetson USB-C ↔ PC USB. See `docs/networking.md`.

## Privacy: hardware mic cut

The PRD calls for the mic to be hardware-cut when PTT is not pressed. Two
options:
- Wire the button through a small relay/MOSFET that gates the mic's power or
  data line (true hardware cut), **or**
- Rely on the software gate: `audio_io` only forwards captured PCM between
  `begin_capture()` (PTT down) and `end_capture()` (PTT up). v1 ships the
  software gate; the relay is a recommended add-on for a real privacy guarantee.

## Assembly notes

Mount the display at the front of the printed head, Jetson behind it, speaker
below the display (so the mouth-glow bar lines up with the audible source), and
the button on top or side within easy reach. Keep the tether strain-relieved.
