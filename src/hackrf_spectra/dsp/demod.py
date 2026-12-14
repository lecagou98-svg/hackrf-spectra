"""Extraction d'un canal et démodulation AM, FM étroite, FM large, USB, LSB.

Chaîne de traitement (réception seule) :

1. ``Channelizer`` : décalage en fréquence, filtrage et décimation en une seule
   opération, par FFT à recouvrement (overlap-save). Le flux de 2 à 20 Msps est
   ramené à environ 48 kHz (voix) ou 250 kHz (FM large).
2. ``StreamFir`` : filtre de bande passante du canal (complexe pour la BLU).
3. Démodulation, puis ``Resampler`` vers 48 kHz pour la carte son.

Le niveau du canal est mesuré en dBFS après le filtre de bande passante :
une porteuse pure à pleine échelle dans le canal vaut 0 dBFS, comme sur le spectre.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional

import numpy as np
from scipy import fft as sfft
from scipy import signal

AUDIO_RATE = 48_000
NARROW_RATE = 48_000      # débit minimal après décimation pour AM, FM étroite, BLU
WIDE_RATE = 240_000       # débit minimal pour la FM large
CHANNELIZER_MIN_FFT = 32_768
SQUELCH_OFF_DB = -150.0
SQUELCH_HYSTERESIS_DB = 1.5
BEEP_LOW_HZ = 400.0       # même plage que l'application Level du PortaPack
BEEP_HIGH_HZ = 2600.0
BEEP_SPAN_DB = 40.0       # le bip passe de 400 à 2600 Hz sur 40 dB au-dessus du seuil
FM_DEEMPHASIS_S = 50e-6   # Europe


@dataclass(frozen=True)
class Mode:
    key: str
    label: str
    bandwidth_hz: float      # valeur par défaut
    min_bw_hz: float
    max_bw_hz: float
    step_hz: float           # pas d'accord conseillé
    audio: bool = True


MODES = (
    Mode("SPEC", "Niveau seul (sans son)", 12_500, 1_000, 200_000, 12_500, audio=False),
    Mode("AM", "AM", 10_000, 2_000, 30_000, 5_000),
    Mode("NFM", "FM étroite", 12_500, 5_000, 30_000, 12_500),
    Mode("WFM", "FM large (radio)", 180_000, 100_000, 200_000, 100_000),
    Mode("USB", "BLU supérieure (USB)", 2_700, 1_500, 4_000, 1_000),
    Mode("LSB", "BLU inférieure (LSB)", 2_700, 1_500, 4_000, 1_000),
)
MODE_BY_KEY = {m.key: m for m in MODES}
SSB_LOW_CUT_HZ = 100.0


@dataclass
class ListenSettings:
    mode: str = "SPEC"
    listen_hz: float = 100e6
    bandwidth_hz: float = 12_500
    squelch_db: float = SQUELCH_OFF_DB
    volume: float = 0.3          # 0 à 1
    beep: bool = False           # remplace le son par un bip dont la hauteur suit le niveau
    beep_threshold_db: float = -70.0


def _pow2_at_least(n: float) -> int:
    return 1 << max(0, int(np.ceil(np.log2(max(1.0, n)))))


def smooth_decimation(limit: int) -> int:
    """Plus grand entier <= limit dont les facteurs premiers sont 2, 3, 5 ou 7 (FFT rapides)."""
    for d in range(max(1, int(limit)), 0, -1):
        n = d
        for p in (2, 3, 5, 7):
            while n % p == 0:
                n //= p
        if n == 1:
            return d
    return 1


def lowpass_taps(numtaps: int, cutoff: float, rate: float) -> np.ndarray:
    """Passe-bas à phase linéaire (fenêtre de Kaiser, ~70 dB de réjection)."""
    cutoff = min(cutoff, 0.499 * rate)
    return signal.firwin(numtaps, cutoff, window=("kaiser", 7.0), fs=rate)


def taps_for_transition(rate: float, transition_hz: float, minimum: int = 31, maximum: int = 4095) -> int:
    """Nombre de coefficients (impair) pour une zone de transition donnée (Kaiser β=7)."""
    n = int(np.ceil(4.6 * rate / max(transition_hz, 1.0)))
    n = max(minimum, min(maximum, n))
    return n | 1


class StreamFir:
    """Filtre FIR appliqué à un flux découpé en blocs (FFT à recouvrement, avec mémoire)."""

    def __init__(self, taps: np.ndarray):
        taps = np.asarray(taps)
        self.ntaps = taps.size
        self.nfft = max(1024, _pow2_at_least(4 * self.ntaps))
        self.block = self.nfft - self.ntaps + 1
        dtype = np.complex64
        self._H = sfft.fft(taps.astype(np.complex128), self.nfft).astype(dtype)
        self._real = not np.iscomplexobj(taps)
        self._hist = np.zeros(self.ntaps - 1, dtype=dtype)

    def reset(self) -> None:
        self._hist[:] = 0

    def process(self, x: np.ndarray) -> np.ndarray:
        real_in = not np.iscomplexobj(x)
        buf = np.concatenate((self._hist, x.astype(np.complex64, copy=False)))
        k = self.ntaps - 1
        out = np.empty(x.size, dtype=np.complex64)
        pos = 0
        while pos < x.size:
            n = min(self.block, x.size - pos)
            seg = buf[pos:pos + k + n]
            y = sfft.ifft(sfft.fft(seg, self.nfft) * self._H)
            out[pos:pos + n] = y[k:k + n]
            pos += n
        if k:
            self._hist = buf[buf.size - k:].copy()
        if real_in and self._real:
            return out.real.astype(np.float32)
        return out


class Channelizer:
    """Décalage + filtrage + décimation par un facteur entier, par FFT à recouvrement.

    Pour chaque bloc de ``N`` échantillons, on garde les ``M = N / D`` cases de la FFT
    autour du canal, on les multiplie par la réponse d'un passe-bas, et une FFT
    inverse de taille ``M`` donne directement le canal décimé par ``D``. Le décalage
    résiduel (inférieur à une case) est corrigé ensuite à bas débit.
    """

    def __init__(self, sample_rate: float, decimation: int, offset_hz: float = 0.0):
        self.fs = float(sample_rate)
        self.D = int(decimation)
        self.out_rate = self.fs / self.D
        self.M = max(64, _pow2_at_least(CHANNELIZER_MIN_FFT / self.D))
        self.N = self.M * self.D
        self.P = self.N // 4                   # recouvrement = longueur du filtre - 1
        self.L = self.N - self.P               # nouveaux échantillons par bloc
        h = lowpass_taps(self.P + 1, 0.4 * self.out_rate, self.fs)
        H = sfft.fft(h, self.N)
        self._rel = np.fft.fftfreq(self.M, 1.0 / self.M).astype(np.int64)  # 0..M/2-1, -M/2..-1
        self._Hsel = (H[self._rel % self.N] / self.D).astype(np.complex64)
        self.reset()
        self.set_offset(offset_hz)

    def reset(self) -> None:
        self._buf = np.zeros(self.P, dtype=np.complex64)
        self._n0 = -self.P        # indice global du premier échantillon de _buf
        self._q = 0               # indice global du prochain échantillon de sortie

    def set_offset(self, offset_hz: float) -> None:
        self.offset_hz = float(offset_hz)
        self.k0 = int(round(self.offset_hz * self.N / self.fs))
        self._idx = (self.k0 + self._rel) % self.N
        self._residual = self.offset_hz - self.k0 * self.fs / self.N

    def process(self, x: np.ndarray) -> np.ndarray:
        buf = np.concatenate((self._buf, x.astype(np.complex64, copy=False)))
        outs = []
        start = 0
        skip = self.P // self.D
        while buf.size - start >= self.N:
            n0 = self._n0 + start
            X = sfft.fft(buf[start:start + self.N])
            y = sfft.ifft(X[self._idx] * self._Hsel)[skip:]
            # Le décalage par cases est relatif au début du bloc : on rattache la phase
            # au temps global pour que les blocs se raccordent sans saut.
            y *= np.complex64(np.exp(-2j * np.pi * ((self.k0 * n0) % self.N) / self.N))
            outs.append(y)
            start += self.L
        self._buf = buf[start:].copy()
        self._n0 += start
        if not outs:
            return np.zeros(0, dtype=np.complex64)
        y = np.concatenate(outs)
        if self._residual != 0.0:
            q = self._q + np.arange(y.size, dtype=np.float64)
            cycles = np.mod(self._residual / self.out_rate * q, 1.0)
            y *= np.exp(-2j * np.pi * cycles).astype(np.complex64)
        self._q += y.size
        return y.astype(np.complex64, copy=False)


class Resampler:
    """Changement de débit quelconque (ex. 48 077 → 48 000 Hz), avec mémoire entre blocs."""

    def __init__(self, rate_in: float, rate_out: float, cutoff_hz: Optional[float] = None,
                 phases: int = 128):
        self.rate_in, self.rate_out = float(rate_in), float(rate_out)
        self.step = self.rate_in / self.rate_out
        self.K = int(16 * max(2, np.ceil(self.step)))      # coefficients par phase (pair)
        self.phases = phases
        fc = cutoff_hz if cutoff_hz is not None else 0.45 * min(self.rate_in, self.rate_out)
        fc = min(fc, 0.49 * min(self.rate_in, self.rate_out)) / self.rate_in   # cycles/échantillon
        half = self.K // 2
        j = np.arange(self.K) - half + 1                     # -K/2+1 .. K/2
        frac = np.arange(phases + 1) / phases
        d = j[None, :] - frac[:, None]
        w = np.kaiser(2 * self.K + 1, 7.0)
        win = np.interp(d, np.linspace(-self.K, self.K, 2 * self.K + 1), w)
        table = 2 * fc * np.sinc(2 * fc * d) * win
        table /= table.sum(axis=1, keepdims=True)
        self._table = table.astype(np.float32)
        self._offsets = j
        self.reset()

    def reset(self) -> None:
        self._hist = np.zeros(self.K, dtype=np.float32)
        self._t = float(self.K // 2 - 1)

    def process(self, x: np.ndarray) -> np.ndarray:
        buf = np.concatenate((self._hist, x.astype(np.float32, copy=False)))
        last = buf.size - 1 - self.K // 2      # plus grand indice entier utilisable
        if self._t > last:
            n_out = 0
        else:
            n_out = int(np.floor((last - self._t) / self.step)) + 1
        ts = self._t + self.step * np.arange(n_out, dtype=np.float64)
        if n_out:
            i = np.floor(ts).astype(np.int64)
            p = np.rint((ts - i) * self.phases).astype(np.int64)
            y = np.einsum("ij,ij->i", buf[i[:, None] + self._offsets[None, :]], self._table[p])
        else:
            y = np.zeros(0, dtype=np.float32)
        t_next = self._t + self.step * n_out
        drop = buf.size - self.K
        self._hist = buf[drop:].copy()
        self._t = t_next - drop
        return y.astype(np.float32, copy=False)


def channel_level_db(z: np.ndarray) -> float:
    if z.size == 0:
        return float("nan")
    p = float(np.mean(z.real.astype(np.float64) ** 2 + z.imag.astype(np.float64) ** 2))
    return 10 * np.log10(p + 1e-20)


@dataclass
class DemodOutput:
    audio: np.ndarray            # float32, AUDIO_RATE
    level_db: float              # niveau du canal (dBFS), nan si rien de traité
    squelch_open: bool
    in_band: bool


class Demodulator:
    """Démodule un canal à partir d'un flux IQ continu (blocs successifs)."""

    def __init__(self, sample_rate: float, center_hz: float, settings: Optional[ListenSettings] = None):
        self.sample_rate = float(sample_rate)
        self.center_hz = float(center_hz)
        self.settings = settings or ListenSettings()
        self._build()

    # -- configuration ------------------------------------------------------------
    @property
    def mode(self) -> Mode:
        return MODE_BY_KEY.get(self.settings.mode, MODES[0])

    @property
    def offset_hz(self) -> float:
        return self.settings.listen_hz - self.center_hz

    @property
    def in_band(self) -> bool:
        """Le canal entier doit tenir dans la zone utile (80 %) de la bande reçue."""
        bw = self._bandwidth()
        return abs(self.offset_hz) + bw / 2 <= 0.4 * self.sample_rate

    def _bandwidth(self) -> float:
        m = self.mode
        return float(min(max(self.settings.bandwidth_hz, m.min_bw_hz), m.max_bw_hz))

    def _build(self) -> None:
        m, bw = self.mode, self._bandwidth()
        wide = bw > 30_000
        target = WIDE_RATE if wide else NARROW_RATE
        decim = smooth_decimation(self.sample_rate // target)
        self.chan = Channelizer(self.sample_rate, decim, self.offset_hz)
        fs1 = self.chan.out_rate
        self.if_rate = fs1
        # Filtre de bande passante (complexe pour la BLU : une seule bande latérale).
        transition = max(200.0, 0.15 * bw)
        n = taps_for_transition(fs1, transition)
        if m.key in ("USB", "LSB"):
            width = bw - SSB_LOW_CUT_HZ
            center = SSB_LOW_CUT_HZ + width / 2
            if m.key == "LSB":
                center = -center
            proto = lowpass_taps(n, width / 2, fs1)
            taps = proto * np.exp(2j * np.pi * center / fs1 * (np.arange(n) - (n - 1) / 2))
        else:
            taps = lowpass_taps(n, bw / 2, fs1)
        self.band = StreamFir(taps)
        # Audio
        if m.key == "WFM":
            audio_cut = 15_000.0
        elif m.key == "NFM":
            audio_cut = min(4_000.0, bw / 2)
        elif m.key == "AM":
            audio_cut = min(5_000.0, bw / 2)
        else:
            audio_cut = bw
        self.audio_lp = StreamFir(lowpass_taps(taps_for_transition(fs1, 1_500.0 if wide else 500.0),
                                               audio_cut, fs1).astype(np.float32))
        self.resampler = Resampler(fs1, AUDIO_RATE, cutoff_hz=min(audio_cut * 1.1, 0.45 * AUDIO_RATE))
        a = np.exp(-1.0 / (fs1 * FM_DEEMPHASIS_S))
        self._deemph = ([1 - a], [1, -a])
        self._deemph_zi = np.zeros(1)
        r = np.exp(-2 * np.pi * 30.0 / fs1)    # suppression du continu, coupure ~30 Hz
        self._dcblock = ([1, -1], [1, -r])
        self._dc_zi = np.zeros(1)
        self._last = np.complex64(0)
        self._carrier = 0.0
        self._agc = 0.0
        self._sq_open = False
        self._beep_phase = 0.0
        self._built = (self.sample_rate, m.key, bw)

    def configure(self, sample_rate: float, center_hz: float, settings: ListenSettings) -> None:
        """Applique de nouveaux réglages ; ne reconstruit la chaîne que si nécessaire."""
        self.sample_rate = float(sample_rate)
        self.center_hz = float(center_hz)
        self.settings = replace(settings)
        bw = self._bandwidth()
        if self._built != (self.sample_rate, self.mode.key, bw):
            self._build()
        else:
            self.chan.set_offset(self.offset_hz)

    def reset(self) -> None:
        """Après une coupure du flux (changement de fréquence…)."""
        self._build()

    # -- traitement ---------------------------------------------------------------
    def process(self, iq: np.ndarray) -> DemodOutput:
        s = self.settings
        if not self.in_band:
            n_audio = int(round(iq.size / self.sample_rate * AUDIO_RATE))
            return DemodOutput(np.zeros(n_audio, np.float32), float("nan"), False, False)
        z = self.band.process(self.chan.process(iq))
        level = channel_level_db(z)
        if z.size == 0:
            return DemodOutput(np.zeros(0, np.float32), level, self._sq_open, True)
        # Squelch avec hystérésis.
        if s.squelch_db <= SQUELCH_OFF_DB:
            self._sq_open = True
        elif self._sq_open:
            self._sq_open = level >= s.squelch_db - SQUELCH_HYSTERESIS_DB
        else:
            self._sq_open = level >= s.squelch_db
        a = self._demod(z)
        a = self.resampler.process(self.audio_lp.process(a))
        if s.beep:
            a = self._beep(a.size, level)
        elif not self.mode.audio or not self._sq_open:
            a = np.zeros_like(a)
        a = np.clip(a * float(s.volume), -1.0, 1.0).astype(np.float32)
        return DemodOutput(a, level, self._sq_open, True)

    def _demod(self, z: np.ndarray) -> np.ndarray:
        key = self.mode.key
        fs1 = self.if_rate
        if key in ("NFM", "WFM"):
            prev = np.concatenate(([self._last], z[:-1]))
            self._last = z[-1]
            dphi = np.angle(z * np.conj(prev)).astype(np.float32)
            dev = 75_000.0 if key == "WFM" else 5_000.0
            a = dphi * (fs1 / (2 * np.pi * dev))
            if key == "WFM":
                a, self._deemph_zi = signal.lfilter(*self._deemph, a, zi=self._deemph_zi)
            a = a.astype(np.float32)
        elif key == "AM":
            env = np.abs(z).astype(np.float32)
            mean = float(np.mean(env))
            self._carrier = mean if self._carrier <= 0 else 0.8 * self._carrier + 0.2 * mean
            a = env / max(self._carrier, 1e-9) - 1.0
        elif key in ("USB", "LSB"):
            a = z.real.astype(np.float32)
            peak = float(np.max(np.abs(a)))
            # CAG : attaque immédiate, relâchement d'environ 20 dB/s.
            decay = 10 ** (-20 / 20 * a.size / fs1)
            self._agc = max(peak, self._agc * decay)
            a = a * (0.5 / max(self._agc, 1e-6))
        else:  # SPEC : pas d'audio
            return np.zeros(z.size, np.float32)
        a, self._dc_zi = signal.lfilter(*self._dcblock, a, zi=self._dc_zi)
        return np.asarray(a, dtype=np.float32) * 0.5

    def _beep(self, n: int, level: float) -> np.ndarray:
        """Bip dont la hauteur monte de 400 à 2600 Hz avec le niveau (comme Level)."""
        f = beep_frequency(level, self.settings.beep_threshold_db)
        if n == 0 or f is None:
            return np.zeros(n, np.float32)
        ph = self._beep_phase + 2 * np.pi * f / AUDIO_RATE * np.arange(1, n + 1)
        self._beep_phase = float(ph[-1] % (2 * np.pi))
        return (0.5 * np.sin(ph)).astype(np.float32)


def beep_frequency(level_db: float, threshold_db: float) -> Optional[float]:
    """Hauteur du bip pour un niveau donné (None sous le seuil)."""
    if not np.isfinite(level_db) or level_db < threshold_db:
        return None
    frac = min(1.0, (level_db - threshold_db) / BEEP_SPAN_DB)
    return BEEP_LOW_HZ + frac * (BEEP_HIGH_HZ - BEEP_LOW_HZ)
