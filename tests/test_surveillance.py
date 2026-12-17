"""Surveillance automatique : calendrier, journal, énergie et déroulé complet avec la source simulée."""

import csv
import os
import time

import pytest

from hackrf_spectra.hw import power
from hackrf_spectra.mission.surveillance import (PLAN_ALL, PLAN_OVERVIEW, POWER_SLEEP, WAKE_AHEAD_S, Schedule,
                                                 SurveillanceConfig, append_journal, format_duration,
                                                 plan_windows, window_bin_hz)

H = 3600.0


def test_plan_all_is_t6_plus_complement():
    wins = plan_windows(PLAN_ALL)
    assert len(wins) == 36
    assert len(plan_windows("T6")) == 22 and len(plan_windows("4G5G")) == 14
    assert plan_windows(PLAN_OVERVIEW)[0].low_mhz == 1
    assert window_bin_hz(wins[0]) == 25_000
    assert window_bin_hz(plan_windows(PLAN_OVERVIEW)[0]) == 250_000
    with pytest.raises(ValueError):
        plan_windows("rien")


def test_config_checks():
    assert "pièce" in SurveillanceConfig(zone=" ").check()
    cfg = SurveillanceConfig(zone="Bureau", dwell_s=30)
    assert cfg.scan_seconds() == 36 * 30
    assert cfg.check() == ""
    cfg.repeat, cfg.interval_s = True, 600  # plus court qu'un balayage de 18 min
    assert "trop court" in cfg.check()
    cfg.interval_s = 2 * H
    assert "date de fin" in cfg.check()
    cfg.end_ts = 1e9
    assert cfg.check() == ""
    assert SurveillanceConfig.from_json(cfg.to_json() | {"inconnu": 1}) == cfg


def test_single_control():
    cfg = SurveillanceConfig(zone="B", first_delay_s=2 * H)
    s = Schedule(cfg, reference_end=1000.0)
    assert s.next_slot(1000.0) == 0 and s.slot_time(0) == 1000.0 + 2 * H
    assert s.remaining(1000.0) == 1
    s.mark_done(0)
    assert s.next_slot(1e9) is None and s.remaining(1e9) == 0


def test_repeated_controls_until_end():
    cfg = SurveillanceConfig(zone="B", first_delay_s=1 * H, repeat=True, interval_s=4 * H, end_ts=1000 + 13 * H)
    s = Schedule(cfg, reference_end=1000.0)
    # Créneaux : +1 h, +5 h, +9 h, +13 h (fin incluse)
    assert s.remaining(1000.0) == 4
    times = []
    now = 1000.0
    while (n := s.next_slot(now)) is not None:
        times.append(s.slot_time(n) - 1000)
        now = s.slot_time(n) + 60
        s.mark_done(n)
    assert times == [1 * H, 5 * H, 9 * H, 13 * H]


def test_missed_slots_are_run_once_then_cadence_resumes():
    cfg = SurveillanceConfig(zone="B", first_delay_s=1 * H, repeat=True, interval_s=2 * H, end_ts=1000 + 30 * H)
    s = Schedule(cfg, reference_end=1000.0)
    s.mark_done(0)
    # PC resté en veille : on se réveille à +8,5 h, les créneaux +3, +5, +7 sont passés.
    now = 1000 + 8.5 * H
    n = s.next_slot(now)
    assert s.slot_time(n) - 1000 == 7 * H  # un seul contrôle, tout de suite
    s.mark_done(n)
    assert s.slot_time(s.next_slot(now + 600)) - 1000 == 9 * H


def test_missed_end_still_gives_one_last_control():
    cfg = SurveillanceConfig(zone="B", first_delay_s=1 * H, repeat=True, interval_s=2 * H, end_ts=1000 + 5 * H)
    s = Schedule(cfg, reference_end=1000.0)
    s.mark_done(0)
    n = s.next_slot(1000 + 50 * H)
    assert n == 2  # +5 h, le dernier créneau permis
    s.mark_done(n)
    assert s.next_slot(1000 + 50 * H) is None


