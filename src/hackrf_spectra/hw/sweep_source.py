"""Sources de balayage large bande : HackRF (sweep natif) ou simulée.

Le fil USB ne fait que copier les octets dans une file ; un fil de traitement
calcule les FFT et assemble les balayages. L'interface lit le résultat avec
``take()`` à son rythme.
"""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from ..dsp.sweep import (BYTES_PER_BLOCK, NOMINAL_STEP_SECONDS, SAMPLES_PER_BLOCK, SEGMENT_HZ,
                         SWEEP_OFFSET_HZ, SWEEP_SAMPLE_RATE, TUNE_STEP_MHZ, SweepAssembler, SweepFrame,
                         SweepPlan, analysis_frames, make_block)
from .external_lna import ExternalLna
from .hackrf import DeviceInfo, HackRF, HackRFError
from .source import SimulatedEmitter, default_emitters

BLOCKS_PER_TRANSFER = 16
QUEUE_TRANSFERS = 64  # ~16 Mo au plus en attente
LEDS_ON_RX = 0b011  # LED USB + RX allumées (état normal pendant une réception)


@dataclass
class SweepGains:
    lna_db: int = 16
    vga_db: int = 20
    amp: bool = False


class SweepSource:
    """Base commune : file d'attente + fil de traitement + assembleur."""

    name = "balayage"

    def __init__(self) -> None:
        self.plan: Optional[SweepPlan] = None
        self.gains = SweepGains()
        self.assembler: Optional[SweepAssembler] = None
        self._queue: "queue.Queue[tuple[float, np.ndarray]]" = queue.Queue(maxsize=QUEUE_TRANSFERS)
        self._worker: Optional[threading.Thread] = None
        self._running = threading.Event()
        self.dropped_transfers = 0
        self.on_segments: Optional[Callable[[float, int, np.ndarray, np.ndarray], None]] = None
        self.error: Optional[str] = None
        # Voyants du HackRF : None = ne rien changer, False = tout éteindre (mode discret),
        # True = rallumer l'écran du PortaPack et la LED USB après un mode discret.
        self.lights: Optional[bool] = None
        self.lights_error = ""
        # LNA externe en amont : son gain est retranché des niveaux (voir external_lna.py).
        self.external_lna: Optional[ExternalLna] = None

    # -- à fournir par les sous-classes ---------------------------------------
    def _start_device(self) -> None: ...

    def _stop_device(self) -> None: ...

    def apply_gains(self, gains: SweepGains) -> None:
        self.gains = gains

    def device_info(self) -> Optional[DeviceInfo]:
        return None

    # -- commun ---------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._running.is_set()

    def configure(self, plan: SweepPlan) -> None:
        restart = self.running
        if restart:
            self.stop()
        self.plan = plan
        if restart:
            self.start()

    def _push(self, data: np.ndarray) -> None:
        """Appelé depuis le fil USB : file pleine = transfert perdu (compté)."""
        try:
            self._queue.put_nowait((time.time(), data))
        except queue.Full:
            self.dropped_transfers += 1

    def _work(self) -> None:
        while self._running.is_set() or not self._queue.empty():
            try:
                ts, data = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            asm = self.assembler
            if asm is not None:
                try:
                    asm.feed(data, ts)
                except Exception as exc:  # pragma: no cover - ne doit pas tuer le fil
                    self.error = str(exc)

    def start(self) -> None:
        if self.running:
            return
        if self.plan is None:
            raise ValueError("aucun plan de balayage")
        self.assembler = SweepAssembler(self.plan)
        self.assembler.on_segments = self._forward_segments
        self._apply_lna()
        self._queue = queue.Queue(maxsize=QUEUE_TRANSFERS)
        self._running.set()
        self._worker = threading.Thread(target=self._work, name="sweep-dsp", daemon=True)
        self._worker.start()
        try:
            self._start_device()
        except Exception:
            self._running.clear()
            self._worker.join(timeout=2)
            raise

    def set_external_lna(self, lna: Optional[ExternalLna]) -> None:
        self.external_lna = lna
        self._apply_lna()

    def _apply_lna(self) -> None:
        asm, lna = self.assembler, self.external_lna
        if asm is not None:
            asm.set_level_offset(lna.offsets(asm.freqs) if lna is not None else None)

    def level_offset(self) -> Optional[np.ndarray]:
        """Écart retranché aux niveaux (gain du LNA externe), par case ; None si aucun."""
        asm = self.assembler
        return asm.level_offset if asm is not None else None

    def _forward_segments(self, ts, f, lo, hi) -> None:
        cb = self.on_segments
        if cb is not None:
            cb(ts, f, lo, hi)

    def stop(self) -> None:
        if not self.running:
            return
        self._stop_device()
        self._running.clear()
        if self._worker is not None:
            self._worker.join(timeout=2)
            self._worker = None

    def close(self) -> None:
        self.stop()

    def take(self) -> Optional[SweepFrame]:
        asm = self.assembler
        return asm.take() if asm is not None else None


