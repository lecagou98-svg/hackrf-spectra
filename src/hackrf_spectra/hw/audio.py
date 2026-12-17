"""Sortie son (carte son par défaut du PC) avec une petite file d'attente.

``sounddevice`` (PortAudio) est chargé seulement à l'ouverture : sans lui, le
logiciel fonctionne, seul le son manque. Sous Windows, le paquet pip inclut
PortAudio ; sous Ubuntu, il faut ``sudo apt install libportaudio2``.
"""

from __future__ import annotations

import threading
from typing import Optional

import numpy as np

from ..dsp.demod import AUDIO_RATE

PREFILL_S = 0.10    # son mis en réserve avant de commencer la lecture
MAX_QUEUE_S = 0.40  # au-delà, on jette le plus ancien (horloges HackRF et carte son différentes)


class AudioUnavailable(RuntimeError):
    pass


class AudioFifo:
    """File d'échantillons float32 : écrite par l'écoute, lue par la carte son."""

    def __init__(self, rate: int = AUDIO_RATE, prefill_s: float = PREFILL_S, max_s: float = MAX_QUEUE_S):
        self.rate = rate
        self._prefill = int(rate * prefill_s)
        self._max = int(rate * max_s)
        self._buf = np.zeros(0, dtype=np.float32)
        self._lock = threading.Lock()
        self._playing = False
        self.underruns = 0
        self.dropped = 0

    def __len__(self) -> int:
        return self._buf.size

    def clear(self) -> None:
        with self._lock:
            self._buf = np.zeros(0, dtype=np.float32)
            self._playing = False

    def push(self, samples: np.ndarray) -> None:
        if samples.size == 0:
            return
        with self._lock:
            buf = np.concatenate((self._buf, samples.astype(np.float32, copy=False)))
            if buf.size > self._max:
                self.dropped += buf.size - self._max
                buf = buf[buf.size - self._max:]
            self._buf = buf

    def pull(self, n: int) -> np.ndarray:
        """Toujours ``n`` échantillons (silence si la file est vide)."""
        out = np.zeros(n, dtype=np.float32)
        with self._lock:
            if not self._playing:
                if self._buf.size < self._prefill:
                    return out
                self._playing = True
            k = min(n, self._buf.size)
            out[:k] = self._buf[:k]
            self._buf = self._buf[k:]
            if k < n:
                self.underruns += 1
                self._playing = False   # on reconstitue une petite réserve
        return out


class AudioOutput:
    """Flux de sortie PortAudio mono 48 kHz alimenté par une ``AudioFifo``."""

    def __init__(self, fifo: Optional[AudioFifo] = None):
        self.fifo = fifo or AudioFifo()
        self._stream = None

    def start(self) -> None:
        try:
            import sounddevice as sd
        except (ImportError, OSError) as exc:
            raise AudioUnavailable(
                "Son indisponible : module sounddevice absent ou PortAudio introuvable "
                f"({exc}). Installez-le avec : pip install sounddevice") from exc

        def _callback(outdata, frames, _time, _status):
            outdata[:, 0] = self.fifo.pull(frames)

        try:
            self._stream = sd.OutputStream(samplerate=AUDIO_RATE, channels=1, dtype="float32",
                                           callback=_callback, latency="low")
            self._stream.start()
        except Exception as exc:  # PortAudioError : pas de carte son, débit refusé…
            self._stream = None
            raise AudioUnavailable(f"Son indisponible : {exc}") from exc

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
        self.fifo.clear()

    @property
    def active(self) -> bool:
        return self._stream is not None


class StimulusOutput:
    """Joue un ``StimulusGenerator`` sur la carte son, sans toucher à l'écoute radio.

    Flux PortAudio séparé : la stimulation tourne pendant le balayage ou l'écoute.
    """

    def __init__(self, generator, rate: int = AUDIO_RATE):
        self.generator = generator
        self.rate = rate
        self._stream = None

    def start(self) -> None:
        try:
            import sounddevice as sd
        except (ImportError, OSError) as exc:
            raise AudioUnavailable(
                "Son indisponible : module sounddevice absent ou PortAudio introuvable "
                f"({exc}). Installez-le avec : pip install sounddevice") from exc

        def _callback(outdata, frames, _time, _status):
            outdata[:, 0] = self.generator.pull(frames)

        try:
            self._stream = sd.OutputStream(samplerate=self.rate, channels=1, dtype="float32",
                                           callback=_callback)
            self._stream.start()
        except Exception as exc:
            self._stream = None
            raise AudioUnavailable(f"Son indisponible : {exc}") from exc

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None

    @property
    def latency_s(self) -> float:
        """Retard annoncé par PortAudio entre le calcul du son et sa sortie (0 si inconnu)."""
        try:
            return float(self._stream.latency) if self._stream is not None else 0.0
        except (AttributeError, TypeError, ValueError):
            return 0.0

    @property
    def active(self) -> bool:
        return self._stream is not None and not self.generator.finished
