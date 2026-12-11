# Milestone 9.2 — Local Listening Environment Readiness

**Audit date:** 2026-12-09
**Worktree:** `kuro/test-readiness` (contains pre-existing uncommitted changes)
**Scope:** Read-only code, dependency, documentation, and environment inspection. This report is the only file created for this audit.

## Executive status

The repository has a usable *designed path* for local push-to-talk input: a Python client captures mono 16 kHz float32 audio, runs local VAD and OpenAI Whisper, and sends the recognized text over the existing WebSocket as a normal chat message. The API routes that message into `KuroEngine`. Fake-backed tests cover parts of this path.

**At the time of this initial 2026-12-09 audit**, the development environment was **not ready to run that path**: `sounddevice`, `pynput`, `openai-whisper`, PyTorch, and `websockets` were absent; no usable audio endpoints were visible to the environment query; and Ollama and the Kuro API were not listening on their usual loopback ports. This is a dated snapshot, not the latest voice-environment status. Subsequent setup and manual smoke-check results are recorded in [Milestone 9.2A — Voice Environment Setup](MILESTONE_9_2A_VOICE_SETUP.md) and summarized below.

One product-path distinction matters: the separate voice client prints the answer in its own terminal. It does not publish the turn to the browser UI. The browser has a space-to-record control, but its source explicitly says the recorded audio is not wired to ASR. Thus the local client can eventually demonstrate “speak → local transcript → Kuro reply in the voice terminal”; “reply displayed in the existing browser interface” is not currently established by the code.

## Current implementation findings

### Verified in repository source