def test_journal(tmp_path):
    # Heures réalistes : sous Windows, fromtimestamp().astimezone() refuse les dates de 1970.

    append_journal(tmp_path, 1_800_000_000.0, 1_800_000_060.0, "Référence", "Bureau", "x_REF", 4, 0)
    append_journal(tmp_path, 1_800_003_600.0, None, "Contrôle", "Bureau", note="échec : HackRF absent")
    raw = (tmp_path / "surveillance.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and raw.count(b"\xef\xbb\xbf") == 1
    rows = list(csv.reader((tmp_path / "surveillance.csv").read_text(encoding="utf-8-sig").splitlines(),
                           delimiter=";"))
    assert rows[0][0] == "Début" and rows[1][4:7] == ["x_REF", "4", "0"]
    assert rows[2][7] == "échec : HackRF absent"


def test_format_duration():
    assert format_duration(30) == "30 s"
    assert format_duration(18 * 60) == "18 min"
    assert format_duration(4 * H + 300) == "4 h 05 min"


def test_power_helpers():
    # 1970-01-01 = 116 444 736 000 000 000 pas de 100 ns après 1601-01-01.
    assert power.filetime_from_unix(0) == 116_444_736_000_000_000
    assert power.filetime_from_unix(1.5) - power.filetime_from_unix(0) == 15_000_000
    if not power.available():
        assert power.keep_awake(False) == ""
        assert "Windows" in power.keep_awake(True)
        assert "Windows" in power.suspend()
        assert "Windows" in power.WakeTimer().arm(time.time() + 60)


# -- déroulé complet avec l'interface ----------------------------------------------------------

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class FakePower:
    def __init__(self):
        self.calls = []

    def keep_awake(self, on):
        self.calls.append(("awake", on))
        return ""

    def suspend(self):
        self.calls.append(("suspend",))
        return ""


class FakeWake:
    def __init__(self):
        self.armed = []

    def arm(self, ts):
        self.armed.append(ts)
        return ""

    def cancel(self):
        pass

    def close(self):
        pass


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture
def win(tmp_path):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6 import QtCore

    from hackrf_spectra.hw.source import SimulatedEmitter, SimulatedSource
    from hackrf_spectra.hw.sweep_source import SimulatedSweepSource
    from hackrf_spectra.ui.main_window import SOURCE_SIMULATED, MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    settings = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    emitters = [SimulatedEmitter(2437e6, -20.0)]
    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=[]), settings=settings,
                   sweep_source_factory=lambda kind: SimulatedSweepSource(emitters=list(emitters), realtime=False))
    w.source_box.setCurrentText(SOURCE_SIMULATED)
    w.emitters = emitters
    w.mission.new_plain("Essai surveillance", tmp_path)
    yield w, app
    w.close()


def _pump(w, app, seconds=0.4):
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        app.processEvents()
        w.sweep.refresh()
        time.sleep(0.01)


def _run_scan(w, app, ctrl, clock, dwell):
    """Fait avancer un balayage fenêtre par fenêtre jusqu'à sa fin."""
    for _ in range(100):
        if ctrl.state != "balayage":
            return
        _pump(w, app, 0.25)
        clock.t += dwell
        ctrl.tick()
    raise AssertionError("balayage sans fin")


def _controller(w, clock):
    from hackrf_spectra.ui.surveillance_dialog import SurveillanceController

    pw, wake = FakePower(), FakeWake()
    ctrl = SurveillanceController(w, clock=clock, power_api=pw, wake_timer=wake)
    return ctrl, pw, wake


