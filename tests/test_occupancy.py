"""Émetteurs intermittents : maintien du maximum, occupation, rafales, classement."""

import os

import numpy as np
import pytest

from hackrf_spectra.dsp.occupancy import (CLASS_CONTINUOUS, CLASS_INTERMITTENT, CLASS_PERIODIC, CLASS_RUNNING,
                                          CLASS_SINGLE, OccupancyMonitor, classify)

FREQS = np.linspace(430e6, 440e6, 2001)          # cases de 5 kHz
CONT, PERIODIC, RANDOM, ONCE = 431e6, 433.92e6, 436e6, 438.5e6


def _frame(rng, present: dict[float, float]) -> np.ndarray:
    db = -90 + rng.normal(0, 1.0, FREQS.size)
    for f, level in present.items():
        i = int(np.argmin(np.abs(FREQS - f)))
        db[i - 3:i + 4] = level - 3
        db[i] = level
    return db.astype(np.float32)


def _run(seconds=600, dt=0.5):
    rng = np.random.default_rng(0)
    m = OccupancyMonitor(threshold_db=10.0, gap_s=1.5)
    random_on = set(rng.choice(np.arange(int(seconds / dt)), 12, replace=False).tolist())
    for k in range(int(seconds / dt)):
        t = k * dt
        present = {CONT: -40.0}
        if (t % 60) < 3:                        # 3 s toutes les minutes
            present[PERIODIC] = -55.0
        if k in random_on:                      # 12 rafales isolées irrégulières
            present[RANDOM] = -60.0
        if 200 <= t < 205:                      # une seule salve de 5 s, plus forte
            present[ONCE] = -30.0
        m.feed(FREQS, _frame(rng, present), 1_000_000.0 + t)
    return m


def test_classification_of_continuous_periodic_random_and_single():
    m = _run()
    by_freq = {round(s.freq_hz / 1e6, 2): s for s in m.summaries()}
    cont, per, rnd, once = (by_freq[round(f / 1e6, 2)] for f in (CONT, PERIODIC, RANDOM, ONCE))
    assert cont.classification == CLASS_CONTINUOUS and cont.occupancy > 0.99 and cont.bursts == 1
    assert per.classification == CLASS_PERIODIC and per.bursts == 10
    assert per.period_s == pytest.approx(60, abs=0.6) and per.mean_burst_s == pytest.approx(2.5, abs=0.6)
    assert per.occupancy == pytest.approx(0.05, abs=0.01)
    assert rnd.classification == CLASS_INTERMITTENT and rnd.bursts >= 10
    assert once.classification == CLASS_SINGLE and once.bursts == 1 and once.max_db == pytest.approx(-30)
    assert once.mean_burst_s == pytest.approx(4.5, abs=0.6)
    # Intermittents en tête de liste, continu en dernier.
    order = [s.classification for s in m.summaries()]
    assert order[0] == CLASS_SINGLE and order[-1] == CLASS_CONTINUOUS
    assert len(m.summaries()) == 4      # pas de fausse détection dans le bruit


def test_max_hold_and_occupancy_curve():
    m = _run(seconds=120)
    i = int(np.argmin(np.abs(FREQS - PERIODIC)))
    assert m.max_hold[i] == pytest.approx(-55)
    occ = m.occupancy_curve()
    assert occ[int(np.argmin(np.abs(FREQS - CONT)))] == pytest.approx(1.0)
    assert occ[i] == pytest.approx(0.05, abs=0.01)
    assert occ[100] == 0.0


def test_short_absence_does_not_split_burst_and_range_change_resets():
    rng = np.random.default_rng(1)
    m = OccupancyMonitor(gap_s=2.0)
    pattern = [1, 1, 0, 1, 1, 0, 0, 0, 0, 0, 0, 1]   # trou d'une image (0,5 s) puis de 3 s
    for k, on in enumerate(pattern):
        m.feed(FREQS, _frame(rng, {PERIODIC: -50.0} if on else {}), k * 0.5)
    e = m.emitters[0]
    assert e.bursts == 2 and e.burst_lengths == [pytest.approx(2.0)]   # de 0 à 2 s, trou compris
    m.feed(FREQS[:1000], np.full(1000, -90, np.float32), 10.0)
    assert m.frames == 1 and not m.emitters


def test_classify_needs_enough_observation():
    assert classify(0.1, 3, np.array([60.0, 60.0]), observed_s=10) == CLASS_RUNNING
    assert classify(0.1, 3, np.array([60.0, 61.0]), observed_s=200) == CLASS_PERIODIC
    assert classify(0.1, 3, np.array([20.0, 100.0]), observed_s=200) == CLASS_INTERMITTENT


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_panel_feeds_only_when_observing_and_exports(tmp_path):
    _app()
    import shiboken6

    from hackrf_spectra.ui.intermittent_panel import IntermittentPanel

    clock = {"t": 1_000_000.0}
    panel = IntermittentPanel(mission_info=lambda: (tmp_path, "Salle 1"), clock=lambda: clock["t"])
    rng = np.random.default_rng(2)
    panel.feed(FREQS, _frame(rng, {CONT: -40.0}))
    assert panel.monitor.frames == 0
    panel.observe_button.setChecked(True)
    for k in range(200):
        clock["t"] += 0.5
        panel.feed(FREQS, _frame(rng, {CONT: -40.0, ONCE: -30.0} if 50 <= k < 55 else {CONT: -40.0}))
    panel.update_view()
    assert panel.table.rowCount() == 2 and panel.table.item(0, 1).text() == CLASS_SINGLE
    tuned = []
    panel.tune_requested.connect(tuned.append)
    panel._on_double_click(0, 0)
    assert tuned and tuned[0] == pytest.approx(ONCE, abs=10e3)
    path = panel.export()
    assert path.parent == tmp_path and path.name.startswith("intermittents_Salle_1_")
    text = path.read_text(encoding="utf-8-sig")
    assert "Salve unique" in text and "438,5000" in text and "# Images;200" in text
    panel.clear()
    assert panel.table.rowCount() == 0 and panel.monitor.frames == 0
    shiboken6.delete(panel.widget)
