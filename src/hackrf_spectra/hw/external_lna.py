"""Mode « amplificateur faible bruit externe » (LNA en amont du HackRF).

Un LNA branché entre l'antenne et le HackRF (par exemple 20 dB, 50 MHz–6 GHz, alimenté en
USB) relève tous les niveaux reçus de son gain. Quand le mode est activé, le logiciel
**déduit ce gain** des niveaux affichés, enregistrés et comparés : les niveaux restent ceux
qu'on lirait à l'antenne sans LNA, donc comparables aux habitudes et aux relevés faits sans
LNA (à quelques dB près : le gain réel d'un LNA varie avec la fréquence). Le bruit de fond,
lui, baisse : c'est le but, des signaux faibles invisibles sans LNA apparaissent.

Le gain est soit une valeur unique (20 dB par défaut, réglable), soit, si on l'a mesuré,
un gain par bande (« 50-1000 22 », « 1000-3000 18 »…), la valeur unique servant hors bandes.

Le HackRF voit le niveau AVANT correction : les alertes de saturation se calculent sur ce
niveau brut (``raw``). Réception seule : aucune émission du HackRF n'est possible quand le
mode est activé (le LNA ne laisse passer le signal que dans un sens, et une émission dans
sa sortie pourrait l'abîmer).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from ..mission.antennas import GainBand, bands_text, parse_bands, AntennaProfile

DEFAULT_GAIN_DB = 20.0
MIN_GAIN_DB = 1.0
MAX_GAIN_DB = 40.0
# Puissance d'entrée maximale du HackRF One (documentation officielle : -5 dBm, au-delà
# risque de dommage permanent). Avec le LNA, la limite à l'antenne baisse d'autant.
HACKRF_MAX_INPUT_DBM = -5.0
# Gain IF interne retiré à l'activation (pas de 8 dB du HackRF) : point de départ, réglable.
IF_GAIN_REDUCTION_DB = 16

TX_BLOCKED = ("Mode amplificateur faible bruit (LNA externe) activé : le HackRF n'émet pas. "
              "Débranchez le LNA (antenne directement sur le HackRF) puis décochez le mode "
              "dans « Gains » avant toute émission.")


@dataclass
class ExternalLna:
    enabled: bool = False
    gain_db: float = DEFAULT_GAIN_DB
    bands: list[GainBand] = field(default_factory=list)

    # -- gains -------------------------------------------------------------------
    def gains(self, freqs_hz: np.ndarray) -> np.ndarray:
        """Gain du LNA à chaque fréquence (0 si le mode est coupé)."""
        freqs_hz = np.asarray(freqs_hz, dtype=np.float64)
        if not self.enabled:
            return np.zeros(freqs_hz.shape)
        out = np.full(freqs_hz.shape, float(self.gain_db))
        if self.bands:
            measured = AntennaProfile("LNA", list(self.bands)).gains(freqs_hz)
            out = np.where(np.isfinite(measured), measured, out)
        return out

    def gain_at(self, freq_hz: float) -> float:
        return float(self.gains(np.array([freq_hz]))[0])

    def offsets(self, freqs_hz: np.ndarray) -> Optional[np.ndarray]:
        """Écart à retrancher aux niveaux mesurés (float32), None si rien à corriger."""
        if not self.enabled:
            return None
        return self.gains(freqs_hz).astype(np.float32)

    def max_antenna_dbm(self, freq_hz: Optional[float] = None) -> float:
        """Niveau à l'antenne au-delà duquel le HackRF dépasse sa puissance d'entrée maximale."""
        g = self.gain_at(freq_hz) if freq_hz is not None else (max([self.gain_db] + [b.gain_db for b in self.bands])
                                                              if self.enabled else 0.0)
        return HACKRF_MAX_INPUT_DBM - g

    # -- textes --------------------------------------------------------------------
    def bands_text(self) -> str:
        return bands_text(AntennaProfile("LNA", list(self.bands))) if self.bands else ""

    def set_bands_text(self, text: str) -> None:
        """Gain mesuré par bande (une par ligne) ; lève ValueError si une ligne est fausse."""
        bands = parse_bands(text)
        for b in bands:
            if not MIN_GAIN_DB <= b.gain_db <= MAX_GAIN_DB:
                raise ValueError(f"gain {b.gain_db:g} dB hors de {MIN_GAIN_DB:g}–{MAX_GAIN_DB:g} dB")
        self.bands = bands

    def describe(self) -> str:
        if not self.enabled:
            return ""
        txt = f"LNA externe {self.gain_db:g} dB".replace(".", ",")
        if self.bands:
            txt += " (gain mesuré par bande)"
        return txt + " déduit des niveaux"

    def to_settings(self) -> dict:
        """Ce qui est noté dans les réglages d'un relevé (valeurs simples : format d'échange Intelliris)."""
        d = {"lnaExterneGainDb": round(float(self.gain_db), 1), "niveauxRamenesAntenne": True}
        if self.bands:
            d["lnaExterneBandes"] = " ; ".join(self.bands_text().splitlines())
        return d

    # -- réglages persistants ----------------------------------------------------
    def load(self, s) -> None:
        # Comme l'ampli RF interne, le mode n'est jamais réactivé seul au démarrage : on
        # vérifie d'abord que le LNA est bien branché.
        self.enabled = False
        try:
            self.gain_db = min(MAX_GAIN_DB, max(MIN_GAIN_DB, float(s.value("external_lna/gain_db", DEFAULT_GAIN_DB))))
        except (TypeError, ValueError):
            self.gain_db = DEFAULT_GAIN_DB
        try:
            self.set_bands_text(str(s.value("external_lna/bands", "") or ""))
        except ValueError:
            self.bands = []

    def save(self, s) -> None:
        s.setValue("external_lna/gain_db", float(self.gain_db))
        s.setValue("external_lna/bands", self.bands_text())


def internal_gains_with_lna(lna_if_db: int, amp: bool) -> tuple[int, bool, str]:
    """Gains internes conseillés à l'activation du LNA externe : ampli RF coupé, IF baissé.

    Renvoie (gain IF, ampli RF, explication). Le gain IF reste un multiple de 8 dB.
    """
    new_if = max(0, (int(lna_if_db) // 8) * 8 - IF_GAIN_REDUCTION_DB)
    parts = []
    if amp:
        parts.append("ampli RF interne (+11 dB) coupé")
    if new_if != lna_if_db:
        parts.append(f"gain LNA (IF) {lna_if_db} → {new_if} dB")
    msg = ("LNA externe : " + ", ".join(parts) + " pour limiter la saturation (remontez-les si les signaux "
           "restent faibles).") if parts else ""
    return new_if, False, msg