class HackRFSweepSource(SweepSource):
    name = "HackRF"

    def __init__(self, serial: Optional[str] = None):
        super().__init__()
        self._dev = HackRF(serial=serial)

    def device_info(self) -> DeviceInfo:
        return self._dev.info()

    def apply_gains(self, gains: SweepGains) -> None:
        self.gains = gains
        self._dev.set_lna_gain(gains.lna_db)
        self._dev.set_vga_gain(gains.vga_db)
        self._dev.set_amp(gains.amp)

    def _start_device(self) -> None:
        # Mêmes réglages que hackrf_sweep : 20 Msps, filtre 15 MHz, pas de 20 MHz,
        # décalage 7,5 MHz, un bloc de 16 384 octets par accord, mode INTERLEAVED.
        self._dev.set_sample_rate(SWEEP_SAMPLE_RATE)
        self.apply_gains(self.gains)
        if self.lights is not None:
            self._set_lights(lambda: self._dev.set_ui_enable(self.lights))
        self._dev.start_sweep(self.plan.ranges_mhz, BYTES_PER_BLOCK, TUNE_STEP_MHZ * 1_000_000,
                              SWEEP_OFFSET_HZ, self._push)
        if self.lights is not None:
            # Le firmware vient d'allumer la LED RX : on la force après le démarrage.
            self._set_lights(lambda: self._dev.set_leds(LEDS_ON_RX if self.lights else 0))

    def _set_lights(self, action: Callable[[], None]) -> None:
        """Un échec (firmware ou libhackrf trop ancien) ne doit pas empêcher le balayage."""
        try:
            action()
        except (HackRFError, OSError) as exc:
            self.lights_error = str(exc)

    def _stop_device(self) -> None:
        self._dev.stop_rx()

    def close(self) -> None:
        self.stop()
        self._dev.close()


