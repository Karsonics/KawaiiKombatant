#!/usr/bin/env python3
import argparse
import asyncio
import json
import math
import threading
import time
from enum import Enum
from typing import Optional

import numpy as np

from voice.mic import MicRecorder
from voice.vad import VoiceActivityDetector
from voice.asr import WhisperTranscriber
from utils.logging import logger

try:
    from pynput import keyboard as _keyboard

    HAS_PYNPUT = True
except ImportError:
    HAS_PYNPUT = False
    _keyboard = None
    logger.info("pynput not available — use CLI mode (Enter to record)")


class VoiceState(str, Enum):
    IDLE = "Idle"
    LISTENING = "Listening"
    TRANSCRIBING = "Transcribing"
    THINKING = "Thinking"
    SPEAKING = "Speaking"
    ERROR = "Error"


def parse_audio_device(value: str | None) -> int | str | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return value


def _key_value(key):
    if hasattr(key, "char") and key.char is not None:
        return key.char.lower()
    return getattr(key, "name", str(key).replace("Key.", "").lower())


class VoiceClient:
    def __init__(
        self,
        ws_url: str = "ws://localhost:8765/ws",
        model_size: str = "base",
        vad_threshold: float = 0.5,
        *,
        mic=None,
        asr=None,
        vad=None,
        keyboard_module=None,
        on_state_change=None,
        ptt_key: str = "space",
        mic_device: int | str | None = None,
        max_recording_seconds: float = 60.0,
        language: str = "en",
    ) -> None:
        if not math.isfinite(max_recording_seconds) or max_recording_seconds <= 0:
            raise ValueError("maximum recording duration must be positive and finite")
        self.ws_url = ws_url
        self.mic = mic if mic is not None else MicRecorder(device=mic_device)
        self.vad = vad if vad is not None else VoiceActivityDetector(threshold=vad_threshold)
        self.asr = asr if asr is not None else WhisperTranscriber(model_size=model_size)
        self.keyboard = keyboard_module if keyboard_module is not None else _keyboard
        self.ptt_key = ptt_key.strip().lower()
        if not self.ptt_key:
            raise ValueError("push-to-talk key cannot be empty")
        self.max_recording_seconds = float(max_recording_seconds)
        self.language = language or None
        self.on_state_change = on_state_change
        self.state = VoiceState.IDLE
        self._pressed_key = None
        self._recording_started = None
        self._processing_thread = None
        self._ws: Optional[asyncio.Queue] = None
        self._send_queue: asyncio.Queue = asyncio.Queue()
        self._session_id: Optional[str] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def _set_state(self, state: VoiceState) -> None:
        self.state = state
        print(f"[{state.value}]", flush=True)
        if self.on_state_change:
            self.on_state_change(state)

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        import websockets

        logger.info("Connecting to KuroAPI at %s", self.ws_url)
        async with websockets.connect(self.ws_url) as ws:
            receiver_task = asyncio.create_task(self._receiver(ws))
            sender_task = asyncio.create_task(self._sender(ws))
            try:
                if self.keyboard is not None:
                    await self._run_ptt()
                else:
                    await self._run_cli()
            finally:
                if self.mic.is_recording:
                    try:
                        self.mic.stop()
                    except Exception:
                        self._set_state(VoiceState.ERROR)
                for task in (sender_task, receiver_task):
                    task.cancel()
                await asyncio.gather(sender_task, receiver_task, return_exceptions=True)

    async def _receiver(self, ws) -> None:
        try:
            async for raw in ws:
                resp = json.loads(raw)
                rtype = resp.get("type")
                if rtype == "done":
                    data = resp["data"]
                    self._session_id = data["session_id"]
                    print(f"\nKuro: {data['text']}\n", flush=True)
                    self._set_state(VoiceState.IDLE)
                elif rtype == "speech_start":
                    self._set_state(VoiceState.SPEAKING)
                elif rtype == "speech_end":
                    self._set_state(VoiceState.THINKING)
                elif rtype in ("error", "speech_error"):
                    self._set_state(VoiceState.ERROR)
                    print("\n[Response audio unavailable or request failed]", flush=True)
                elif rtype == "chunk":
                    print(resp.get("data", ""), end="", flush=True)
                elif rtype == "command_result":
                    print(f"\n{resp['data']}\n", flush=True)
        except Exception as exc:
            if exc.__class__.__name__ != "ConnectionClosed":
                raise
            self._set_state(VoiceState.ERROR)

    async def _sender(self, ws) -> None:
        while True:
            msg = await self._send_queue.get()
            try:
                await ws.send(json.dumps(msg))
            except Exception as exc:
                logger.warning("WebSocket send failed (%s)", type(exc).__name__)
                self._set_state(VoiceState.ERROR)
                raise

    def _resolve_key(self, value: str):
        if self.keyboard is None:
            return value
        key_enum = getattr(self.keyboard, "Key", None)
        if key_enum is not None and hasattr(key_enum, value):
            return getattr(key_enum, value)
        if len(value) == 1:
            keycode = getattr(self.keyboard, "KeyCode", None)
            return keycode.from_char(value) if keycode else value
        raise ValueError("PTT key must be a pynput special-key name or one character")

    def _on_press(self, key) -> None:
        if self._key_matches(key, "esc"):
            if self.mic.is_recording:
                self._stop_recording()
            return False
        if not self._key_matches(key, self.ptt_key) or self.mic.is_recording:
            return None
        try:
            self.mic.start()
            self._pressed_key = key
            self._recording_started = time.monotonic()
            self._set_state(VoiceState.LISTENING)
            print(f"[Recording; release {self.ptt_key} to stop]", flush=True)
        except Exception as exc:
            logger.warning("Microphone could not start (%s)", type(exc).__name__)
            self._set_state(VoiceState.ERROR)
        return None

    def _on_release(self, key) -> None:
        if self.mic.is_recording and self._pressed_key is not None and key == self._pressed_key:
            self._stop_recording()

    def _key_matches(self, key, configured: str) -> bool:
        try:
            return key == self._resolve_key(configured)
        except (ValueError, AttributeError):
            return _key_value(key) == configured

    def _stop_recording(self) -> None:
        try:
            audio = self.mic.stop()
        except Exception as exc:
            logger.warning("Microphone recording could not stop (%s)", type(exc).__name__)
            self._set_state(VoiceState.ERROR)
            return
        self._pressed_key = None
        self._recording_started = None
        self._set_state(VoiceState.TRANSCRIBING)
        self._processing_thread = threading.Thread(
            target=self._process_audio, args=(audio,), daemon=True
        )
        self._processing_thread.start()

    def _recording_timed_out(self) -> bool:
        return (
            self.mic.is_recording
            and self._recording_started is not None
            and time.monotonic() - self._recording_started >= self.max_recording_seconds
        )

    async def _run_ptt(self) -> None:
        print("\n=== Kuro Voice Client (Push-to-Talk) ===")
        print(f"Hold {self.ptt_key} to record, release to transcribe and send")
        print("Press ESC to exit\n")
        try:
            self._resolve_key(self.ptt_key)
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
        listener = self.keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        listener.start()
        try:
            while listener.is_alive():
                if self._recording_timed_out():
                    print("[Maximum recording duration reached]", flush=True)
                    self._stop_recording()
                await asyncio.sleep(0.1)
        except KeyboardInterrupt:
            pass
        finally:
            listener.stop()

    async def _run_cli(self) -> None:
        print("\n=== Kuro Voice Client (CLI mode) ===")
        print("Press Enter to start recording, Enter again to stop")
        print("Type 'exit' to quit\n")
        loop = asyncio.get_running_loop()
        while True:
            cmd = await loop.run_in_executor(None, input, "Press Enter to record (or 'exit'): ")
            if cmd.lower() == "exit":
                break
            try:
                self.mic.start()
                self._set_state(VoiceState.LISTENING)
                print("[Recording... press Enter to stop]", flush=True)
                await asyncio.wait_for(loop.run_in_executor(None, input), self.max_recording_seconds)
                audio = self.mic.stop()
            except asyncio.TimeoutError:
                audio = self.mic.stop()
                print("[Maximum recording duration reached]", flush=True)
            except Exception as exc:
                logger.warning("Microphone operation failed (%s)", type(exc).__name__)
                self._set_state(VoiceState.ERROR)
                continue
            self._set_state(VoiceState.TRANSCRIBING)
            await self._process_audio_async(audio)

    def _process_audio(self, audio: np.ndarray) -> None:
        if self._loop is None:
            self._set_state(VoiceState.ERROR)
            return
        future = asyncio.run_coroutine_threadsafe(self._process_audio_async(audio), self._loop)
        try:
            future.result()
        except Exception as exc:
            logger.warning("Audio processing failed (%s)", type(exc).__name__)
            if self._loop.is_running():
                self._loop.call_soon_threadsafe(self._set_state, VoiceState.ERROR)

    async def _process_audio_async(self, audio: np.ndarray) -> None:
        if self.state != VoiceState.TRANSCRIBING:
            self._set_state(VoiceState.TRANSCRIBING)
        audio = np.asarray(audio)
        if audio.size == 0:
            print("[No audio captured]", flush=True)
            self._set_state(VoiceState.IDLE)
            return
        if audio.ndim != 1 or audio.dtype != np.float32 or not np.isfinite(audio).all():
            print("[Invalid audio; expected finite mono float32 samples]", flush=True)
            self._set_state(VoiceState.ERROR)
            return
        try:
            has_speech = await asyncio.to_thread(self.vad.has_speech, audio, 16000)
            if not has_speech:
                print("[No speech detected]", flush=True)
                self._set_state(VoiceState.IDLE)
                return
            text = await asyncio.to_thread(self.asr.transcribe, audio, self.language)
        except Exception as exc:
            logger.warning("Voice recognition failed (%s)", type(exc).__name__)
            self._set_state(VoiceState.ERROR)
            return
        if not text or not text.strip():
            print("[Empty transcription]", flush=True)
            self._set_state(VoiceState.IDLE)
            return
        print(f"You: {text}", flush=True)
        await self._send_queue.put({"type": "message", "data": text.strip(), "session_id": self._session_id})
        self._set_state(VoiceState.THINKING)


def main() -> None:
    parser = argparse.ArgumentParser(description="Kuro Voice Client")
    parser.add_argument("--host", default="localhost", help="KuroAPI host")
    parser.add_argument("--port", type=int, default=8765, help="KuroAPI port")
    parser.add_argument("--model", default="base", help="Whisper model size (tiny/base/small/medium/large)")
    parser.add_argument("--vad-threshold", type=float, default=0.5, help="VAD sensitivity (0-1)")
    parser.add_argument("--ptt-key", default="space", help="pynput key name or one-character key")
    parser.add_argument("--mic-device", help="input device index or exact device name")
    parser.add_argument("--max-recording-seconds", type=float, default=60.0)
    parser.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    args = parser.parse_args()
    if args.list_devices:
        MicRecorder.list_devices()
        return
    client = VoiceClient(
        ws_url=f"ws://{args.host}:{args.port}/ws",
        model_size=args.model,
        vad_threshold=args.vad_threshold,
        ptt_key=args.ptt_key,
        mic_device=parse_audio_device(args.mic_device),
        max_recording_seconds=args.max_recording_seconds,
    )
    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        print("\nGoodbye!")


if __name__ == "__main__":
    main()
