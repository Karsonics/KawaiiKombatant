import asyncio
from types import SimpleNamespace

import numpy as np
import pytest

from voice.mic import MicRecorder
from voice.asr import WhisperTranscriber
from voice.voice_client import VoiceClient, VoiceState


class FakeMic:
    def __init__(self, audio=None, start_error=None, stop_error=None):
        self.audio = (
            np.asarray(audio, dtype=np.float32)
            if audio is not None
            else np.asarray([0.1, 0.2], dtype=np.float32)
        )
        self.start_error = start_error
        self.stop_error = stop_error
        self.starts = 0
        self.stops = 0
        self._recording = False

    @property
    def is_recording(self):
        return self._recording

    def start(self):
        self.starts += 1
        if self.start_error:
            raise self.start_error
        self._recording = True

    def stop(self):
        self.stops += 1
        self._recording = False
        if self.stop_error:
            raise self.stop_error
        return self.audio


class FakeASR:
    def __init__(self, result="recognized words", error=None):
        self.result = result
        self.error = error
        self.calls = []

    def transcribe(self, audio, language=None):
        self.calls.append((audio, language))
        if self.error:
            raise self.error
        return self.result


class FakeVAD:
    def __init__(self, result=True, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def has_speech(self, audio, samplerate=16000):
        self.calls.append((audio, samplerate))
        if self.error:
            raise self.error
        return self.result


class FakeKeyCode:
    @staticmethod
    def from_char(value):
        return value


class FakeKeyboard:
    Key = SimpleNamespace(space="space", esc="esc")
    KeyCode = FakeKeyCode


def make_client(*, mic=None, asr=None, vad=None, states=None, **kwargs):
    return VoiceClient(
        mic=mic or FakeMic(),
        asr=asr or FakeASR(),
        vad=vad or FakeVAD(),
        keyboard_module=FakeKeyboard,
        on_state_change=(states.append if states is not None else None),
        **kwargs,
    )


def test_ptt_starts_only_on_configured_key_and_stops_on_matching_release():
    states = []
    mic = FakeMic()
    client = make_client(mic=mic, ptt_key="space", states=states)
    processed = []
    client._process_audio = processed.append

    client._on_press("a")
    assert mic.starts == 0

    client._on_press("space")
    client._on_press("space")  # key repeat must not start another stream
    client._on_release("a")
    assert mic.starts == 1
    assert mic.stops == 0

    client._on_release("space")

    assert mic.stops == 1
    assert len(processed) == 1
    assert states == [VoiceState.LISTENING, VoiceState.TRANSCRIBING]


def test_key_start_failure_is_reported_without_marking_recording_active():
    states = []
    mic = FakeMic(start_error=OSError("device unavailable"))
    client = make_client(mic=mic, states=states)

    client._on_press("space")

    assert not mic.is_recording
    assert states == [VoiceState.ERROR]


def test_empty_recording_does_not_run_vad_or_asr():
    states = []
    asr = FakeASR()
    vad = FakeVAD()
    client = make_client(
        asr=asr,
        vad=vad,
        mic=FakeMic(audio=[]),
        states=states,
    )

    asyncio.run(client._process_audio_async(np.asarray([], dtype=np.float32)))

    assert asr.calls == []
    assert vad.calls == []
    assert client._send_queue.empty()
    assert states == [VoiceState.TRANSCRIBING, VoiceState.IDLE]


def test_audio_must_be_mono_float32_before_whisper():
    states = []
    asr = FakeASR()
    client = make_client(asr=asr, states=states)

    asyncio.run(client._process_audio_async(np.asarray([[0.1, 0.2]], dtype=np.float32)))

    assert asr.calls == []
    assert client._send_queue.empty()
    assert states == [VoiceState.TRANSCRIBING, VoiceState.ERROR]


def test_recognized_transcript_is_submitted_with_current_session():
    states = []
    audio = np.asarray([0.1, -0.1], dtype=np.float32)
    asr = FakeASR("Kuro, are you there?")
    vad = FakeVAD(True)
    client = make_client(asr=asr, vad=vad, states=states, language="en")
    client._session_id = "existing-session"

    asyncio.run(client._process_audio_async(audio))

    queued = client._send_queue.get_nowait()
    assert queued == {
        "type": "message",
        "data": "Kuro, are you there?",
        "session_id": "existing-session",
    }
    assert asr.calls == [(audio, "en")]
    assert vad.calls == [(audio, 16000)]
    assert states == [VoiceState.TRANSCRIBING, VoiceState.THINKING]


def test_transcription_failure_is_reported_and_does_not_submit_message():
    states = []
    client = make_client(
        asr=FakeASR(error=RuntimeError("Whisper unavailable")),
        states=states,
    )

    asyncio.run(
        client._process_audio_async(np.asarray([0.1], dtype=np.float32))
    )

    assert client._send_queue.empty()
    assert states == [VoiceState.TRANSCRIBING, VoiceState.ERROR]


def test_speech_events_and_done_update_interaction_state():
    states = []
    client = make_client(states=states)

    class FakeWebSocket:
        def __aiter__(self):
            self._messages = iter(
                [
                    '{"type":"speech_start"}',
                    '{"type":"speech_end"}',
                    '{"type":"done","data":{"text":"Hello","session_id":"new-session"}}',
                ]
            )
            return self

        async def __anext__(self):
            try:
                return next(self._messages)
            except StopIteration:
                raise StopAsyncIteration

    asyncio.run(client._receiver(FakeWebSocket()))

    assert client._session_id == "new-session"
    assert states == [VoiceState.SPEAKING, VoiceState.THINKING, VoiceState.IDLE]


def test_maximum_recording_duration_must_be_positive():
    with pytest.raises(ValueError, match="maximum recording duration"):
        make_client(max_recording_seconds=0)


def test_recording_duration_ceiling_is_enforced_by_elapsed_time(monkeypatch):
    mic = FakeMic()
    client = make_client(mic=mic, max_recording_seconds=2)
    mic.start()
    client._recording_started = 10.0
    monkeypatch.setattr("voice.voice_client.time.monotonic", lambda: 12.0)

    assert client._recording_timed_out()


def test_microphone_recorder_emits_mono_float32_and_releases_stream(monkeypatch):
    class FakeStream:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.stopped = False
            self.closed = False

        def start(self):
            self.kwargs["callback"](
                np.asarray([[0.25], [-0.5]], dtype=np.float32),
                2,
                None,
                None,
            )

        def stop(self):
            self.stopped = True

        def close(self):
            self.closed = True

    streams = []

    def create_stream(**kwargs):
        stream = FakeStream(**kwargs)
        streams.append(stream)
        return stream

    monkeypatch.setattr("voice.mic.sd", SimpleNamespace(InputStream=create_stream))
    recorder = MicRecorder(device=3)

    recorder.start()
    audio = recorder.stop()

    assert audio.dtype == np.float32
    assert audio.ndim == 1
    assert audio.tolist() == [0.25, -0.5]
    assert streams[0].kwargs["samplerate"] == 16000
    assert streams[0].kwargs["channels"] == 1
    assert streams[0].kwargs["dtype"] == "float32"
    assert streams[0].kwargs["device"] == 3
    assert streams[0].stopped and streams[0].closed
    assert not recorder.is_recording


def test_microphone_start_failure_leaves_recorder_stopped(monkeypatch):
    def fail_stream(**kwargs):
        raise OSError("input device unavailable")

    monkeypatch.setattr("voice.mic.sd", SimpleNamespace(InputStream=fail_stream))
    recorder = MicRecorder()

    with pytest.raises(OSError, match="input device unavailable"):
        recorder.start()

    assert recorder.stream is None
    assert not recorder.is_recording


def test_asr_logs_completion_without_transcript_content(caplog):
    caplog.set_level("INFO")
    transcriber = WhisperTranscriber()
    transcriber._model = SimpleNamespace(
        transcribe=lambda *_args, **_kwargs: {"text": "private spoken text"}
    )

    assert transcriber.transcribe(np.asarray([0.1], dtype=np.float32)) == "private spoken text"
    assert "private spoken text" not in caplog.text
    assert "19 characters" in caplog.text