class SimulatedSweepSource(SweepSource):
    """Produit de vrais blocs de sweep (en-tête + IQ 8 bits) à partir d'émetteurs simulés.

    Le rythme imite le HackRF (environ 8 GHz/s) ; les salves ne sont visibles que
    si elles tombent pendant le passage du balayage, comme en vrai.
    """

    name = "Simulé"

    def __init__(self, emitters: Optional[list[SimulatedEmitter]] = None, noise_dbfs: float = -40.0,
                 seed: int = 1234, realtime: bool = True):
        super().__init__()
        self.emitters = (default_emitters() + extra_sweep_emitters()) if emitters is None else emitters
        self.noise_dbfs = noise_dbfs
        self.realtime = realtime
        self._rng = np.random.default_rng(seed)
        self._thread: Optional[threading.Thread] = None
        self._stop_flag = threading.Event()
        self.sim_time = 0.0

    def device_info(self) -> DeviceInfo:
        return DeviceInfo(board="Source simulée", firmware="-", serial="-", library="-")

    def block_for(self, freq_hz: int, t: float) -> np.ndarray:
        """Bloc reçu avec l'en-tête ``freq_hz`` à l'instant simulé ``t``."""
        n = analysis_frames(self.plan.fft_size) * self.plan.fft_size
        n = min(SAMPLES_PER_BLOCK, n)
        center = freq_hz + SWEEP_OFFSET_HZ
        fs = SWEEP_SAMPLE_RATE
        tt = t + np.arange(n) / fs
        sigma = 10 ** (self.noise_dbfs / 20) / np.sqrt(2)
        x = (self._rng.standard_normal(n) + 1j * self._rng.standard_normal(n)) * sigma
        gain_db = self.gains.lna_db - 16 + self.gains.vga_db - 20 + (11 if self.gains.amp else 0)
        lna = self.external_lna
        if lna is not None and lna.enabled:  # LNA externe simulé : branché dès que le mode est coché
            gain_db += lna.gain_db
        gain = 10 ** (gain_db / 20)
        for e in self.emitters:
            off = e.freq_hz - center
            if abs(off) >= fs / 2:
                continue
            if e.burst_period_s > 0 and (t % e.burst_period_s) >= e.burst_length_s:
                continue
            phase = 2 * np.pi * off * tt
            if e.fm_dev_hz:
                phase = phase + (e.fm_dev_hz / e.fm_rate_hz) * np.sin(2 * np.pi * e.fm_rate_hz * tt)
            x = x + 10 ** (e.level_dbfs / 20) * np.exp(1j * phase)
        return make_block(freq_hz, x * gain)

    def sweep_headers(self) -> list[int]:
        """Fréquences d'en-tête d'un balayage complet, dans l'ordre du mode INTERLEAVED."""
        heads = []
        for lo, hi in self.plan.ranges_mhz:
            for f in range(lo * 1_000_000, hi * 1_000_000, TUNE_STEP_MHZ * 1_000_000):
                heads += [f, f + SEGMENT_HZ]
        return heads

    def generate(self, sweeps: int = 1) -> None:
        """Produit ``sweeps`` balayages d'un coup (tests), plus le début du suivant."""
        heads = self.sweep_headers()
        dt = NOMINAL_STEP_SECONDS / 2
        blocks = []
        for _ in range(sweeps):
            for f in heads:
                blocks.append(self.block_for(f, self.sim_time))
                self.sim_time += dt
        blocks.append(self.block_for(heads[0], self.sim_time))  # clôt le dernier balayage
        self.assembler.feed(np.concatenate(blocks))

    def _run(self) -> None:
        heads = self.sweep_headers()
        dt = NOMINAL_STEP_SECONDS / 2
        i = 0
        t0 = time.monotonic()
        self.sim_time = 0.0
        while not self._stop_flag.is_set():
            chunk = []
            for _ in range(BLOCKS_PER_TRANSFER):
                chunk.append(self.block_for(heads[i % len(heads)], self.sim_time))
                self.sim_time += dt
                i += 1
            self._push(np.concatenate(chunk))
            if self.realtime:
                ahead = self.sim_time - (time.monotonic() - t0)
                if ahead > 0:
                    self._stop_flag.wait(ahead)

    def _start_device(self) -> None:
        self._stop_flag.clear()
        self._thread = threading.Thread(target=self._run, name="sweep-sim", daemon=True)
        self._thread.start()

    def _stop_device(self) -> None:
        self._stop_flag.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None


def extra_sweep_emitters() -> list[SimulatedEmitter]:
    """Émetteurs ajoutés pour le balayage : salves courtes type GSM et DECT."""
    return [
        # Téléphone GSM 900 en émission : salve de 0,577 ms toutes les 4,615 ms.
        SimulatedEmitter(897.4e6, -35.0, burst_period_s=4.615e-3, burst_length_s=0.577e-3),
        # Base DECT : salve de ~0,4 ms toutes les 10 ms.
        SimulatedEmitter(1897.344e6, -40.0, burst_period_s=10e-3, burst_length_s=0.4e-3),
        # Émetteur continu faible dans la bande VHF (micro « classique »).
        SimulatedEmitter(150.25e6, -55.0),
    ]
