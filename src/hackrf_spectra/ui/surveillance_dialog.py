"""Surveillance automatique (menu « Surveillance ») : balayages programmés sans opérateur.

Le matériel est posé dans la pièce et laissé seul. Le logiciel :

1. fait une empreinte de référence de toutes les bandes à risque (ou reprend celle
   déjà faite dans la zone) ;
2. attend le délai choisi, puis fait un balayage de contrôle comparé à la référence ;
3. si demandé, refait un contrôle toutes les X heures jusqu'à la date de fin.

Entre deux balayages, le HackRF est fermé (plus de réception). Le PC reste allumé
(écran éteint par Windows) ou, si on le choisit, est mis en veille avec un réveil
programmé. Chaque balayage est un relevé normal de la mission et une ligne du journal
``surveillance.csv`` du dossier de mission.

Aucune boîte de dialogue ne s'ouvre pendant la surveillance : les erreurs (HackRF
débranché…) sont notées au journal et le balayage est retenté.
"""

from __future__ import annotations

import datetime as _dt
import time
from typing import Callable, Optional

from PySide6 import QtCore, QtWidgets

from ..hw import discretion, power
from ..mission.surveillance import (DISCREET_LOCK_DELAY_S, DISCREET_SCREEN_DELAY_S, DWELL_CHOICES_S, HOLD_AHEAD_S, MIN_SLEEP_S, PLAN_ALL, plan_labels, POWER_AWAKE,
                                    POWER_SLEEP, WAKE_AHEAD_S, Schedule, SurveillanceConfig, append_journal,
                                    format_duration, format_when, window_bin_hz)

IDLE, WAITING, SCANNING = "arret", "attente", "balayage"
START_RETRIES = 3
RETRY_DELAY_S = 30
SLEEP_COUNTDOWN_S = 60
TYPE_LABELS = {"REFERENCE": "Référence", "CONTROLE": "Contrôle"}


