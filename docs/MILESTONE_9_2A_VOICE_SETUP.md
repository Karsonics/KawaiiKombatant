# Milestone 9.2A — Voice Environment Setup

**Date:** 2026-12-09
**Environment:** Windows, Python 3.11.9 x64; repository-local `.venv`
**Status:** Initial dependency, PortAudio enumeration, format support, Silero loading, and tiny CPU Whisper loading were verified on 2026-12-09. A follow-up manual smoke check on 2026-12-11 succeeded for five-second microphone capture, Whisper Tiny CPU transcription, and Silero VAD detection/segmentation. Physical push-to-talk interaction and a live API/Ollama conversation remain pending.

## Summary

A new project-local `.venv` was created because no `.venv` existed. It contains CPU-only PyTorch and only the packages needed by the local voice path and its WebSocket client. No existing environment was overwritten. `pip check` reports no broken requirements.

PortAudio enumerated 28 endpoints, including 17 input-capable entries. The default input is device index **1**. The requested 16 kHz, mono, float32 format is accepted for indexes 0–5 and 10–15, including index 1. The five 48 kHz entries (23–27) reject a 16 kHz request with `PortAudioError`; select a compatible input such as index 1. Device names are omitted from this report.

The OpenAI Whisper `tiny` model downloaded (72.1 MB) and loaded successfully on CPU. Cold first-load time was **9.30 seconds**, including download and initialization; that is separate from transcription time. During a follow-up manual check, a five-second microphone capture was processed by Whisper Tiny on CPU in **15 seconds**. Silero VAD loaded, `has_speech()` returned `True`, and `get_speech_segments()` returned three segments. This single sample does not establish general transcription accuracy or latency. Device identity, physical PTT key events, and repeated live-client interactions remain unverified.

At the initial setup pass, the user chose “Later” for a live sample. The later microphone/ASR/VAD smoke check was performed without starting Kuro API. The existing full voice client connects to a WebSocket before listening. The keyboard package imports, but a physical Space down/up event and a complete API/Ollama conversation have not been tested.

## Environment and installed versions

The global interpreter remains unchanged. The project environment is `.venv`, created with the active Python 3.11.9 interpreter. Initial pip was 24.0 and was not upgraded.

| Package | Installed version | Purpose/status |
|---|---:|---|
| PyTorch (`torch`) | `2.15.0+cpu` | CPU-only build; `torch.cuda.is_available()` returned `False`. |
| `numpy` | `2.4.6` | Audio array support. |
| `sounddevice` | `0.5.6` | PortAudio enumeration and capture API. |
| `openai-whisper` | `20250625` | Existing Whisper implementation. |
| `silero-vad` | `6.3` | Existing VAD implementation; model load succeeded. |
| `pynput` | `1.8.2` | Keyboard listener package imports. Listener events not tested. |
| `websockets` | `17.4` | Required by the existing voice client. Kuro API was not run. |

Whisper's required transitive packages (`numba`, `llvmlite`, `tiktoken`, `more-itertools`, `tqdm`, and their small dependencies) were installed by pip. During that initial voice-only setup, no TTS/browser stack, MySQL server, or full application requirement set was installed. `silero-vad` and CPU PyTorch installed and loaded together without a dependency conflict. PyTorch emitted its upstream TorchScript-load deprecation warning while Silero loaded; Silero still reported ready.

The first CPU-wheel download attempt failed because sandbox DNS could not resolve the PyTorch wheel host. Retrying that same install with network approval succeeded. No alternate/experimental ROCm configuration was attempted.

## Microphone verification

| Check | Result |
|---|---|
| `sounddevice` imports | Passed, version 0.5.6. |
| Device enumeration | Passed: 28 total entries, 17 with input channels. Names are intentionally omitted. |
| Default device | Index 1; two input channels; reported nominal rate 44.1 kHz. |
| Requested capture format | `check_input_settings(device=1, samplerate=16000, channels=1, dtype="float32")` passed. The same check passed for indices 0–5 and 10–15. |
| Other inputs | Indexes 23–27 report 48 kHz and reject the requested 16 kHz format. Their actual suitability at another rate was not tested because Kuro capture is fixed to 16 kHz. |
| Actual short capture | Initial 2026-12-09 check: not performed. Follow-up manual check: five-second capture succeeded. The follow-up record does not identify the selected device index or name. |
| Selection | Code accepts an index/name via `--mic-device`; index 1 passed PortAudio format validation in the initial setup. A later capture succeeded, but its device index/name was not recorded here. |

The initial setup verified enumeration and format support but did not open a stream. A later manual smoke check completed a five-second capture. The check is useful evidence that capture worked in that environment, but the selected device identity was not recorded.

## Whisper, VAD, and accelerator

- The app uses `voice.asr.WhisperTranscriber` and OpenAI's `whisper` Python package. The standalone client's default model is `base`, and its language defaults to English; this setup explicitly loaded **`tiny` on CPU**, and the later client command must pass `--model tiny` to use that baseline.
- The model loaded and the weights were downloaded from the upstream OpenAI Whisper model source to Whisper's standard cache. No model file was added to the repository. The cold load command took 9.30 seconds. A follow-up manual Whisper Tiny CPU transcription completed in 15 seconds for the captured sample. This is one observation, not an accuracy result or a general latency benchmark; transcript content is intentionally omitted.
- PyTorch imports as `2.15.0+cpu`; `torch.cuda.is_available()` is `False`. This is a CPU baseline, not an AMD GPU test. The RX 9060 XT was not queried or used. No ROCm install was made.
- `VoiceActivityDetector._lazy_load()` loaded Silero successfully. In the follow-up manual check, `has_speech()` returned `True` and `get_speech_segments()` returned three segments for the captured audio. This does not measure false positives or establish noise robustness. The code retains the RMS fallback only for import failure; it is not a robust noise classifier.
- Language for the intended baseline is explicitly **English (`en`)**. The standalone `VoiceClient` defaults its `language` argument to `en`; its CLI has no language option.

