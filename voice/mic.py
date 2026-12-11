import numpy as np
from typing import Optional

from utils.logging import logger

try:
    import sounddevice as sd
except ImportError:  # Keep fake-backed voice tests usable without audio hardware.
    sd = None


class MicRecorder:
    def __init__(
        self,
        samplerate: int = 16000,
        channels: int = 1,
        device: Optional[int] = None,
        blocksize: int = 1024,
    ) -> None:
        self.samplerate = samplerate
        self.channels = channels
        self.device = device
        self.blocksize = blocksize
        self.frames: list[np.ndarray] = []
        self.stream = None
        self._recording = False

    def start(self) -> None:
        if sd is None:
            raise RuntimeError("sounddevice is not installed; install runtime requirements")
        if self._recording:
            return
        self.frames = []
        stream = None
        try:
            stream = sd.InputStream(
                samplerate=self.samplerate,
                channels=self.channels,
                device=self.device,
                blocksize=self.blocksize,
                dtype="float32",
                callback=self._callback,
            )
            self._recording = True
            stream.start()
        except Exception:
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
            self.stream = None
            self._recording = False
            raise
        self.stream = stream
        self._recording = True

    def _callback(
        self,
        indata: np.ndarray,
        frames: int,
        time: object,
        status: object,
    ) -> None:
        if status:
            logger.warning("Mic input status: %s", status)
        if self._recording:
            self.frames.append(indata.copy())

    def stop(self) -> np.ndarray:
        self._recording = False
        stream, self.stream = self.stream, None
        if stream:
            try:
                stream.stop()
            finally:
                stream.close()
        if self.frames:
            audio = np.concatenate(self.frames, axis=0).flatten()
            return audio.astype(np.float32)
        return np.array([], dtype=np.float32)

    @property
    def is_recording(self) -> bool:
        return self._recording

    @staticmethod
    def list_devices() -> None:
        if sd is None:
            raise RuntimeError("sounddevice is not installed")
        print(sd.query_devices())

    @staticmethod
    def default_input_device() -> Optional[int]:
        if sd is None:
            raise RuntimeError("sounddevice is not installed")
        device = sd.query_devices(kind="input")
        return device["index"] if device else None