class SurveillanceController(QtCore.QObject):
    """Déroule la surveillance en pilotant la fenêtre principale et le panneau Mission."""

    changed = QtCore.Signal()
    log_added = QtCore.Signal(str)

    def __init__(self, main, clock: Callable[[], float] = time.time,
                 power_api=power, wake_timer: Optional[power.WakeTimer] = None, discretion_api=discretion,
                 lid_setting=None):
        super().__init__(main)
        self.main = main
        self.clock = clock
        self.power = power_api
        self.wake = wake_timer or power.WakeTimer()
        self.discretion = discretion_api
        self.lid = lid_setting or discretion_api.LidSetting()
        self._lock_at: Optional[float] = None
        self._screen_off_at: Optional[float] = None
        self._lights_logged = ""
        self.config: Optional[SurveillanceConfig] = None
        self.schedule: Optional[Schedule] = None
        self.state = IDLE
        self.kind = ""            # REFERENCE ou CONTROLE pendant un balayage
        self.slot: Optional[int] = None
        self.next_ts: Optional[float] = None
        self._window = 0
        self._window_end = 0.0
        self._scan_start = 0.0
        self._attempts = 0
        self._sleep_at: Optional[float] = None
        self._held = False
        self._retry_kind: Optional[str] = None
        self._surveys_before = 0
        self.history: list[str] = []
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)

    # -- état ------------------------------------------------------------------------
    @property
    def active(self) -> bool:
        return self.state != IDLE

    def status_text(self) -> str:
        if self.state == IDLE:
            return "Surveillance arrêtée."
        cfg = self.config
        if self.state == SCANNING:
            wins = cfg.windows()
            w = wins[min(self._window, len(wins) - 1)]
            left = max(0, self._window_end - self.clock()) + (len(wins) - 1 - self._window) * cfg.dwell_s
            return (f"{TYPE_LABELS[self.kind]} en cours ({cfg.zone}) : fenêtre {self._window + 1}/{len(wins)} "
                    f"{w.low_mhz}–{w.high_mhz} MHz, reste environ {format_duration(left)}.")
        if self.next_ts is None:
            return "Surveillance en attente."
        text = f"Prochain {'contrôle' if self.schedule else 'balayage'} : {format_when(self.next_ts)}"
        if self.schedule is not None:
            text += f" ({self.schedule.remaining(self.clock())} contrôle(s) prévu(s))"
        if self._sleep_at is not None:
            text += f". Mise en veille du PC dans {max(0, int(self._sleep_at - self.clock()))} s"
        return text + "."

    def _log(self, text: str) -> None:
        line = f"{_dt.datetime.fromtimestamp(self.clock()):%d/%m %H:%M:%S}  {text}"
        self.history.append(line)
        self.log_added.emit(line)

    def _journal(self, start: float, end: Optional[float], kind: str, survey=None, note: str = "") -> None:
        m = self.main.mission.mission
        if m is None or self.config is None:
            return
        try:
            append_journal(m.folder, start, end, kind, self.config.zone, survey.name if survey else "",
                           len(survey.signaux) if survey else None, survey.suspects if survey else None, note)
        except OSError as exc:
            self._log(f"Journal non écrit : {exc}")

    # -- démarrage / arrêt ------------------------------------------------------------
    def start(self, cfg: SurveillanceConfig) -> str:
        """Lance la surveillance ; renvoie un message d'erreur (vide si tout va bien)."""
        if self.active:
            return "Une surveillance est déjà en cours."
        problem = cfg.check()
        if problem:
            return problem
        panel = self.main.mission
        if panel.mission is None:
            return "Créez ou ouvrez d'abord la mission (panneau Mission OSE)."
        if panel.recording:
            return "Un relevé est en cours : terminez-le d'abord."
        if not cfg.new_reference and panel.mission.reference_for(cfg.zone) is None:
            return (f"Pas encore d'empreinte de référence pour « {cfg.zone} » : "
                    "choisissez « Nouvelle empreinte maintenant ».")
        self.config = cfg
        self.schedule = None
        self.history.clear()
        panel.mission.add_zone(cfg.zone)
        self._log(f"Surveillance démarrée : {cfg.zone}, {len(cfg.windows())} fenêtre(s) de "
                  f"{format_duration(cfg.dwell_s)} (≈ {format_duration(cfg.scan_seconds())} par balayage).")
        self._journal(self.clock(), None, "Début de surveillance", note=self._describe(cfg))
        self._hold(True)
        if cfg.discreet:
            self._enter_discreet()
        self.timer.start()
        if cfg.new_reference:
            self._begin_scan("REFERENCE")
        else:
            self.schedule = Schedule(cfg, self.clock())
            self._log(f"Comparaison avec l'empreinte existante : "
                      f"{panel.mission.reference_for(cfg.zone).name}.")
            self._wait_next()
        self.changed.emit()
        return ""

    def stop(self, reason: str = "arrêtée par l'opérateur") -> None:
        if not self.active:
            return
        if self.state == SCANNING:
            self._finish_scan(interrupted=True)
        self.timer.stop()
        self.wake.cancel()
        self._sleep_at = None
        self._hold(False)
        if self.config is not None and self.config.discreet:
            self._leave_discreet()
        self.state = IDLE
        self.next_ts = None
        self._log(f"Surveillance {reason}.")
        self._journal(self.clock(), None, "Fin de surveillance", note=reason)
        self.changed.emit()

    @staticmethod
    def _describe(cfg: SurveillanceConfig) -> str:
        text = (f"{plan_labels()[cfg.plan]} ; {format_duration(cfg.dwell_s)} par fenêtre ; "
                f"premier contrôle {format_duration(cfg.first_delay_s)} après la référence")
        if cfg.repeat:
            text += f" ; puis toutes les {format_duration(cfg.interval_s)} jusqu'au {format_when(cfg.end_ts)}"
        text += " ; PC en veille entre deux balayages" if cfg.power == POWER_SLEEP else " ; PC allumé"
        if cfg.discreet:
            text += " ; mode discret"
        return text

    # -- mode discret ---------------------------------------------------------------------
    def _enter_discreet(self) -> None:
        self.main.discreet_hackrf = True
        error = self.lid.keep_running_when_closed()
        if error:
            self._log(f"Mode discret : capot non réglé ({error}). Ne rabattez pas le capot.")
        else:
            saved = self.lid.saved
            before = discretion.LID_LABELS.get(saved[0], str(saved[0])) if saved else "?"
            self._log(f"Mode discret : capot rabattable sans mise en veille (avant : « {before} », "
                      "remis à la fin).")
        self._lock_at = self.clock() + DISCREET_LOCK_DELAY_S
        self._screen_off_at = None
        self._lights_logged = ""
        self._log(f"Mode discret : verrouillage du PC et écran éteint dans {DISCREET_LOCK_DELAY_S} s.")

    def _leave_discreet(self) -> None:
        self.main.discreet_hackrf = False
        self._lock_at = self._screen_off_at = None
        error = self.lid.restore()
        self._log("Mode discret terminé : réglage du capot remis." if not error
                  else f"Mode discret terminé, mais réglage du capot NON remis : {error}.")

    def _discreet_tick(self, now: float) -> None:
        if self._lock_at is not None and now >= self._lock_at:
            self._lock_at = None
            error = self.discretion.lock_session()
            if error:
                self._log(f"Mode discret : {error}.")
            else:
                self._log("PC verrouillé (mot de passe ou code PIN Windows pour revoir l'écran).")
            self._screen_off_at = now + DISCREET_SCREEN_DELAY_S
        if self._screen_off_at is not None and now >= self._screen_off_at:
            self._screen_off_at = None
            error = self.discretion.screen_off()
            if error:
                self._log(f"Mode discret : {error} (Windows éteint l'écran verrouillé après 1 min environ).")

    def _hold(self, on: bool) -> None:
        if on == self._held:
            return
        error = self.power.keep_awake(on)
        self._held = on
        if error and on:
            self._log(f"Maintien du PC éveillé : {error}.")

    # -- balayage ------------------------------------------------------------------------
    def _begin_scan(self, kind: str) -> None:
        cfg, main, panel = self.config, self.main, self.main.mission
        self._hold(True)
        self.wake.cancel()
        self._sleep_at = None
        self.kind = kind
        self._window = 0
        w = cfg.windows()[0]
        if main.sweep.t6_button.isChecked():
            main.sweep.t6_button.setChecked(False)
        main.sweep.set_range(w.low_mhz, w.high_mhz, window_bin_hz(w))
        error = main.start_unattended()
        if not error:
            panel.zone_box.setEditText(cfg.zone)
            panel.type_box.setCurrentIndex(panel.type_box.findData(kind))
            if cfg.antenna:
                panel.antenna_box.setCurrentText(cfg.antenna)
            error = panel.start_survey()
            if error:
                main.stop_unattended()
        if error:
            self._attempts += 1
            self._log(f"{TYPE_LABELS[kind]} impossible (essai {self._attempts}/{START_RETRIES}) : {error}")
            self.state = WAITING
            if self._attempts < START_RETRIES:
                self.next_ts = self.clock() + RETRY_DELAY_S
                self._retry_kind = kind
            else:
                self._journal(self.clock(), None, TYPE_LABELS[kind], note=f"échec : {error}")
                self._attempts = 0
                self._retry_kind = None
                if kind == "REFERENCE":
                    self.stop("arrêtée : empreinte de référence impossible")
                    return
                if self.slot is not None:
                    self.schedule.mark_done(self.slot)
                self._wait_next()
            self.changed.emit()
            return
        self._attempts = 0
        self._retry_kind = None
        self.state = SCANNING
        self._surveys_before = len(panel.mission.surveys)
        self._scan_start = self.clock()
        self._window_end = self._scan_start + cfg.dwell_s
        self._log(f"{TYPE_LABELS[kind]} démarré.")
        if cfg.discreet and main.hackrf_lights_error and main.hackrf_lights_error != self._lights_logged:
            self._lights_logged = main.hackrf_lights_error
            self._log(f"Mode discret : {main.hackrf_lights_error}.")
        self.changed.emit()

    def _next_window(self) -> bool:
        wins = self.config.windows()
        self._window += 1
        if self._window >= len(wins):
            return False
        w = wins[self._window]
        self.main.sweep.set_range(w.low_mhz, w.high_mhz, window_bin_hz(w))
        self._window_end = self.clock() + self.config.dwell_s
        return True

    def _finish_scan(self, interrupted: bool = False) -> None:
        panel = self.main.mission
        survey, note = None, ""
        try:
            survey = panel.finish_survey()
        except OSError as exc:
            note = f"enregistrement impossible : {exc}"
        if survey is None and panel.mission is not None and len(panel.mission.surveys) > self._surveys_before:
            survey = panel.mission.surveys[-1]  # déjà enregistré à l'arrêt de la réception
        self.main.stop_unattended()
        end = self.clock()
        if interrupted:
            note = (note + " ; " if note else "") + "balayage interrompu avant la fin"
        if survey is None and not note:
            note = "aucun balayage reçu"
        self._journal(self._scan_start, end, TYPE_LABELS[self.kind], survey, note)
        if survey is not None:
            self._log(f"{TYPE_LABELS[self.kind]} enregistré : {len(survey.signaux)} signal(aux), "
                      f"dont {survey.suspects} NOUVEAU(X)." + (f" ({note})" if note else ""))
        else:
            self._log(f"{TYPE_LABELS[self.kind]} sans résultat : {note}.")
        if self.kind == "REFERENCE":
            if survey is not None:
                self.schedule = Schedule(self.config, end)
        elif self.schedule is not None and self.slot is not None:
            self.schedule.mark_done(self.slot)
        self.state = WAITING

    # -- attente ----------------------------------------------------------------------------
    def _wait_next(self) -> None:
        self.state = WAITING
        if self.schedule is None:
            self.stop("arrêtée : pas d'empreinte de référence")
            return
        now = self.clock()
        self.slot = self.schedule.next_slot(now)
        if self.slot is None:
            self.stop("terminée")
            return
        self.next_ts = self.schedule.slot_time(self.slot)
        self._log(f"Prochain contrôle : {format_when(self.next_ts)}.")
        if self.config.power == POWER_SLEEP and self.next_ts - now > MIN_SLEEP_S:
            error = self.wake.arm(self.next_ts - WAKE_AHEAD_S)
            if error:
                self._log(f"Pas de mise en veille ({error}) : le PC reste allumé.")
                self._hold(True)
            else:
                self._log(f"Réveil du PC programmé à {format_when(self.next_ts - WAKE_AHEAD_S)} ; "
                          f"mise en veille dans {SLEEP_COUNTDOWN_S} s.")
                self._hold(False)
                self._sleep_at = now + SLEEP_COUNTDOWN_S
        else:
            self._hold(True)
        self.changed.emit()

    def tick(self) -> None:
        now = self.clock()
        self._discreet_tick(now)
        if self.state == SCANNING:
            if not self.main.mission.recording:  # réception coupée (HackRF débranché…)
                self._log("Réception interrompue pendant le balayage.")
                self._finish_scan(interrupted=True)
                self._after_scan()
                return
            if now >= self._window_end and not self._next_window():
                self._finish_scan()
                self._after_scan()
                return
            self.changed.emit()
            return
        if self.state != WAITING or self.next_ts is None:
            return
        retry = self._retry_kind
        if now >= self.next_ts:
            self._begin_scan(retry or "CONTROLE")
            return
        if self.next_ts - now <= HOLD_AHEAD_S:
            self._hold(True)  # réveil automatique : Windows se rendormirait au bout de ~2 min
        if self._sleep_at is not None and now >= self._sleep_at:
            self._sleep_at = None
            self._log("Mise en veille du PC.")
            error = self.power.suspend()  # rend la main au réveil
            if error:
                self._log(f"Mise en veille impossible : {error}. Le PC reste allumé.")
                self._hold(True)
            else:
                self._log("PC sorti de veille.")
        self.changed.emit()

    def _after_scan(self) -> None:
        if self.kind == "REFERENCE" and self.schedule is None:
            self.stop("arrêtée : empreinte de référence vide")
            return
        self._wait_next()

    def shutdown(self) -> None:
        self.stop("arrêtée (fermeture du logiciel)")
        self.wake.close()


