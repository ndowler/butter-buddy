# Swapping models, voices, and personas

Every model lives behind a small factory (`build_stt`, `build_llm`, `build_tts`)
that reads `brain/config.yaml`. Swapping a component is a config change, or — for
a new backend — implementing one method.

## Swap the LLM

Edit `brain/config.yaml`:

```yaml
llm:
  backend: ollama
  model: "llama3.1:8b-instruct-q8_0"   # faster than the Qwen 3 14B default
```

Pull it first: `ollama pull llama3.1:8b-instruct-q8_0`. Any Ollama chat model
works; only the model name changes. The LLM shares 24 GB with Whisper, Kokoro and
your desktop, so stay under about 16 GB. `gemma4:12b` (8 GB) is a newer candidate
to try; it hasn't been compared with the default yet. Requests are sent with
thinking off, because a reasoning model would otherwise stay silent while it
thinks. To point at a non-Ollama OpenAI-compatible
server, add a class with an `async def stream(messages)` method that yields text
tokens and wire it into `build_llm`.

## Swap the STT model

```yaml
stt:
  backend: whisper
  model: "large-v3-turbo"   # or "distil-large-v3", "small.en", ...
  compute_type: "float16"    # "int8_float16" trades a little accuracy for speed
```

## Swap the TTS voice

```yaml
tts:
  backend: kokoro
  voice: "af_heart"   # any Kokoro voice id
  speed: 1.0
```

## Voice cloning (XTTS v2)

Kokoro is the default. To clone a specific voice, implement a `XttsTTS` class in
`brain/tts.py` exposing the same streaming interface:

```python
class XttsTTS:
    def __init__(self, speaker_wav, ...): ...
    async def stream(self, text) -> AsyncIterator[bytes]:
        # yield 16kHz mono int16 PCM chunks
```

Then add a `kokoro|xtts` branch to `build_tts`. Nothing else changes — the server
only depends on the `stream(text) -> bytes chunks` contract. (PRD §9.2)

## Change the persona

`brain/persona.md` is the single source of truth for Buddy's character and the
required emotion-tag instructions. Edit it and restart the brain (it is read at
startup; the `persona_path` config points at it). Keep the emotion-tag block —
the body's face animation depends on the tag set defined in `shared/protocol.py`
(`EMOTION_TAGS`).

## Add a tool / skill (MCP)

v1 ships no tools but leaves the hook in `brain/tools/__init__.py`. Implement a
`Tool` and append it to `REGISTRY`; `maybe_handle_tools` is already called after
each LLM turn. (PRD §9.3)
