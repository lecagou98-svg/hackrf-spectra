"""Écoute en tâche de fond : lit le flux IQ continu, démodule, alimente la carte son.

Le traitement tourne dans un fil séparé pour ne pas dépendre du rafraîchissement
de l'affichage. L'interface lit les niveaux mesurés avec ``levels_since``.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import replace
from typing import Optional

import numpy as np

from ..dsp.demod import Demodulator, ListenSettings
from .audio import AudioFifo
from .source import Source, StreamPos

POLL_S = 0.02
LEVEL_HISTORY = 6000   # ~2 minutes à 50 mesures/s


class Listener:
    def __init__(self, source: Source, settings: ListenSettings, fifo: Optional[AudioFifo] = None):
        self.source = source
        self.fifo = fifo
        self._settings = replace(settings)
        self._dirty = True
        self._lock = threading.Lock()
        self._levels: deque[tuple[float, float]] = deque(maxlen=LEVEL_HISTORY)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._demod: Optional[Demodulator] = None
        self._pos: Optional[StreamPos] = None
        self.in_band = True
        self.squelch_open = False
        self.error: Optional[str] = None

    # -- réglages (appelé depuis l'interface) ---------------------------------------
    def update(self, settings: ListenSettings) -> None:
        with self._lock:
            self._settings = replace(settings)
            self._dirty = True

    @property
    def settings(self) -> ListenSettings:
        with self._lock:
            return replace(self._settings)

    def levels_since(self, t: float) -> list[tuple[float, float]]:
        """Mesures (horodatage, niveau dBFS) postérieures à ``t``."""
        with self._lock:
            return [item for item in self._levels if item[0] > t]

    # -- fil de traitement ----------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="ecoute", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def step(self) -> int:
        """Traite ce qui est arrivé depuis l'appel précédent ; renvoie le nombre d'échantillons."""
        iq, self._pos, gap = self.source.read_stream(self._pos)
        tuner = self.source.settings
        with self._lock:
            dirty, settings = self._dirty, replace(self._settings)
            self._dirty = False
        if self._demod is None:
            self._demod = Demodulator(tuner.sample_rate, tuner.center_hz, settings)
        elif dirty or (tuner.sample_rate, tuner.center_hz) != (self._demod.sample_rate, self._demod.center_hz):
            self._demod.configure(tuner.sample_rate, tuner.center_hz, settings)
        if gap:
            self._demod.reset()
            if self.fifo is not None:
                self.fifo.clear()
        if iq.size == 0:
            return 0
        out = self._demod.process(iq)
        self.in_band = out.in_band
        self.squelch_open = out.squelch_open
        if np.isfinite(out.level_db):
            with self._lock:
                self._levels.append((time.monotonic(), out.level_db))
        if self.fifo is not None:
            self.fifo.push(out.audio)
        return iq.size

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.step()
            except Exception as exc:  # on l'affiche plutôt que de tuer le fil en silence
                self.error = f"Écoute interrompue : {exc}"
                return
            self._stop.wait(POLL_S)