class SurveillanceDialog(QtWidgets.QDialog):
    """Réglages et suivi de la surveillance automatique (fenêtre non bloquante)."""

    def __init__(self, controller: SurveillanceController, settings: Optional[QtCore.QSettings] = None,
                 parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Surveillance automatique")
        self.controller = controller
        self._settings = settings
        self._build()
        self._load()
        controller.changed.connect(self._refresh)
        controller.log_added.connect(self.log.appendPlainText)
        self._refresh()

    def _build(self) -> None:
        lay = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            "Pour une pièce qu'on ne peut pas surveiller sur place : le logiciel fait une empreinte de "
            "référence, puis des balayages de contrôle comparés à elle, sans opérateur. Réglez d'abord les "
            "gains et l'antenne, ouvrez la mission, puis laissez le matériel en place. Le HackRF est arrêté "
            "entre deux balayages.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        form = QtWidgets.QFormLayout()
        lay.addLayout(form)
        self.zone_box = QtWidgets.QComboBox()
        self.zone_box.setEditable(True)
        self.zone_box.lineEdit().setPlaceholderText("Pièce surveillée")
        form.addRow("Pièce (zone)", self.zone_box)
        self.antenna_box = QtWidgets.QComboBox()
        self.antenna_box.setEditable(True)
        form.addRow("Antenne", self.antenna_box)
        self.plan_box = QtWidgets.QComboBox()
        self.region_changed()
        form.addRow("Bandes", self.plan_box)
        self.dwell_box = QtWidgets.QComboBox()
        for s in DWELL_CHOICES_S:
            self.dwell_box.addItem(format_duration(s), s)
        self.dwell_box.setToolTip("Temps passé sur chaque fenêtre. Plus long = plus de chances de voir un "
                                  "émetteur qui n'émet que par moments (micro VOX, balise).")
        form.addRow("Durée par fenêtre", self.dwell_box)

        self.ref_new = QtWidgets.QRadioButton("Nouvelle empreinte maintenant")
        self.ref_old = QtWidgets.QRadioButton("Reprendre l'empreinte déjà faite dans cette pièce")
        self.ref_new.setChecked(True)
        refs = QtWidgets.QVBoxLayout()
        refs.addWidget(self.ref_new)
        refs.addWidget(self.ref_old)
        form.addRow("Référence", refs)

        delay = QtWidgets.QHBoxLayout()
        self.delay_h = QtWidgets.QSpinBox()
        self.delay_h.setRange(0, 336)
        self.delay_h.setSuffix(" h")
        self.delay_m = QtWidgets.QSpinBox()
        self.delay_m.setRange(0, 59)
        self.delay_m.setSuffix(" min")
        delay.addWidget(self.delay_h)
        delay.addWidget(self.delay_m)
        delay.addStretch(1)
        form.addRow("Contrôle après", delay)

        self.repeat_check = QtWidgets.QCheckBox("Puis répéter le contrôle toutes les")
        self.interval_spin = QtWidgets.QDoubleSpinBox()
        self.interval_spin.setRange(0.5, 72)
        self.interval_spin.setSingleStep(0.5)
        self.interval_spin.setDecimals(1)
        self.interval_spin.setSuffix(" h")
        rep = QtWidgets.QHBoxLayout()
        rep.addWidget(self.repeat_check)
        rep.addWidget(self.interval_spin)
        rep.addStretch(1)
        form.addRow(rep)
        self.end_edit = QtWidgets.QDateTimeEdit(QtCore.QDateTime.currentDateTime().addDays(1))
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat("dd/MM/yyyy HH:mm")
        form.addRow("Jusqu'au", self.end_edit)

        self.power_awake = QtWidgets.QRadioButton("PC allumé en continu (écran éteint) : le plus sûr")
        self.power_sleep = QtWidgets.QRadioButton("PC en veille entre deux balayages, réveil programmé "
                                                  "(à tester d'abord sur ce PC)")
        self.power_awake.setChecked(True)
        pw = QtWidgets.QVBoxLayout()
        pw.addWidget(self.power_awake)
        pw.addWidget(self.power_sleep)
        self.test_wake_button = QtWidgets.QPushButton("Tester le réveil (veille de 2 minutes)")
        pw.addWidget(self.test_wake_button)
        form.addRow("Énergie", pw)

        self.discreet_check = QtWidgets.QCheckBox("Mode discret")
        self.discreet_check.setToolTip(
            f"{DISCREET_LOCK_DELAY_S} s après « Démarrer » : PC verrouillé (mot de passe ou code PIN Windows "
            "pour revoir l'écran) et écran éteint. Le capot peut être rabattu sans que le PC se mette en "
            "veille (réglage remis à la fin). Écran du PortaPack et LED USB/RX du HackRF éteints.")
        self.discreet_note = QtWidgets.QLabel(
            f"{DISCREET_LOCK_DELAY_S} s après le départ : PC verrouillé et écran éteint ; capot rabattable "
            "sans mise en veille ; écran du PortaPack et LED USB/RX du HackRF éteints. Il faut un mot de "
            "passe ou un code PIN sur le compte Windows. Les voyants d'alimentation et de charge (PC, LED "
            "3V3/1V8/RF du HackRF) ne s'éteignent pas par logiciel : masquez-les avec un adhésif opaque. "
            "Débranchez le Flipper, le M5StickC et le Pineapple (inutiles à la surveillance).")
        self.discreet_note.setWordWrap(True)
        self.discreet_note.setStyleSheet("color: gray;")
        dl = QtWidgets.QVBoxLayout()
        dl.addWidget(self.discreet_check)
        dl.addWidget(self.discreet_note)
        form.addRow("Discrétion", dl)

        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        buttons = QtWidgets.QHBoxLayout()
        self.start_button = QtWidgets.QPushButton("Démarrer la surveillance")
        self.stop_button = QtWidgets.QPushButton("Arrêter")
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.stop_button)
        lay.addLayout(buttons)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("font-weight: bold;")
        lay.addWidget(self.status)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(120)
        lay.addWidget(self.log, 1)

        for w in (self.plan_box, self.dwell_box):
            w.currentIndexChanged.connect(self._update_summary)
        for w in (self.delay_h, self.delay_m):
            w.valueChanged.connect(self._update_summary)
        self.interval_spin.valueChanged.connect(self._update_summary)
        self.repeat_check.toggled.connect(self._update_summary)
        self.end_edit.dateTimeChanged.connect(self._update_summary)
        self.ref_new.toggled.connect(self._update_summary)
        self.power_sleep.toggled.connect(self._update_summary)
        self.discreet_check.toggled.connect(self._update_summary)
        self.start_button.clicked.connect(self._on_start)
        self.stop_button.clicked.connect(lambda: self.controller.stop())
        self.test_wake_button.clicked.connect(self._on_test_wake)

    # -- réglages ------------------------------------------------------------------------
    def region_changed(self) -> None:
        """Libellés des plans de la région choisie (mêmes clés, donc même choix)."""
        key = self.plan_box.currentData()
        self.plan_box.blockSignals(True)
        self.plan_box.clear()
        for k, label in plan_labels().items():
            self.plan_box.addItem(label, k)
        self.plan_box.setCurrentIndex(max(0, self.plan_box.findData(key)))
        self.plan_box.blockSignals(False)

    def fill_from_mission(self) -> None:
        panel = self.controller.main.mission
        current = self.zone_box.currentText() or panel.zone_box.currentText()
        self.zone_box.clear()
        if panel.mission is not None:
            self.zone_box.addItems(panel.mission.zones)
        self.zone_box.setEditText(current)
        antenna = self.antenna_box.currentText() or panel.antenna_box.currentText()
        self.antenna_box.clear()
        self.antenna_box.addItems([panel.antenna_box.itemText(i) for i in range(panel.antenna_box.count())])
        self.antenna_box.setCurrentText(antenna)

    def config(self) -> SurveillanceConfig:
        return SurveillanceConfig(
            zone=self.zone_box.currentText().strip(), antenna=self.antenna_box.currentText().strip(),
            plan=self.plan_box.currentData(), dwell_s=float(self.dwell_box.currentData()),
            new_reference=self.ref_new.isChecked(),
            first_delay_s=float(self.delay_h.value() * 3600 + self.delay_m.value() * 60),
            repeat=self.repeat_check.isChecked(), interval_s=self.interval_spin.value() * 3600,
            end_ts=self.end_edit.dateTime().toSecsSinceEpoch() if self.repeat_check.isChecked() else None,
            power=POWER_SLEEP if self.power_sleep.isChecked() else POWER_AWAKE,
            discreet=self.discreet_check.isChecked())

    def _update_summary(self) -> None:
        cfg = self.config()
        self.interval_spin.setEnabled(cfg.repeat)
        self.end_edit.setEnabled(cfg.repeat)
        now = time.time()
        ref_end = now + (cfg.scan_seconds() if cfg.new_reference else 0)
        sched = Schedule(cfg, ref_end)
        count = sched.remaining(ref_end)
        text = (f"Un balayage dure environ {format_duration(cfg.scan_seconds())}. "
                f"Premier contrôle vers {format_when(sched.slot_time(0))}")
        text += f", {count} contrôle(s) en tout." if cfg.repeat else "."
        problem = cfg.check() if cfg.zone else ""
        if problem:
            text += f"<br><span style='color:#ef5350'>{problem}</span>"
        if cfg.power == POWER_SLEEP and not power.available():
            text += "<br>Veille programmée : Windows seulement. Ici, le PC restera allumé."
        if cfg.discreet and not discretion.available():
            text += "<br>Mode discret : seuls les voyants du HackRF s'éteignent ici (PC : Windows seulement)."
        self.summary.setText(text)

    def _load(self) -> None:
        s = self._settings
        if s is None:
            self.dwell_box.setCurrentIndex(DWELL_CHOICES_S.index(30))
            self.delay_h.setValue(1)
            self.interval_spin.setValue(4)
            return
        i = self.plan_box.findData(str(s.value("surveillance/plan", PLAN_ALL)))
        self.plan_box.setCurrentIndex(max(0, i))
        i = self.dwell_box.findData(int(float(s.value("surveillance/dwell_s", 30))))
        self.dwell_box.setCurrentIndex(i if i >= 0 else DWELL_CHOICES_S.index(30))
        delay = int(float(s.value("surveillance/first_delay_s", 3600)))
        self.delay_h.setValue(delay // 3600)
        self.delay_m.setValue(delay % 3600 // 60)
        self.repeat_check.setChecked(str(s.value("surveillance/repeat", "false")).lower() == "true")
        self.interval_spin.setValue(float(s.value("surveillance/interval_s", 4 * 3600)) / 3600)
        (self.power_sleep if s.value("surveillance/power", POWER_AWAKE) == POWER_SLEEP
         else self.power_awake).setChecked(True)
        self.discreet_check.setChecked(str(s.value("surveillance/discreet", "false")).lower() == "true")

    def _save(self, cfg: SurveillanceConfig) -> None:
        s = self._settings
        if s is None:
            return
        s.setValue("surveillance/plan", cfg.plan)
        s.setValue("surveillance/dwell_s", cfg.dwell_s)
        s.setValue("surveillance/first_delay_s", cfg.first_delay_s)
        s.setValue("surveillance/repeat", "true" if cfg.repeat else "false")
        s.setValue("surveillance/interval_s", cfg.interval_s)
        s.setValue("surveillance/power", cfg.power)
        s.setValue("surveillance/discreet", "true" if cfg.discreet else "false")

    # -- actions ----------------------------------------------------------------------------
    def _refresh(self) -> None:
        active = self.controller.active
        self.start_button.setEnabled(not active)
        self.stop_button.setEnabled(active)
        self.test_wake_button.setEnabled(not active)
        for w in (self.zone_box, self.antenna_box, self.plan_box, self.dwell_box, self.ref_new, self.ref_old,
                  self.delay_h, self.delay_m, self.repeat_check, self.interval_spin, self.end_edit,
                  self.power_awake, self.power_sleep, self.discreet_check):
            w.setEnabled(not active)
        if not active:
            self._update_summary()
        self.status.setText(self.controller.status_text())

    def _on_start(self) -> None:
        cfg = self.config()
        problem = self.controller.start(cfg)
        if problem:
            QtWidgets.QMessageBox.information(self, "Surveillance automatique", problem)
            return
        self._save(cfg)

    def _on_test_wake(self) -> None:
        if not power.available():
            QtWidgets.QMessageBox.information(self, "Réveil", power.NOT_WINDOWS + ".")
            return
        answer = QtWidgets.QMessageBox.question(
            self, "Tester le réveil",
            "Le PC va se mettre en veille et doit se réveiller seul dans 2 minutes.\n"
            "Ne touchez à rien pendant ce temps. Continuer ?")
        if answer != QtWidgets.QMessageBox.Yes:
            return
        target = time.time() + 120
        timer = power.WakeTimer()
        error = timer.arm(target) or power.suspend()
        woke = time.time()
        timer.close()
        if error:
            QtWidgets.QMessageBox.warning(self, "Réveil", f"Test impossible : {error}.")
            return
        late = woke - target
        if late >= -5:
            msg = (f"PC réveillé à {_dt.datetime.fromtimestamp(woke):%H:%M:%S} "
                   f"(prévu {_dt.datetime.fromtimestamp(target):%H:%M:%S}) : le réveil programmé fonctionne.")
        else:
            msg = ("Le PC a repris AVANT l'heure prévue (touche, souris ou autre réveil). "
                   "Refaites le test sans rien toucher.")
        QtWidgets.QMessageBox.information(self, "Réveil", msg)