def test_reference_then_repeated_controls_detect_new_emitter(win, monkeypatch):
    w, app = win
    from hackrf_spectra.hw.source import SimulatedEmitter
    from hackrf_spectra.mission import surveillance as surv

    # Deux fenêtres seulement pour garder l'essai court : 2420–2460 MHz.
    wins = surv.plan_windows("T6")[17:19]
    monkeypatch.setattr(surv.SurveillanceConfig, "windows", lambda self: wins)
    clock = Clock()
    ctrl, pw, wake = _controller(w, clock)
    cfg = SurveillanceConfig(zone="Bureau", antenna="Lame 2,4/5/5,8 GHz", dwell_s=5, first_delay_s=2 * H,
                             repeat=True, interval_s=4 * H, end_ts=clock.t + 7 * H)
    assert ctrl.start(cfg) == ""
    assert ctrl.state == "balayage" and w.running and w.sweep_mode
    assert ("awake", True) in pw.calls
    _run_scan(w, app, ctrl, clock, 5)
    m = w.mission.mission
    assert [s.type for s in m.surveys] == ["REFERENCE"]
    assert m.surveys[0].reglages["antenne"] == "Lame 2,4/5/5,8 GHz"
    assert ctrl.state == "attente" and not w.running  # HackRF fermé entre deux balayages
    assert ctrl.next_ts == pytest.approx(clock.t + 2 * H)
    assert not wake.armed  # PC allumé : pas de réveil programmé

    # Un émetteur apparaît pendant l'absence.
    w.emitters.append(SimulatedEmitter(2452.3e6, -25.0))
    clock.t = ctrl.next_ts - 10
    ctrl.tick()
    assert ctrl.state == "attente"
    clock.t += 10
    ctrl.tick()
    assert ctrl.state == "balayage"
    _run_scan(w, app, ctrl, clock, 5)
    ctrl_survey = m.surveys[-1]
    assert ctrl_survey.type == "CONTROLE"
    assert ctrl_survey.reference and ctrl_survey.reference.endswith(".csv")
    news = [s for s in ctrl_survey.signaux if s["statut"] == "SUSPECT"]
    assert any(abs(s["frequenceHz"] - 2452.3e6) < 200e3 for s in news)
    assert not any(abs(s["frequenceHz"] - 2437e6) < 200e3 for s in news)

    # Contrôle suivant 4 h après le premier ; le troisième (+10 h) dépasse la fin (+7 h + référence).
    assert ctrl.next_ts == pytest.approx(ctrl.schedule.slot_time(1))
    clock.t = ctrl.next_ts
    ctrl.tick()
    _run_scan(w, app, ctrl, clock, 5)
    assert ctrl.state == "arret"
    assert [s.type for s in m.surveys] == ["REFERENCE", "CONTROLE", "CONTROLE"]
    assert pw.calls[-1] == ("awake", False)
    rows = (m.folder / "surveillance.csv").read_text(encoding="utf-8-sig").splitlines()
    kinds = [r.split(";")[2] for r in rows[1:]]
    assert kinds == ["Début de surveillance", "Référence", "Contrôle", "Contrôle", "Fin de surveillance"]


def test_sleep_mode_arms_wake_timer_and_suspends(win, monkeypatch):
    w, app = win
    from hackrf_spectra.mission import surveillance as surv

    wins = surv.plan_windows("T6")[17:18]
    monkeypatch.setattr(surv.SurveillanceConfig, "windows", lambda self: wins)
    clock = Clock()
    ctrl, pw, wake = _controller(w, clock)
    cfg = SurveillanceConfig(zone="Salon", dwell_s=5, first_delay_s=3 * H, power=POWER_SLEEP)
    assert ctrl.start(cfg) == ""
    _run_scan(w, app, ctrl, clock, 5)
    assert wake.armed == [pytest.approx(ctrl.next_ts - WAKE_AHEAD_S)]
    assert pw.calls[-1] == ("awake", False)  # la veille est de nouveau permise
    clock.t += 61
    ctrl.tick()
    assert ("suspend",) in pw.calls
    # Réveil : 3 minutes avant l'heure, le PC est retenu éveillé.
    clock.t = ctrl.next_ts - 150
    ctrl.tick()
    assert pw.calls[-1] == ("awake", True)
    ctrl.stop()
    assert ctrl.state == "arret"


