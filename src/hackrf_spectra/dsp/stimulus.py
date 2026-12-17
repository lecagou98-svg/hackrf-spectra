"""Sons de stimulation acoustique : réveiller les micros à déclenchement par la voix (VOX).

Un micro VOX sort de veille quand le niveau sonore dépasse un seuil, en général dans la
bande de la parole (300–3400 Hz). Le PC joue un son pendant que le balayage tourne ; si
un micro caché se met à émettre, il apparaît en rouge dans la comparaison.

Tout est calculé ici, sans carte son, pour pouvoir être testé.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

RATE = 48_000
FADE_S = 0.02  # montée et descente pour éviter les clics

KIND_TONE = "Tonalité fixe"
KIND_SIREN = "Sirène (balayage 300–3400 Hz)"
KIND_BABBLE = "Brouhaha de parole (bruit modulé comme la voix)"
KIND_PINK = "Bruit rose"
KIND_FILE = "Fichier WAV (voix enregistrée, musique…)"
KINDS = (KIND_BABBLE, KIND_TONE, KIND_SIREN, KIND_PINK, KIND_FILE)


@dataclass
class StimulusSettings:
    kind: str = KIND_BABBLE
    tone_hz: float = 1000.0
    volume: float = 0.5          # 0 à 1, appliqué au signal normalisé
    duration_s: float = 60.0     # durée totale de la séance
    burst_on_s: float = 0.0      # 0 = continu ; sinon salves de burst_on_s…
    burst_off_s: float = 0.0     # …séparées de burst_off_s de silence
    wav_path: str = ""

    def describe(self) -> str:
        what = self.kind.split(" (")[0]
        if self.kind == KIND_TONE:
            what += f" {self.tone_hz:g} Hz"
        elif self.kind == KIND_FILE:
            what += f" {Path(self.wav_path).name}"
        rhythm = ("continu" if self.burst_on_s <= 0
                  else f"salves {self.burst_on_s:g} s / pause {self.burst_off_s:g} s")
        return f"{what}, volume {round(self.volume * 100)} %, {rhythm}, {self.duration_s:g} s"


def read_wav(path: str | Path, rate: int = RATE) -> np.ndarray:
    """Lit un WAV (8, 16, 24, 32 bits ou flottant), en mono, rééchantillonné à ``rate``, crête à 1."""
    from scipy.io import wavfile
    from scipy.signal import resample_poly

    try:
        src_rate, data = wavfile.read(str(path))
    except (ValueError, OSError) as exc:
        raise ValueError(f"Fichier WAV illisible ({exc}). Enregistrez-le en WAV PCM, par exemple avec Audacity.") from exc
    if data.dtype == np.uint8:
        x = (data.astype(np.float32) - 128.0) / 128.0
    elif np.issubdtype(data.dtype, np.integer):
        x = data.astype(np.float32) / float(np.iinfo(data.dtype).max)
    else:
        x = data.astype(np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if x.size == 0:
        raise ValueError("Fichier WAV vide.")
    if src_rate != rate:
        g = np.gcd(int(src_rate), int(rate))
        x = resample_poly(x, rate // g, int(src_rate) // g).astype(np.float32)
    peak = float(np.max(np.abs(x))) or 1.0
    return (x / peak).astype(np.float32)


class StimulusGenerator:
    """Produit le son bloc par bloc (pour le rappel de la carte son), puis du silence.

    ``finished`` passe à vrai après ``duration_s`` secondes de son et de pauses.
    """

    def __init__(self, settings: StimulusSettings, rate: int = RATE, seed: Optional[int] = None,
                 wav: Optional[np.ndarray] = None):
        self.s = settings
        self.rate = rate
        self._n = 0
        self._total = int(max(0.0, settings.duration_s) * rate)
        self._rng = np.random.default_rng(seed)
        self._phase = 0.0
        self._pink_state = np.zeros(3)
        self._wav = wav
        if settings.kind == KIND_FILE and wav is None:
            self._wav = read_wav(settings.wav_path, rate)
        self._fade = max(1, int(FADE_S * rate))

    @property
    def finished(self) -> bool:
        return self._n >= self._total

    @property
    def elapsed_s(self) -> float:
        return min(self._n, self._total) / self.rate

    def _source(self, t: np.ndarray, n: int) -> np.ndarray:
        kind = self.s.kind
        if kind == KIND_TONE:
            f = float(np.clip(self.s.tone_hz, 50.0, 12_000.0))
            ph = self._phase + 2 * np.pi * f * np.arange(n) / self.rate
            self._phase = float((ph[-1] + 2 * np.pi * f / self.rate) % (2 * np.pi)) if n else self._phase
            return np.sin(ph)
        if kind == KIND_SIREN:
            # Balayage logarithmique aller-retour 300 → 3400 Hz en 4 s : couvre toute la bande voix.
            period = 4.0
            u = (t % period) / period
            tri = 1.0 - np.abs(2.0 * u - 1.0)
            f = 300.0 * (3400.0 / 300.0) ** tri
            ph = self._phase + 2 * np.pi * np.cumsum(f) / self.rate
            self._phase = float(ph[-1] % (2 * np.pi)) if n else self._phase
            return np.sin(ph)
        if kind == KIND_PINK:
            return self._pink(n)
        if kind == KIND_BABBLE:
            # Bruit rose limité à 200–4000 Hz, modulé à ~4 syllabes/s comme la parole.
            x = self._pink(n)
            env = 0.5 + 0.5 * np.sin(2 * np.pi * 4.0 * t) * np.sin(2 * np.pi * 0.7 * t + 1.0)
            env = np.clip(env, 0.05, 1.0)
            return self._voice_band(x) * env
        if kind == KIND_FILE and self._wav is not None and self._wav.size:
            idx = (np.arange(self._n, self._n + n)) % self._wav.size
            return self._wav[idx]
        return np.zeros(n)

    def _pink(self, n: int) -> np.ndarray:
        """Bruit rose approché (filtre IIR de J. O. Smith, CCRMA), écrêté à ±1."""
        from scipy.signal import lfilter

        white = self._rng.standard_normal(n)
        b = np.array([0.049922035, -0.095993537, 0.050612699, -0.004408786])
        a = np.array([1.0, -2.494956002, 2.017265875, -0.522189400])
        y, self._pink_state = lfilter(b, a, white, zi=self._pink_state)
        return np.clip(y * 3.0, -1.0, 1.0)

    def _voice_band(self, x: np.ndarray) -> np.ndarray:
        from scipy.signal import butter, sosfilt

        if not hasattr(self, "_sos"):
            self._sos = butter(4, [200.0, 4000.0], btype="band", fs=self.rate, output="sos")
            self._sos_zi = np.zeros((self._sos.shape[0], 2))
        y, self._sos_zi = sosfilt(self._sos, x, zi=self._sos_zi)
        return np.clip(y * 2.5, -1.0, 1.0)

    def _gate(self, t: np.ndarray) -> np.ndarray:
        """Enveloppe : fondus aux bords de la séance et des salves."""
        total_s = self._total / self.rate
        f = FADE_S
        g = np.clip(np.minimum(t / f, (total_s - t) / f), 0.0, 1.0)
        on, off = self.s.burst_on_s, self.s.burst_off_s
        if on > 0:
            period = on + max(0.0, off)
            u = t % period
            burst = np.clip(np.minimum(u / f, (on - u) / f), 0.0, 1.0)
            g = g * burst
        return g

    def pull(self, n: int) -> np.ndarray:
        out = np.zeros(n, dtype=np.float32)
        k = max(0, min(n, self._total - self._n))
        if k:
            t = (self._n + np.arange(k)) / self.rate
            sig = self._source(t, k) * self._gate(t)
            out[:k] = np.clip(sig * float(np.clip(self.s.volume, 0.0, 1.0)), -1.0, 1.0)
        self._n += n
        return out


# -- séquences programmables ------------------------------------------------------
KIND_SILENCE = "Silence"
MAX_SEQUENCE_S = 3600.0

# Mot-clé de début de ligne → type de son.
_KEYWORDS = {
    "brouhaha": KIND_BABBLE, "parole": KIND_BABBLE,
    "tonalite": KIND_TONE, "tonalité": KIND_TONE, "ton": KIND_TONE,
    "sirene": KIND_SIREN, "sirène": KIND_SIREN,
    "rose": KIND_PINK, "bruit": KIND_PINK,
    "wav": KIND_FILE, "fichier": KIND_FILE,
    "silence": KIND_SILENCE, "pause": KIND_SILENCE,
}
_WORD = {KIND_BABBLE: "brouhaha", KIND_TONE: "tonalité", KIND_SIREN: "sirène", KIND_PINK: "rose",
         KIND_FILE: "wav", KIND_SILENCE: "silence"}

SEQUENCE_HELP = (
    "Une étape par ligne : son, durée, puis volume, fréquence ou fichier si besoin.\n"
    "Sons : brouhaha, tonalité, sirène, rose, wav, silence. Exemples :\n"
    "  brouhaha 10 s 40 %\n"
    "  tonalité 1000 Hz 5 s 60 %\n"
    "  wav \"C:\\\\sons\\\\voix.wav\" 15 s 70 %\n"
    "  silence 20 s\n"
    "Le texte après # est un commentaire.")

SEQUENCE_PRESETS: dict[str, str] = {
    "Seuil VOX : volume croissant": (
        "# Le volume monte par paliers : le palier où le micro se réveille donne son seuil.\n"
        "brouhaha 8 s 15 %\nsilence 15 s\nbrouhaha 8 s 30 %\nsilence 15 s\n"
        "brouhaha 8 s 50 %\nsilence 15 s\nbrouhaha 8 s 75 %\nsilence 15 s\n"
        "brouhaha 8 s 100 %\nsilence 15 s\n"),
    "Tonalités 300 à 3400 Hz": (
        "# Une tonalité par zone de la bande téléphonique, pour un VOX filtré.\n"
        "tonalité 300 Hz 4 s 60 %\nsilence 6 s\ntonalité 700 Hz 4 s 60 %\nsilence 6 s\n"
        "tonalité 1000 Hz 4 s 60 %\nsilence 6 s\ntonalité 2000 Hz 4 s 60 %\nsilence 6 s\n"
        "tonalité 3400 Hz 4 s 60 %\nsilence 6 s\n"),
    "Conversation intermittente": (
        "# Imite une réunion : prises de parole irrégulières, silences variés.\n"
        "brouhaha 12 s 60 %\nsilence 5 s\nbrouhaha 4 s 70 %\nsilence 25 s\n"
        "brouhaha 20 s 60 %\nsilence 10 s\nsirène 4 s 50 %\nsilence 30 s\n"),
}


@dataclass
class SequenceStep:
    kind: str
    duration_s: float
    volume: float = 0.6
    tone_hz: float = 1000.0
    wav_path: str = ""

    def to_line(self) -> str:
        parts = [_WORD[self.kind]]
        if self.kind == KIND_FILE:
            parts.append(f'"{self.wav_path}"')
        if self.kind == KIND_TONE:
            parts.append(f"{self.tone_hz:g} Hz")
        parts.append(f"{self.duration_s:g} s")
        if self.kind != KIND_SILENCE:
            parts.append(f"{round(self.volume * 100)} %")
        return " ".join(parts).replace(".", ",") if self.kind != KIND_FILE else " ".join(parts)


def parse_sequence(text: str) -> list[SequenceStep]:
    """Lit une séquence (une étape par ligne). Lève ``ValueError`` avec le numéro de ligne."""
    import re
    import shlex

    steps: list[SequenceStep] = []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            tokens = shlex.split(line, posix=False)
        except ValueError:
            raise ValueError(f"Ligne {no} : guillemet non fermé.") from None
        kind = _KEYWORDS.get(tokens[0].lower())
        if kind is None:
            raise ValueError(f"Ligne {no} : son « {tokens[0]} » inconnu (brouhaha, tonalité, sirène, "
                             "rose, wav, silence).")
        rest = " ".join(tokens[1:])
        wav = ""
        if kind == KIND_FILE:
            quoted = [t for t in tokens[1:] if len(t) > 1 and t[0] == t[-1] and t[0] in "\"'"]
            if not quoted:
                raise ValueError(f"Ligne {no} : donnez le fichier entre guillemets.")
            wav = quoted[0][1:-1]
            rest = rest.replace(quoted[0], " ")
        num = r"(\d+(?:[.,]\d+)?)"
        dur = re.search(num + r"\s*s\b", rest)
        if dur is None:
            raise ValueError(f"Ligne {no} : durée manquante (par exemple « 10 s »).")
        duration = float(dur.group(1).replace(",", "."))
        if not 0.1 <= duration <= 600:
            raise ValueError(f"Ligne {no} : durée de 0,1 à 600 s.")
        vol = re.search(num + r"\s*%", rest)
        volume = float(vol.group(1).replace(",", ".")) / 100 if vol else 0.6
        if not 0.0 <= volume <= 1.0:
            raise ValueError(f"Ligne {no} : volume de 0 à 100 %.")
        hz = re.search(num + r"\s*hz\b", rest, flags=re.IGNORECASE)
        tone = float(hz.group(1).replace(",", ".")) if hz else 1000.0
        if kind == KIND_TONE and not 50 <= tone <= 12_000:
            raise ValueError(f"Ligne {no} : fréquence de 50 à 12 000 Hz.")
        steps.append(SequenceStep(kind, duration, volume, tone, wav))
    if not steps:
        raise ValueError("Séquence vide.")
    return steps


def sequence_duration_s(steps: list[SequenceStep], repeat: int = 1) -> float:
    return sum(s.duration_s for s in steps) * max(1, int(repeat))


def describe_sequence(name: str, steps: list[SequenceStep], repeat: int) -> str:
    vols = [s.volume for s in steps if s.kind != KIND_SILENCE]
    vmax = f", volume max {round(max(vols) * 100)} %" if vols else ""
    lines = " | ".join(s.to_line() for s in steps)
    return (f"Séquence « {name} » : {len(steps)} étapes × {max(1, repeat)}{vmax} "
            f"({sequence_duration_s(steps, repeat):g} s) : {lines}")


class SequenceGenerator:
    """Enchaîne les étapes (chacune avec ses fondus), ``repeat`` fois, même interface que
    ``StimulusGenerator`` : ``pull``, ``finished``, ``elapsed_s``."""

    def __init__(self, steps: list[SequenceStep], repeat: int = 1, rate: int = RATE,
                 seed: Optional[int] = None):
        total = sequence_duration_s(steps, repeat)
        if total > MAX_SEQUENCE_S:
            raise ValueError(f"Séquence trop longue : {total:.0f} s (au plus {MAX_SEQUENCE_S:.0f} s).")
        self.steps = list(steps) * max(1, int(repeat))
        self.rate = rate
        self._seed = seed
        self._wavs: dict[str, np.ndarray] = {}
        for s in steps:
            if s.kind == KIND_FILE and s.wav_path not in self._wavs:
                self._wavs[s.wav_path] = read_wav(s.wav_path, rate)
        self._index = -1
        self._current: Optional[StimulusGenerator] = None
        self._done_s = 0.0
        self._n = 0
        self._total = int(round(total * rate))
        self._next()

    def _next(self) -> None:
        if self._current is not None:
            self._done_s += self.steps[self._index].duration_s
        self._index += 1
        if self._index >= len(self.steps):
            self._current = None
            return
        s = self.steps[self._index]
        settings = StimulusSettings(kind=s.kind if s.kind != KIND_SILENCE else KIND_TONE,
                                    tone_hz=s.tone_hz, duration_s=s.duration_s,
                                    volume=0.0 if s.kind == KIND_SILENCE else s.volume,
                                    wav_path=s.wav_path)
        seed = None if self._seed is None else self._seed + self._index
        self._current = StimulusGenerator(settings, self.rate, seed=seed, wav=self._wavs.get(s.wav_path))

    @property
    def finished(self) -> bool:
        return self._current is None

    @property
    def elapsed_s(self) -> float:
        return min(self._n, self._total) / self.rate

    @property
    def step_index(self) -> int:
        return min(self._index, len(self.steps) - 1)

    def pull(self, n: int) -> np.ndarray:
        out = np.zeros(n, dtype=np.float32)
        done = 0
        while done < n and self._current is not None:
            gen = self._current
            left = gen._total - gen._n
            k = min(n - done, left)
            if k > 0:
                out[done:done + k] = gen.pull(k)
                done += k
            if gen.finished:
                self._next()
        self._n += n
        return out
