# Milestone 9.1 — Push-to-Talk Voice Input

## Architecture as found before implementation

The repository already has a separate Python voice client in `voice/voice_client.py`. It captures mono audio through `voice/mic.py`, applies local VAD and Whisper transcription, then sends recognized text over the existing `/ws` conversation socket. The WebSocket API passes that text through `KuroEngine`, which owns the LLM turn, inline server-side TTS, session history, and mood events. The voice client currently uses a hard-coded Space key, and falls back to Enter start/stop when `pynput` is missing. It has no interaction-state model, selected microphone, or recording limit. Microphone and listener errors are not consistently surfaced.

The browser microphone path is separate and is not the target of this milestone. Audio output remains in the API process: GPT-SoVITS/F5-TTS and the selected output device are controlled by the existing TTS configuration. This client will not duplicate synthesis or edit character/provider configuration. The API module constructs a global engine at import time, so real backend startup is not used in service-free tests.

## Implementation plan and behavior

1. Make microphone recording robust to unavailable optional audio dependencies, startup failure, and stream cleanup; keep capture fixed at Whisper-compatible 16 kHz, mono, float32.
2. Make push-to-talk key and microphone selection configurable, bound recording duration, and provide clear error/empty-audio handling. Preserve Enter fallback when global keyboard hooks are unavailable.
3. Give the client explicit Idle, Listening, Transcribing, Thinking, Speaking, and Error states. Keep Whisper local; submit only recognized text over the current WebSocket session.
4. Add additive server speech lifecycle events so the voice client can reflect server-side TTS without changing the existing text or done payloads. Keep existing mood/avatar event flow intact.
5. Add fake-backed tests and document setup, commands, limits, and hardware/service acceptance steps.

## Setup and use

Install the project's runtime requirements (`python -m pip install -r requirements.txt`), start the API with `python -m server.kuro_api` (loopback bind by default), then in another terminal run `python -m voice.voice_client --host localhost --port 8765`. Pynput provides key-down/key-up push-to-talk; hold the configured key and release it to transcribe. If pynput is unavailable, the client retains its Enter-to-start / Enter-to-stop CLI fallback. The `--list-devices` option prints available audio devices. Use `--mic-device` with a device index or exact device name, `--ptt-key` to choose a supported key, and `--max-recording-seconds` to set the capture ceiling. The sample rate and channel count remain 16000 Hz and mono to match Whisper input expectations.

For the API launched via `bot_main.py`, the existing `--voice` option will expose the same client options. Do not start a second API process for voice: the client connects to the already-running API.

TTS output is generated and played in the API process. Select its output device through the existing TTS backend configuration (`configs/sovits_config.yaml` where applicable); this milestone does not add a separate client-side output device selector or change protected configuration.

## Interaction lifecycle

The client moves through Idle → Listening (key down) → Transcribing (key release) → Thinking (transcript submitted) → Speaking (server speech-start event) → Thinking (speech-end event) → Idle (done). Capture, VAD, ASR, and transport failures are reported as Error; a subsequent interaction returns to normal. Empty audio or no detected speech does not submit a message. The client retains the existing session ID between turns.

## Validation and known limits

The automated checks use fake microphone streams, keyboard events, VAD, ASR, and WebSocket frames. Fake engine tests verify server speech lifecycle notifications on TTS success and failure. Run the focused tests with `python -m pytest -q tests/test_voice_client.py tests/test_session_summaries.py` and the service-free suite with `python -m pytest tests/ -x -q --ignore=tests/test_gpu.py --ignore=tests/test_llm.py --ignore=tests/testConnection.py`.

### Current automated and manual verification

- Focused validation (`.venv\Scripts\python.exe -m pytest tests/test_character_profiles.py tests/test_voice_client.py tests/test_session_summaries.py -q`): **109 passed**. This includes the fake-backed PTT/client and engine speech-lifecycle tests.
- Service-free suite (`.venv\Scripts\python.exe -m pytest tests/ -x -q --ignore=tests/test_gpu.py --ignore=tests/test_llm.py --ignore=tests/testConnection.py`): **309 passed, 5 skipped, 2 warnings**.
- Final failures: **none**. The first collection attempts exposed missing packages in `.venv`; the required test/runtime dependencies were subsequently installed there, and the final runs above passed.
- The five skips are three placeholders in `tests/test_full_pipeline.py` and two placeholders in `tests/test_tts.py`.
- The two warnings are existing FastAPI `on_event` deprecations during `tests/test_websocket_memory_command.py`.
- The later manual voice smoke check, recorded in [Milestone 9.2A](MILESTONE_9_2A_VOICE_SETUP.md), succeeded for a five-second microphone capture, Whisper Tiny CPU transcription (15 seconds), Silero VAD loading, positive speech detection, and three detected speech segments. Transcript content and device-identifying details are omitted.
- Physical PTT key interaction and the live voice-client conversation through Kuro API/Ollama remain unverified. API startup and a live conversation were not attempted. The protected runtime configuration was not read.
- `python -m voice.voice_client --help` succeeded and shows the new CLI options. No live LLM request/response, TTS playback, database login, or avatar authentication was attempted.

### Demonstrated and unverified capabilities

Demonstrated by tests: configured key-down starts one recording despite key repeat; only matching key-up stops it; duration validation; audio stream cleanup and startup failure recovery; empty/invalid audio handling; VAD/ASR errors; transcript submission with the existing session ID; speech lifecycle state transitions; TTS start/end/error callbacks; and transcript-free ASR log output. The tests use fakes and do not touch stored personal memory.

Still unverified: physical PTT key-down/key-up behavior and global keyboard permissions; device identity/selection for the successful sample; a voice turn against the live API/Ollama; visible frontend interaction; live TTS synthesis/playback; MySQL authentication or persistence; and VTube Studio authentication or avatar expression.

The manual smoke check verifies one microphone capture, one Whisper Tiny CPU transcription, and VAD detection/segmentation as recorded in 9.2A. It does not verify repeated PTT use, global keyboard hook permissions, general ASR accuracy/latency, a live API/Ollama turn, TTS output, or VTube Studio behavior. No microphone recording is persisted by the client; only the recognized text is sent through the existing chat API, where normal conversation storage and memory behavior applies.

### Current blockers to the first voice demonstration

1. Physical push-to-talk interaction has not yet been verified.
2. A live Ollama-backed Kuro API conversation has not yet been run, so transcript delivery through the engine and a returned response remain unverified.
3. Live TTS playback and the selected host audio device remain unverified.
4. VTube Studio authentication and avatar reaction remain unverified.
5. MySQL authentication and persistence remain unverified; the application may support a nonpersistent mode.
6. There is no physical acceptance run. The fake tests do not establish device permissions, real recording quality, ASR accuracy, response latency, or playback.

The smallest next milestone is **Milestone 9.2 — Local voice smoke acceptance**: test physical push-to-talk, then—when the operator intentionally makes Ollama and Kuro API available—verify a transcript reaches the engine and a reply returns to the voice client. Treat TTS playback, database persistence, and VTube Studio reaction as separate integration checks. Record environment-specific gaps; do not claim live conversation acceptance before the end-to-end voice turn succeeds.