## Push-to-talk and application boundary

- `pynput.keyboard` imported successfully, but no keyboard listener was started and no Space press/release was observed.
- `python -m voice.voice_client --help` succeeded and showed `--ptt-key`, `--mic-device`, `--max-recording-seconds`, and `--model` options.
- The normal `VoiceClient.run()` opens `websockets.connect()` before starting key listening. It cannot be run end-to-end without a WebSocket server. This milestone forbids starting Kuro API/KuroEngine, so the real client session, transcript submission, response, and repeated client turns were not attempted. The microphone-to-Whisper path can be checked separately without the API using the direct command below.
- No transcript content, credential, or personal memory is included in this report. The later manual-check summary omits transcript content and device labels.

## Exact commands and results

These setup and verification commands were run from the repository root. They use the fresh `.venv` and do not start Kuro API.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --index-url https://download.pytorch.org/whl/cpu torch
.\.venv\Scripts\python.exe -m pip install sounddevice numpy openai-whisper silero-vad pynput websockets
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m voice.voice_client --help
```

The installed versions are listed above; `pip check` printed `No broken requirements found.` The package/import check confirmed Whisper, PyTorch, sounddevice, Silero VAD, pynput, and websockets import. The device check should be run locally to view device names and can expose personal endpoint labels:

```powershell
.\.venv\Scripts\python.exe -m voice.voice_client --list-devices
```

The non-recording format probe for the current default device is:

```powershell
.\.venv\Scripts\python.exe -c "import sounddevice as sd; d=sd.default.device[0]; print('default input index',d); sd.check_input_settings(device=d,samplerate=16000,channels=1,dtype='float32'); print('16000 Hz mono float32 supported')"
```

The following exact model initialization was run and passed (`load_seconds=9.30`, `model_loaded=True`):

```powershell
.\.venv\Scripts\python.exe -c "import time; from voice.asr import WhisperTranscriber; t=time.perf_counter(); a=WhisperTranscriber(model_size='tiny',device='cpu'); a._lazy_load(); print('model=tiny'); print('device=cpu'); print('load_seconds=%.2f'%(time.perf_counter()-t)); print('model_loaded=',a._model is not None)"
```

### Manual microphone, Whisper, and VAD smoke check (completed 2026-12-11)

The user reports a successful five-second microphone capture, a 15-second Whisper Tiny CPU transcription, Silero VAD model loading, `has_speech()` returning `True`, and three speech segments from `get_speech_segments()`. These are manual hardware/model checks, not automated pytest coverage. The Kuro API and Ollama were not started; this does not verify physical PTT or a live conversation. The command below is a reproducible check, not a transcript or a claim that this exact command produced the reported run. It keeps transcript content out of its output.

```powershell
.\.venv\Scripts\python.exe -c "import time, numpy as np, sounddevice as sd; from voice.asr import WhisperTranscriber; from voice.vad import VoiceActivityDetector; device=1; audio=sd.rec(5*16000,samplerate=16000,channels=1,dtype='float32',device=device); sd.wait(); samples=np.ascontiguousarray(audio[:,0]); print('captured',len(samples),'samples at 16000 Hz; dtype',samples.dtype); vad=VoiceActivityDetector(); print('speech_detected',vad.has_speech(samples,16000)); print('speech_segment_count',len(vad.get_speech_segments(samples,16000))); asr=WhisperTranscriber(model_size='tiny',device='cpu'); start=time.perf_counter(); text=asr.transcribe(samples,language='en'); print('transcription_seconds=%.3f'%(time.perf_counter()-start)); print('transcription_nonempty',bool(text))"
```

The initial device-format and model-load checks were separate from the later capture/transcription result. Do not treat one successful sample as evidence of general recognition accuracy, reliable PTT key handling, or end-to-end conversation behavior.

## Later PTT reproduction

The physical PTT interaction remains pending. After the API and Ollama are deliberately available for a later acceptance pass, the normal client command is:

```powershell
.\.venv\Scripts\python.exe -m voice.voice_client --host 127.0.0.1 --port 8765 --model tiny --ptt-key space --mic-device 1 --max-recording-seconds 10
```

This command requires a WebSocket endpoint on port 8765. The Kuro API was not started during this setup. This is a reproducible next step for a later API-enabled voice turn, not a command that succeeded in this report.

## Known issues and next action

1. A five-second capture, one Whisper Tiny CPU transcription (15 seconds), Silero loading, speech detection, and three detected segments have been manually reported. General transcription accuracy/latency, physical Space down/up, repeated PTT interactions, and a live API/Ollama turn remain **pending**.
2. The full client requires a WebSocket server before it will listen. A live Kuro API/Ollama conversation was not attempted and remains a later acceptance check.
3. Use a microphone index that accepts 16 kHz mono float32. Index 1 passed the initial format probe; the follow-up capture's device identity was not recorded.
4. First-load time includes network download. Later model warm starts should be timed separately from per-recording transcription latency.
5. Silero emitted a TorchScript deprecation warning; model initialization succeeded. A future dependency update may address it, but it does not block this baseline.

The next step is to test physical PTT down/up behavior, then run one live voice-client conversation with Ollama and the Kuro API when those services are intentionally available. Do not describe live conversation acceptance as passed until that end-to-end check succeeds.