def test_existing_reference_and_start_errors(win, monkeypatch):
    w, app = win
    from hackrf_spectra.mission import surveillance as surv

    clock = Clock()
    ctrl, pw, wake = _controller(w, clock)
    cfg = SurveillanceConfig(zone="Cave", dwell_s=5, new_reference=False)
    assert "empreinte" in ctrl.start(cfg)
    assert ctrl.state == "arret"

    # Source qui ne démarre pas : 3 essais espacés de 30 s, puis abandon de la référence.
    wins = surv.plan_windows("T6")[17:18]
    monkeypatch.setattr(surv.SurveillanceConfig, "windows", lambda self: wins)

    def broken(_kind):
        raise ValueError("HackRF introuvable")

    w._sweep_source_factory = broken
    assert ctrl.start(SurveillanceConfig(zone="Cave", dwell_s=5)) == ""
    assert ctrl.state == "attente" and "introuvable" in ctrl.history[-1]
    for _ in range(2):
        clock.t += 31
        ctrl.tick()
    assert ctrl.state == "arret"
    assert not w.running and w.start_button.text() == "Démarrer"


def test_dialog_builds_config(win):
    w, app = win
    dlg = w.show_surveillance()
    dlg.zone_box.setEditText("Bureau")
    dlg.delay_h.setValue(2)
    dlg.delay_m.setValue(30)
    dlg.repeat_check.setChecked(True)
    dlg.interval_spin.setValue(6)
    cfg = dlg.config()
    assert cfg.first_delay_s == 2.5 * H and cfg.interval_s == 6 * H and cfg.repeat
    assert cfg.end_ts is not None and cfg.plan == PLAN_ALL
    assert "18 min" in dlg.summary.text()
    dlg.close()


def test_reception_cut_during_scan_keeps_partial_survey(win, monkeypatch):
    w, app = win
    from hackrf_spectra.mission import surveillance as surv

    wins = surv.plan_windows("T6")[17:19]
    monkeypatch.setattr(surv.SurveillanceConfig, "windows", lambda self: wins)
    clock = Clock()
    ctrl, pw, wake = _controller(w, clock)
    assert ctrl.start(SurveillanceConfig(zone="Bureau", dwell_s=5, first_delay_s=H)) == ""
    _pump(w, app, 0.3)
    w.stop_unattended()  # HackRF débranché : la réception s'arrête, le relevé partiel est gardé
    ctrl.tick()
    assert ctrl.state == "attente" and len(w.mission.mission.surveys) == 1
    assert any("interrompu" in line for line in ctrl.history)
    row = (w.mission.mission.folder / "surveillance.csv").read_text(encoding="utf-8-sig").splitlines()[2]
    assert w.mission.mission.surveys[0].name in row and "interrompu" in row


# -- mode discret ------------------------------------------------------------------------------

def test_discretion_helpers():
    from hackrf_spectra.hw import discretion

    g = discretion.guid_from_str(discretion.LID_ACTION)
    assert (g.Data1, g.Data2, g.Data3) == (0x5CA83367, 0x6E45, 0x459F)
    assert bytes(g.Data4) == bytes.fromhex("a27b476b1d01c936")
    g = discretion.guid_from_str("{" + discretion.SUB_BUTTONS + "}")
    assert g.Data1 == 0x4F971E89 and bytes(g.Data4) == bytes.fromhex("a8de9e59040e7347")
    with pytest.raises(ValueError):
        discretion.guid_from_str("pas-un-guid")
    if not discretion.available():
        assert "Windows" in discretion.lock_session()
        assert "Windows" in discretion.screen_off()
        lid = discretion.LidSetting()
        assert "Windows" in lid.keep_running_when_closed()
        assert lid.restore() == "" and lid.saved is None


class FakeDev:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def set_sample_rate(self, sps):
        pass

    def set_lna_gain(self, db):
        pass

    def set_vga_gain(self, db):
        pass

    def set_amp(self, on):
        pass

    def set_ui_enable(self, on):
        self.calls.append(("ui", on))
        if self.fail:
            from hackrf_spectra.hw.hackrf import HackRFError
            raise HackRFError("firmware trop ancien")

    def start_sweep(self, *args):
        self.calls.append(("sweep",))

    def set_leds(self, state):
        self.calls.append(("leds", state))