- `voice/voice_client.py` defaults to the `space` key. When `pynput` is available, a key-down starts capture and the matching key-up stops it. `--ptt-key`, `--mic-device`, `--max-recording-seconds`, and `--model` are accepted by the standalone client. Without `pynput`, it falls back to terminal Enter-to-start/Enter-to-stop.
- `voice/mic.py` opens `sounddevice.InputStream` at **16,000 Hz, mono, float32**. The client can pass a numeric device index or device-name string; absent an explicit selection it passes `None` and relies on the PortAudio default input device. `--list-devices` calls `sounddevice.query_devices()`.
- `voice/vad.py` tries Silero VAD. If importing Silero fails, it uses an RMS energy threshold (`0.02`); this fallback is not noise classification and can treat loud background noise as speech.
- The standalone client uses `voice.asr.WhisperTranscriber`, which imports the `whisper` package and calls `whisper.load_model`. Its default is **OpenAI Whisper `base`**, English transcription, with CLI overrides for the model. `configs/asr_config.yaml` is present and its safe ASR fields specify server-side ASR `base`, device `null` (automatic), English, 16 kHz, mono. The separate voice client does **not** load that file; its independent default happens also to be `base`. The protected `configs/bot_config.yaml` was not read. No configured Ollama model identity is reported here.
- `WhisperTranscriber` passes `device=None` by default. Upstream OpenAI Whisper chooses `cuda` when `torch.cuda.is_available()` is true and otherwise chooses `cpu`; there is no Kuro-specific ROCm selection logic. Its default model cache is `~/.cache/whisper`, or `$XDG_CACHE_HOME/whisper` if `XDG_CACHE_HOME` is set. The model is normally downloaded on first load. This path was established from upstream Whisper source, not from an installed local copy. [OpenAI Whisper loader](https://github.com/openai/whisper/blob/main/whisper/__init__.py)
- The local client sends `{type: "message", data: transcript, session_id: ...}`. `server/kuro_api.py` passes that text through `KuroEngine.process_message`, then returns sentence chunks and a final `done` result to that client connection. The client displays the returned answer using terminal output. There is no broadcast from that conversation socket to the independent browser chat socket.
- `web/app.js` has its own WebSocket text-chat path and browser `getUserMedia`/`MediaRecorder` code. On release, it currently displays “Voice processing not yet wired to ASR” instead of sending the recorded audio.
- `KuroEngine` can fall back to nonpersistent storage when MySQL initialization fails, while its LLM still needs the configured provider. In normal mode it also initializes TTS according to protected runtime settings and may call TTS inline; this audit did not inspect those settings. TTS/VTube Studio are not acceptance dependencies for speech recognition, but existing server configuration may still influence engine startup/turn latency.

### Existing tests inspected; not run in this audit

- `tests/test_voice_client.py` uses fake microphone, keyboard, VAD, ASR, and WebSocket objects. It covers key-down/up handling, recording errors and cleanup, empty/invalid audio, ASR errors, transcript queuing with a session ID, and response-state handling. It does not test a physical device, real key hooks, real Whisper, or a live WebSocket turn.
- `tests/test_asr.py` covers the **server-side** ASR helper using mocks, including default values, empty audio, float32 decoding, and delegated calls. It does not load a Whisper model or measure recognition accuracy.
- `tests/test_websocket_memory_command.py` and `tests/test_api_routes.py` cover selected API behavior with fakes; they do not prove a live audio-to-engine interaction.
- `tests/test_tts.py` and `tests/test_full_pipeline.py` are explicitly skipped placeholders. TTS and avatar presentation are outside this milestone’s acceptance.
- No test commands were run because this request was a read-only readiness audit; no hardware/service acceptance check was attempted.

## Dependency and machine readiness

The repository declares the following relevant packages in `requirements.txt`:

| Purpose | Declared package(s) | Present in inspected Python 3.11.9 environment? |
|---|---|---|
| Audio capture / array handling | `sounddevice`, `numpy` | `sounddevice`: **no**; `numpy`: **yes** |
| Local ASR | `openai-whisper` (depends on PyTorch `torch`) | `whisper`: **no**; `torch`: **no** |
| VAD | `silero-vad` | `silero_vad`: **no**; code has an RMS fallback |
| Global PTT key events | `pynput` | **no**; terminal fallback exists |
| Voice WebSocket client | `websockets` | **no** |
| API / frontend server | `fastapi`, `uvicorn[standard]` | both importable |
| LLM client | `openai`, `requests` | `openai` importable; local Ollama still unavailable |

These are Python import checks only; versions and runtime functionality were not tested. `requirements-test.txt` is intentionally minimal and does **not** install the voice runtime stack. `requirements.txt` declares `openai-whisper` but does not list `torch` separately; upstream Whisper declares it as an install dependency. [OpenAI Whisper package dependencies](https://github.com/openai/whisper/blob/main/pyproject.toml)

### Microphone and OS visibility

- `sounddevice` is absent, so Kuro's own `query_devices()` microphone enumeration cannot run in this Python environment and microphone selection cannot be tested.
- A read-only Windows PnP query returned **zero OK AudioEndpoint devices**, including zero endpoints whose labels contained “microphone” or “mic”. This is what the current execution environment exposed; it does not prove that the physical host has no microphone.
- The Python process reports 64-bit AMD64 and Windows version `10.0.26300`. The Windows CIM query for the OS product name and display adapter was unavailable. The user-specified RX 9060 XT was therefore **not independently identified by this audit**.

### Whisper model and acceleration

- **Current client default:** OpenAI Whisper `base`, multilingual model, `language="en"`; `--model` can select tiny/base/small/medium/large. The first call lazily loads the model and may download weights. The CLI currently has no language flag.
- **Download location:** upstream default `~/.cache/whisper`, unless `XDG_CACHE_HOME` is set. No model cache was inspected, and the model is not currently installed through this environment.
- **Backend choice:** PyTorch CPU or CUDA-style device auto-selection as described above. No `torch` installation exists here, so `torch.cuda.is_available()` and the actual backend cannot be checked. The project’s `tests/test_gpu.py` is a CUDA-availability check, not evidence that AMD acceleration works for this client.
- **RX 9060 XT compatibility:** AMD's Windows support table lists RX 9060 XT and a production-supported PyTorch/ROCm combination of **PyTorch 2.8, ROCm 6.4.4 components, Python 3.12, Windows 11**. AMD also notes the full ROCm stack is not supported on Windows. The current environment reports Python 3.11.9, which does not match that listed PyTorch-on-Windows combination. This establishes that an AMD-supported framework/hardware pairing exists; it does **not** establish Kuro + OpenAI Whisper works on this machine or that the GPU/driver is actually available to the process. A separate compatible Python 3.12 environment and AMD's prescribed PyTorch package would need validation. [AMD Windows support matrix](https://rocm.docs.amd.com/projects/radeon-ryzen/en/docs-7.1/docs/compatibility/compatibilityrad/windows/windows_compatibility.html)
- Upstream Whisper lists about **1 GB VRAM** for `tiny` and `base`, with larger models requiring more; those are approximate GPU figures and do not specify CPU RAM or guarantee latency. [OpenAI Whisper model table](https://github.com/openai/whisper#available-models-and-languages)
- **CPU baseline:** the repository specifies no minimum CPU, RAM, or timing target. A practical first trial is the existing Python 3.11 x64 environment with CPU PyTorch, `--model tiny` (or `base` if latency is acceptable), 16 kHz mono input, and at least 8 GB system RAM as a planning recommendation, not a verified requirement. Ollama runs in the same machine and can dominate total RAM/VRAM needs depending on its locally configured model. Measure before sizing or claiming real-time performance.

## Initial environment preparation guidance (not performed during the 2026-12-09 audit)

1. Use a project-local virtual environment and install declared runtime dependencies. The following is a suggested preparation sequence; it has **not** been executed:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

   At the time of the 2026-12-09 audit, this suggested sequence had not been executed; the later setup is recorded in the 9.2A report. `py -3.11` may need to be replaced with the Python launcher/path available on the target machine. This provides a CPU-first baseline unless a specifically supported AMD PyTorch build is installed. It can download sizable packages and the Whisper model on first transcription. Do not layer a generic torch wheel over an AMD ROCm build without checking AMD's current install instructions.

2. Verify imports without printing configuration or user data:

   ```powershell
   python -c "import numpy, sounddevice, whisper, torch, websockets; print('imports ok'); print('torch', torch.__version__); print('accelerator available', torch.cuda.is_available())"
   python -c "import sounddevice; print(sounddevice.query_devices())"
   ```

   The device query prints endpoint names to the local terminal. Keep that output local if it contains personally identifying device labels.

3. Decide CPU vs AMD GPU explicitly. For CPU baseline, start with `tiny` and record latency. For the RX 9060 XT, first confirm Windows 11, driver, supported AMD PyTorch wheel, Python/PyTorch/ROCm versions, and `torch.cuda.is_available()` in a disposable Python 3.12 environment. Then run one transcription and verify the backend/device and resource use. This audit did not change environments or install any package.

4. Compare the desired local model privately against `ollama list`; this report does not name or read the configured model. No credentials or protected configuration need to be copied into commands or logs.

## Safe startup procedure (not performed)

This application uses local loopback services. The ports below are defaults observed in code/docs. Ollama model selection must be checked locally against the protected runtime setting; its configured identity is intentionally omitted here.

1. **Prepare the Python environment** as above. Ensure Windows microphone privacy permissions allow desktop applications, and use the audio-device listing to choose a device index if the default is wrong.
2. **Ollama:** start the existing Ollama desktop/service. If the CLI service is not already running, open a terminal and run `ollama serve`. In another terminal, `ollama list` checks installed local models; if the locally configured model is absent, obtain it intentionally with `ollama pull <model-name>`. Default API port: **11434**. Do not paste the local model list or protected configuration into public logs.
3. **Kuro API:** after confirming local configuration and the selected model, run:

   ```powershell
   python -m server.kuro_api
   ```

   Default listener: **127.0.0.1:8765**; WebSocket: `ws://127.0.0.1:8765/ws`; health route: `/health`. The API constructs `KuroEngine` at import/startup and reads local runtime settings. This audit did not run it. Do not use a wildcard/LAN bind; follow [Development startup guidance](DEVELOPMENT.md#running-locally).

4. **Existing frontend:** the Kuro API also serves `web/index.html` and static files. Open `http://127.0.0.1:8765/` after the API is healthy. There is no separate frontend development server required by the inspected route registration. Text sent in the browser uses its own WebSocket connection.
5. **Push-to-talk client:** in another terminal, from the repository root:

   ```powershell
   python -m voice.voice_client --host 127.0.0.1 --port 8765 --model tiny --ptt-key space
   ```

   To list devices, run `python -m voice.voice_client --list-devices`; choose one with `--mic-device <index>` or `--mic-device "<device name>"`. Hold the configured key to record and release to transcribe. The requested capture format is fixed at 16 kHz mono float32. If `pynput` cannot install or receive keyboard hooks, the client uses terminal Enter-to-start/stop instead. The voice client's reply appears in that terminal.

**Required for speech turn:** Ollama with the selected model, Kuro API, voice Python dependencies, and a working microphone. **Not required by this milestone's acceptance:** MySQL (source supports nonpersistent fallback), TTS playback, or VTube Studio. TTS may nevertheless initialize or run if enabled in local protected settings; no setting was inspected or changed. Browser response display from the separate voice-client turn is currently not implemented.

Common blockers include missing PortAudio/device support for `sounddevice`, Windows microphone privacy permissions, a mismatched model or unreachable Ollama, first-run Whisper model download/network/cache space, missing `pynput` global-hook permissions, unsupported 16 kHz device format, and the absence of `websockets` in the active interpreter. A successful process start alone does not prove the LLM turn or transcript path.

## Acceptance test procedure

Run only after environment preparation and local services are deliberately started by the operator. Use synthetic, nonpersonal reference phrases. Keep raw audio and transcript logs private. Capture the following data in a local worksheet, not in a public log.

| Test | Procedure | Record / pass criterion |
|---|---|---|
| Microphone detection | Run `--list-devices`; identify input-capable devices and compare the selected/default one with Windows sound settings. | Device visible, input channels and supported rate recorded; no exception on open. |
| Microphone selection | Run once with default and once with a chosen index/name using `--mic-device`. Speak a short phrase in each. | Correct device captures; selected ID/name recorded locally; no silent or wrong-source capture. |
| PTT down/up | Hold Space for 3–5 seconds, speak, release. Repeat at least five times. | One capture per press/release pair; starts on key-down and ends on key-up; no duplicate ASR submission. Record capture duration. |
| Empty recording | Press/release without speaking, three times. | “No audio”/“No speech” path; zero transcripts submitted and zero Kuro turns. |
| Background noise | Test quiet room, then a consistent fan/noise source with no speech, ten trials each. | False speech/transcript count per 10; the RMS fallback is expected to be sensitive to loud noise. Record selected VAD path. |
| Normal speech / accuracy | Prepare 10 short synthetic phrases (roughly 5–12 words each) with exact reference text. Speak naturally at normal distance, one phrase per turn. | Exact-match count plus word error rate: `(substitutions + deletions + insertions) / reference words × 100%`. Do not treat a small sample as general ASR accuracy. Record model/language, mic, distance, and room. |
| Latency | For each phrase, timestamp key-up and first complete transcript; separately record final Kuro `done` response. Separate the first cold model load/download from warm turns. | ASR latency and end-to-end response latency per turn; report median and p95 for warm turns. Include cold-start duration separately. |
| Consecutive interactions | Complete 10 turns in one client session, checking each output before the next. | 10/10 transcripts appear once, no stale/duplicated audio, same session continues, and one response is received for each submitted transcript. |
| WebSocket failures | With the API stopped, attempt client startup; then during a separate local test, stop the API after connection. | Record whether connection failure is clearly reported and whether the client returns to an actionable state. Current startup connection exceptions may propagate before the voice-state handler; this is a known area to observe. |
| Transcript reaches engine | Use a harmless synthetic phrase. Confirm the voice client queues/sends the message and the API returns `chunk`/`done`; if needed, correlate only a timestamp/session prefix, not transcript content. | Exactly one expected turn reaches `KuroEngine` and returns a response. Avoid enabling verbose logs containing prompt or transcript text. |
| Response display | Compare the voice-client terminal with the browser UI. | Current source is expected to print the voice response in the terminal only. Browser display of this separate client's turn is a **known unmet integration criterion**, not a pass. Typed browser chat can be checked separately. |

Record model and package versions, backend reported by PyTorch, selected microphone ID (keep personal device names private), model warm/cold state, transcript reference and hypothesis in the private worksheet, WER, latency samples, false-positive counts, and any errors. Delete the worksheet/audio when no longer needed according to the user's retention preference.

## Initial environment snapshot (2026-12-09)

| Check | Result | Evidence / boundary |
|---|---|---|
| Python | Available | Python 3.11.9, 64-bit AMD64. |
| Required ASR/audio/keyboard/client modules | Not ready | `sounddevice`, `whisper`, `torch`, `pynput`, `silero_vad`, and `websockets` imports are unavailable. `numpy`, FastAPI, Uvicorn, and OpenAI client imports are available. Versions were not queried. |
| Microphone enumeration/selection | Unavailable here | `sounddevice` missing; Windows PnP view exposed zero OK audio endpoints. Physical host microphone presence is not established. |
| Ollama | Unavailable at default loopback | TCP `127.0.0.1:11434` was unreachable. Model list and protected selected model were not checked. |
| Kuro API / frontend | API unavailable; frontend files present | TCP `127.0.0.1:8765` was unreachable. `web/index.html` exists. API/frontend was not started or browser-tested. |
| MySQL | Unavailable at default loopback | TCP `127.0.0.1:3306` was unreachable. No credentials/config/data were read. MySQL is not necessary to attempt a nonpersistent conversational turn if the engine's fallback initializes successfully. |
| Tests | Not run | Read-only audit; source and test modules were inspected only. |
| RX 9060 XT / ASR accelerator | Unverified locally | Windows CIM could not expose display adapter details; PyTorch is absent. Official AMD compatibility notes are summarized above, but this code/environment combination has not been exercised. |

## Subsequent manual checks (2026-12-11)

The following follow-up results were manually reported after the initial readiness audit and environment setup. They are not automated pytest results:

- A five-second microphone capture succeeded.
- Whisper Tiny completed a CPU transcription in 15 seconds. This single sample does not establish general recognition accuracy or latency.
- Silero VAD loaded; `has_speech()` returned `True`, and `get_speech_segments()` returned three detected segments.
- Physical push-to-talk key down/up interaction remains pending.
- A live voice-client conversation through the Kuro API and Ollama remains pending. No live conversation acceptance is claimed.

The initial dependency and endpoint findings above remain useful as a record of the environment before setup. See the 9.2A report for setup details and the limits of these later checks.

## Missing coverage and known limitations

- No automated test covers actual PortAudio device enumeration/selection, `pynput` on Windows, Whisper model download/cache selection, CPU/CUDA/ROCm backend choice, or real transcription quality/latency.
- No end-to-end ASR → live `/ws` → `KuroEngine` → response test exists. Current voice tests stop at fake WebSocket queues/frames; ASR tests use mocks.
- The default VAD RMS fallback has no background-noise acceptance or threshold calibration coverage.
- Web browser MediaRecorder audio is not wired into the ASR endpoint. The standalone client is the current voice path.
- Voice client results are terminal-only; browser UI response synchronization is missing.
- If `pynput` is unavailable, the client changes from key-up PTT to a terminal Enter workflow. Global-hook permissions may differ across Windows sessions.
- The client always requests 16 kHz mono float32. A manual capture succeeded, but its selected device wasn't recorded, so device compatibility beyond that sample remains unknown. Model language is English by default, and the voice-client CLI exposes no language option.
- MySQL nonpersistent fallback means chat may work without retention; test the intended persistence separately if required. TTS can run inline if configured enabled, which may affect perceived response latency even though speech output is outside this milestone.
- The README's “Whisper (GPU)” description is not a verified property of the current code. Actual device selection depends on installed PyTorch and supported driver/framework packages.

## Recommended next actions

1. Verify physical push-to-talk key-down/key-up behavior with the configured microphone and client.
2. When intentionally available, start local Ollama and the loopback Kuro API, then test one voice-client conversation. Do not report live conversation acceptance until the transcript reaches the engine and a response returns to the client.
3. Continue the acceptance table for repeated turns, recognition quality, warm/cold ASR latency, and noise false positives. Keep transcript and device-identifying data local.
4. If CPU latency is not acceptable, validate a supported AMD stack in a separate Python 3.12 environment against AMD's current RX 9060 XT matrix before changing the project's default runtime.
5. After speech input and engine turn work, scope a small UI-integration milestone if the first demo must show voice-originated responses in the browser. Do not claim that behavior until the voice turn is surfaced to the browser connection.

## External compatibility references

- [AMD ROCm Windows compatibility matrix](https://rocm.docs.amd.com/projects/radeon-ryzen/en/docs-7.1/docs/compatibility/compatibilityrad/windows/windows_compatibility.html)
- [AMD Windows GPU system requirements](https://rocm.docs.amd.com/projects/install-on-windows/en/latest/reference/system-requirements.html)
- [PyTorch local installation and accelerator verification](https://pytorch.org/get-started/locally/)
- [OpenAI Whisper loader (automatic device selection and cache path)](https://github.com/openai/whisper/blob/main/whisper/__init__.py)
- [OpenAI Whisper model sizes and approximate VRAM](https://github.com/openai/whisper#available-models-and-languages)
- [OpenAI Whisper package dependencies](https://github.com/openai/whisper/blob/main/pyproject.toml)

## Audit boundary

During the initial 2026-12-09 audit, no application source was modified, package installed, service started, API/KuroEngine initialized, or test run; the protected `configs/bot_config.yaml` was not read, no credential was exposed, and no private memory or Obsidian file was accessed. The subsequent manual voice checks summarized above were performed later and did not include starting the Kuro API or Ollama.