def test_sweep_source_turns_hackrf_lights_off_after_start(monkeypatch):
    from hackrf_spectra.hw import sweep_source as ss

    class Plan:
        ranges_mhz = [(2400, 2420)]

    dev = FakeDev()
    src = ss.HackRFSweepSource.__new__(ss.HackRFSweepSource)
    ss.SweepSource.__init__(src)
    src._dev, src.plan = dev, Plan()
    src._start_device()
    assert dev.calls == [("sweep",)]  # par défaut, on ne touche à rien
    dev.calls.clear()
    src.lights = False
    src._start_device()
    # Écran éteint avant le flux ; LED forcées APRÈS (le firmware allume RX au démarrage).
    assert dev.calls == [("ui", False), ("sweep",), ("leds", 0)]
    dev.calls.clear()
    src.lights = True
    src._start_device()
    assert dev.calls == [("ui", True), ("sweep",), ("leds", ss.LEDS_ON_RX)]
    # Firmware ancien : le balayage part quand même, l'erreur est gardée.
    bad = FakeDev(fail=True)
    src._dev, src.lights = bad, False
    src._start_device()
    assert ("sweep",) in bad.calls and "ancien" in src.lights_error


class FakeDiscretion:
    def __init__(self):
        self.calls = []

    def lock_session(self):
        self.calls.append("lock")
        return ""

    def screen_off(self):
        self.calls.append("screen")
        return ""


class FakeLid:
    def __init__(self):
        self.saved = None
        self.calls = []

    def keep_running_when_closed(self):
        self.saved = (1, 1)
        self.calls.append("nothing")
        return ""

    def restore(self):
        self.calls.append("restore")
        self.saved = None
        return ""


def test_discreet_mode_locks_pc_and_darkens_hackrf(win, monkeypatch):
    w, app = win
    from hackrf_spectra.mission import surveillance as surv
    from hackrf_spectra.ui.surveillance_dialog import SurveillanceController

    wins = surv.plan_windows("T6")[17:18]
    monkeypatch.setattr(surv.SurveillanceConfig, "windows", lambda self: wins)
    clock = Clock()
    disc, lid = FakeDiscretion(), FakeLid()
    ctrl = SurveillanceController(w, clock=clock, power_api=FakePower(), wake_timer=FakeWake(),
                                  discretion_api=disc, lid_setting=lid)
    cfg = SurveillanceConfig(zone="Bureau", dwell_s=60, first_delay_s=H, discreet=True)
    assert ctrl.start(cfg) == ""
    assert lid.calls == ["nothing"] and w.discreet_hackrf
    assert w.sweep_source.lights is False  # la référence part avec les voyants éteints
    assert disc.calls == []
    clock.t += surv.DISCREET_LOCK_DELAY_S
    ctrl.tick()
    assert disc.calls == ["lock"]
    clock.t += surv.DISCREET_SCREEN_DELAY_S
    ctrl.tick()
    assert disc.calls == ["lock", "screen"]
    assert ctrl.state == "balayage"
    _run_scan(w, app, ctrl, clock, 60)
    assert ctrl.state == "attente"
    ctrl.stop()
    assert lid.calls == ["nothing", "restore"] and not w.discreet_hackrf
    assert any("capot" in line for line in ctrl.history)
    # Balayage normal suivant : écran du PortaPack et LED rallumés une fois.
    assert w.start_unattended() == ""
    assert w.sweep_source.lights is True
    w.stop_unattended()
    assert w.start_unattended() == ""
    assert w.sweep_source.lights is None
    w.stop_unattended()


def test_dialog_discreet_option(win):
    w, app = win
    dlg = w.show_surveillance()
    dlg.zone_box.setEditText("Bureau")
    assert not dlg.config().discreet
    dlg.discreet_check.setChecked(True)
    assert dlg.config().discreet
    dlg.close()
