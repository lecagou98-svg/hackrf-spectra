"""Fenêtre principale : réglages à gauche, spectre + waterfall au centre."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__, edition, portable
from ..dsp import regions
from ..dsp.spectrum import FFT_SIZES, WINDOWS, SpectrumConfig, SpectrumProcessor, frequency_axis, peak
from ..fiche import fiche_path
from ..hw.external_lna import (DEFAULT_GAIN_DB as LNA_DEFAULT_GAIN_DB, MAX_GAIN_DB as LNA_MAX_GAIN_DB,
                               MIN_GAIN_DB as LNA_MIN_GAIN_DB, TX_BLOCKED as LNA_TX_BLOCKED, ExternalLna,
                               internal_gains_with_lna)
from ..hw.capture_file import CaptureFileError, CaptureFileSource, open_capture
from ..hw.audio import AudioFifo, AudioOutput, AudioUnavailable
from ..hw.hackrf import FREQ_MAX_HZ, FREQ_MIN_HZ, HackRFError
from ..hw.listener import Listener
from ..hw.source import HackRFSource, SimulatedSource, Source, TunerSettings
from ..hw.sweep_source import HackRFSweepSource, SimulatedSweepSource, SweepGains, SweepSource
from .checklist_panel import ChecklistPanel
from .flipper_panel import FlipperPanel
from .listen_panel import ListenPanel
from .mission_panel import MissionPanel
from .timeline_panel import TimelinePanel
from .kit_objects_dialog import KitObjectsController
from .spectrum_view import SpectrumView
from .surveillance_dialog import SurveillanceController, SurveillanceDialog
from .correlation_dialog import CorrelationDialog
from .intermittent_panel import IntermittentPanel
from .stimulation_dialog import (TAB_AUDIO, TAB_BEACON, TAB_CARRIER, TAB_FLIPPER, TAB_SEQUENCE, TAB_SWEEP,
                                 TAB_TEST, StimulationDialog)
from .sweep_panel import SweepPanel

SAMPLE_RATES_MHZ = (2.0, 4.0, 8.0, 10.0, 12.5, 16.0, 20.0)
SOURCE_SIMULATED = "Simulé"
SOURCE_HACKRF = "HackRF One"
SOURCE_FILE = "Capture IQ (carte SD du PortaPack)"
MODE_ZOOM = "Zoom (temps réel, 20 MHz max)"
MODE_SWEEP = "Balayage large bande"
REFRESH_MS = 33  # ~30 images/s
# Au-dessus, une porteuse approche la pleine échelle (0 dBFS ≈ -6 dB en échelle hackrf_sweep).
SWEEP_SATURATION_DB = -10.0
SATURATION_THRESHOLD = 0.001  # part d'échantillons à pleine échelle signalée comme saturation
# Écart entre la fréquence d'écoute et le centre quand le logiciel recentre : la raie
# parasite du centre (DC) reste hors du canal écouté.
LISTEN_OFFSET_HZ = 250e3
DC_GUARD_HZ = 10e3


def saturation_ratio(iq: np.ndarray) -> float:
    """Part des échantillons dont I ou Q atteint la pleine échelle 8 bits."""
    if iq.size == 0:
        return 0.0
    limit = 127.0 / 128.0 - 1e-6
    hits = (np.abs(iq.real) >= limit) | (np.abs(iq.imag) >= limit)
    return float(np.count_nonzero(hits)) / iq.size


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, source_factory: Optional[Callable[[str], Source]] = None,
                 settings: Optional[QtCore.QSettings] = None,
                 sweep_source_factory: Optional[Callable[[str], SweepSource]] = None,
                 audio_factory: Optional[Callable[[], AudioOutput]] = None):
        super().__init__()
        self.setWindowTitle("HackRF Spectra")
        self.resize(1280, 800)
        self._source_factory = source_factory or self._default_source_factory
        self._sweep_source_factory = sweep_source_factory or self._default_sweep_factory
        self.sweep_source: Optional[SweepSource] = None
        self._settings = settings or portable.make_settings()
        regions.set_active(str(self._settings.value("region", regions.DEFAULT_KEY)))
        self.source: Optional[Source] = None
        self.capture_path: Optional[str] = None
        self.processor = SpectrumProcessor()
        self._frames = 0
        self._fps_t0 = time.monotonic()
        self.fps = 0.0
        self.last_start_error = ""
        # Mode discret de la surveillance : écran du PortaPack et LED USB/RX éteints.
        self.discreet_hackrf = False
        self._hackrf_dark = False   # éteints par nous : à rallumer au prochain balayage normal
        self.hackrf_lights_error = ""

        self._audio_factory = audio_factory or AudioOutput
        self.audio: Optional[AudioOutput] = None
        self.listener: Optional[Listener] = None
        self.locator = None   # fenêtre « Mode localisation », créée à la première ouverture
        self.antenna_test = None   # fenêtre « Test d'antennes », créée à la première ouverture
        self.pc_noise = None       # fenêtre « Test de bruit du PC », créée à la première ouverture
        self._level_t = 0.0
        self._audio_error = ""
        self._last_channel = None
        # Mode amplificateur faible bruit : LNA externe en amont du HackRF (voir hw/external_lna.py).
        self.ext_lna = ExternalLna()
        self._if_gain_before_lna: Optional[int] = None

        self.view = SpectrumView()
        self.view.tune_requested.connect(self._on_tune_requested)
        self.view.listen_requested.connect(self._on_listen_requested)
        self.listen = ListenPanel(self)
        self.listen.changed.connect(self._on_listen_changed)
        self.listen.enabled_changed.connect(self._on_listen_enabled)
        self.sweep = SweepPanel(self)
        self.sweep.tune_requested.connect(self._on_sweep_tune)
        self.device: Optional[dict] = None
        self.mission = MissionPanel(self.sweep, self, can_record=self._mission_problem,
                                    device_info=lambda: self.device, settings=self._settings)
        self.zoom_page = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.zoom_page.addWidget(self.view)
        self.zoom_page.addWidget(self.listen.meter)
        self.zoom_page.setStretchFactor(0, 3)
        self.zoom_page.setStretchFactor(1, 1)
        self.listen.meter.setVisible(False)
        self.central_stack = QtWidgets.QStackedWidget()
        self.central_stack.addWidget(self.zoom_page)
        self.central_stack.addWidget(self.sweep.central)
        self.setCentralWidget(self.central_stack)
        self._build_controls()
        self._build_mission_dock()
        self._build_flipper_dock()
        self._build_timeline_dock()
        self._build_intermittent_dock()
        self._build_checklist_dock()
        self.mission.external_lna = self.ext_lna
        self.mission.ext_amp_check.toggled.connect(self.ext_lna_check.setChecked)
        self._build_kit_objects()
        self._protect_from_wheel(self.controls_scroll)
        self._protect_from_wheel(self.mission_dock.widget())
        self._build_status()
        self._load_settings()
        self._apply_display()
        self._apply_levels()

        self.timer = QtCore.QTimer(self)
        # Minuterie précise : sous Windows, la minuterie « grossière » par défaut suit le
        # pas d'horloge système (~15,6 ms), ce qui transforme 33 ms en ~47 ms (21 images/s).
        self.timer.setTimerType(QtCore.Qt.PreciseTimer)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self.refresh)

    # -- construction ----------------------------------------------------------
    def _build_controls(self) -> None:
        panel = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(panel)

        self.source_box = QtWidgets.QComboBox()
        self.source_box.addItems([SOURCE_HACKRF, SOURCE_FILE, SOURCE_SIMULATED])
        form.addRow("Source", self.source_box)
        self.file_button = QtWidgets.QPushButton("Choisir la capture (.C16 / .C8)…")
        self.file_button.setToolTip("Fichier enregistré par l'appli « Capture » du PortaPack, avec son .TXT "
                                    "(fréquence et débit). Il est rejoué en boucle, en mode zoom.")
        self.file_label = QtWidgets.QLabel()
        self.file_label.setWordWrap(True)
        form.addRow(self.file_button)
        form.addRow(self.file_label)
        self.file_button.clicked.connect(self._ask_capture_file)
        self.source_box.currentIndexChanged.connect(self._on_source_kind)
        self.mode_box = QtWidgets.QComboBox()
        self.mode_box.addItems([MODE_ZOOM, MODE_SWEEP])
        self.mode_box.currentIndexChanged.connect(self._on_mode_changed)
        form.addRow("Mode", self.mode_box)
        self.start_button = QtWidgets.QPushButton("Démarrer")
        self.start_button.setCheckable(True)
        self.start_button.toggled.connect(self._on_start_toggled)
        form.addRow(self.start_button)
        self.device_label = QtWidgets.QLabel("Aucun appareil")
        self.device_label.setWordWrap(True)
        form.addRow(self.device_label)

        form.addRow(self._section("Gains"))
        self.lna_spin = QtWidgets.QSpinBox()
        self.lna_spin.setRange(0, 40)
        self.lna_spin.setSingleStep(8)
        self.lna_spin.setValue(16)
        self.lna_spin.setSuffix(" dB")
        form.addRow("Gain LNA (IF)", self.lna_spin)
        self.vga_spin = QtWidgets.QSpinBox()
        self.vga_spin.setRange(0, 62)
        self.vga_spin.setSingleStep(2)
        self.vga_spin.setValue(20)
        self.vga_spin.setSuffix(" dB")
        form.addRow("Gain VGA (bande de base)", self.vga_spin)
        self.amp_check = QtWidgets.QCheckBox("Ampli RF (+11 dB)")
        self.amp_check.setToolTip("À éviter près d'émetteurs puissants : risque de saturation.")
        form.addRow(self.amp_check)
        self.ext_lna_check = QtWidgets.QCheckBox("LNA externe en amont (mode faible bruit)")
        self.ext_lna_check.setToolTip(
            "Cochez quand un amplificateur faible bruit est branché entre l'antenne et le HackRF. Son gain est "
            "déduit des niveaux affichés, enregistrés et comparés (niveaux ramenés à l'antenne). À l'activation, "
            "l'ampli RF interne est coupé et le gain LNA (IF) baissé. Le HackRF n'émet pas dans ce mode.")
        form.addRow(self.ext_lna_check)
        self.ext_lna_gain = QtWidgets.QDoubleSpinBox()
        self.ext_lna_gain.setRange(LNA_MIN_GAIN_DB, LNA_MAX_GAIN_DB)
        self.ext_lna_gain.setDecimals(1)
        self.ext_lna_gain.setSingleStep(1.0)
        self.ext_lna_gain.setValue(LNA_DEFAULT_GAIN_DB)
        self.ext_lna_gain.setSuffix(" dB")
        self.ext_lna_gain.setToolTip("Gain annoncé du LNA (20 dB par défaut). Si vous l'avez mesuré bande par "
                                     "bande, « Par bande… » (fiche OSE, section du LNA).")
        self.ext_lna_bands_button = QtWidgets.QPushButton("Par bande…")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.ext_lna_gain, 1)
        row.addWidget(self.ext_lna_bands_button)
        form.addRow("Gain du LNA externe", row)
        self.ext_lna_label = QtWidgets.QLabel()
        self.ext_lna_label.setWordWrap(True)
        self.ext_lna_label.setStyleSheet("color: #ffb74d;")
        form.addRow(self.ext_lna_label)

        self.mode_stack = QtWidgets.QStackedWidget()
        zoom_panel = QtWidgets.QWidget()
        outer_form = form
        form = QtWidgets.QFormLayout(zoom_panel)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow(self._section("Réception"))
        self.freq_spin = QtWidgets.QDoubleSpinBox()
        self.freq_spin.setDecimals(6)
        self.freq_spin.setRange(FREQ_MIN_HZ / 1e6, FREQ_MAX_HZ / 1e6)
        self.freq_spin.setSuffix(" MHz")
        self.freq_spin.setSingleStep(0.1)
        self.freq_spin.setKeyboardTracking(False)
        self.freq_spin.setValue(100.0)
        form.addRow("Fréquence centrale", self.freq_spin)
        self.rate_box = QtWidgets.QComboBox()
        for r in SAMPLE_RATES_MHZ:
            self.rate_box.addItem(f"{r:g} MHz", r * 1e6)
        self.rate_box.setCurrentIndex(SAMPLE_RATES_MHZ.index(10.0))
        form.addRow("Largeur affichée", self.rate_box)
        form.addRow(self.listen.controls)

        form.addRow(self._section("Affichage"))
        self.fft_box = QtWidgets.QComboBox()
        for n in FFT_SIZES:
            self.fft_box.addItem(str(n), n)
        self.fft_box.setCurrentIndex(FFT_SIZES.index(4096))
        form.addRow("Taille FFT", self.fft_box)
        self.resolution_label = QtWidgets.QLabel()
        form.addRow("Résolution", self.resolution_label)
        self.window_box = QtWidgets.QComboBox()
        self.window_box.addItems(WINDOWS)
        form.addRow("Fenêtre", self.window_box)
        self.avg_spin = QtWidgets.QSpinBox()
        self.avg_spin.setRange(1, 64)
        self.avg_spin.setValue(8)
        form.addRow("FFT moyennées / image", self.avg_spin)
        self.smooth_spin = QtWidgets.QDoubleSpinBox()
        self.smooth_spin.setRange(0.0, 0.95)
        self.smooth_spin.setSingleStep(0.05)
        self.smooth_spin.setValue(0.5)
        form.addRow("Lissage", self.smooth_spin)
        self.maxhold_check = QtWidgets.QCheckBox("Max-hold")
        self.maxhold_reset = QtWidgets.QPushButton("Effacer")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.maxhold_check)
        row.addWidget(self.maxhold_reset)
        form.addRow(row)
        self.mode_stack.addWidget(zoom_panel)
        self.mode_stack.addWidget(self.sweep.controls)
        form = outer_form
        form.addRow(self.mode_stack)

        form.addRow(self._section("Waterfall"))
        self.wf_low = QtWidgets.QDoubleSpinBox()
        self.wf_low.setRange(-160, 20)
        self.wf_low.setValue(-100)
        self.wf_low.setSuffix(" dBFS")
        self.wf_high = QtWidgets.QDoubleSpinBox()
        self.wf_high.setRange(-160, 20)
        self.wf_high.setValue(-20)
        self.wf_high.setSuffix(" dBFS")
        form.addRow("Bas", self.wf_low)
        form.addRow("Haut", self.wf_high)
        self.wf_auto = QtWidgets.QPushButton("Réglage automatique")
        form.addRow(self.wf_auto)

        for w in (self.freq_spin, self.lna_spin, self.vga_spin):
            w.valueChanged.connect(self._apply_tuner)
        self.rate_box.currentIndexChanged.connect(self._apply_tuner)
        self.amp_check.toggled.connect(self._apply_tuner)
        self.amp_check.toggled.connect(lambda _on: self._update_lna_label())
        self.ext_lna_check.toggled.connect(self.set_external_lna)
        self.ext_lna_gain.valueChanged.connect(lambda _v: self._apply_external_lna())
        self.ext_lna_bands_button.clicked.connect(self._ask_lna_bands)
        for w in (self.fft_box, self.window_box):
            w.currentIndexChanged.connect(self._apply_display)
        self.avg_spin.valueChanged.connect(self._apply_display)
        self.smooth_spin.valueChanged.connect(self._apply_display)
        self.maxhold_check.toggled.connect(self._on_maxhold)
        self.maxhold_reset.clicked.connect(self.processor.reset_max_hold)
        self.wf_low.valueChanged.connect(self._apply_levels)
        self.wf_high.valueChanged.connect(self._apply_levels)
        self.wf_auto.clicked.connect(self._auto_levels)

        scroll = self.controls_scroll = QtWidgets.QScrollArea()
        scroll.setWidget(panel)
        scroll.setWidgetResizable(True)
        dock = QtWidgets.QDockWidget("Réglages", self)
        dock.setObjectName("reglages")
        dock.setWidget(scroll)
        dock.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable | QtWidgets.QDockWidget.DockWidgetFloatable)
        self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, dock)
        self._update_resolution()

    def _build_mission_dock(self) -> None:
        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(self.mission.widget)
        scroll.setWidgetResizable(True)
        dock = QtWidgets.QDockWidget("Mission OSE", self)
        dock.setObjectName("mission")
        dock.setWidget(scroll)
        dock.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable | QtWidgets.QDockWidget.DockWidgetFloatable
                         | QtWidgets.QDockWidget.DockWidgetClosable)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, dock)
        self.mission_dock = dock
        # Menu pour rouvrir le panneau s'il a été fermé par sa croix.
        # Référence gardée : sous Windows, le menu relu par menuBar().actions() peut être déjà détruit.
        self.view_menu = self.menuBar().addMenu("Affichage")
        action = dock.toggleViewAction()
        action.setText("Panneau Mission OSE")
        self.view_menu.addAction(action)
        # Clic droit sur la liste des signaux : liste blanche.
        table = self.sweep.table
        table.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        table.customContextMenuRequested.connect(self._on_signal_menu)

    def _build_flipper_dock(self) -> None:
        def mission_info():
            m = self.mission.mission
            return (m.folder if m is not None else None), self.mission.zone_box.currentText().strip()

        self.flipper = FlipperPanel(self, mission_info=mission_info)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(self.flipper.widget)
        scroll.setWidgetResizable(True)
        dock = QtWidgets.QDockWidget("Flipper Zero (Sub-GHz)", self)
        dock.setObjectName("flipper")
        dock.setWidget(scroll)
        dock.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable | QtWidgets.QDockWidget.DockWidgetFloatable
                         | QtWidgets.QDockWidget.DockWidgetClosable)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.mission_dock, dock)
        self.mission_dock.raise_()
        self.flipper_dock = dock
        action = dock.toggleViewAction()
        action.setText("Panneau Flipper Zero")
        self.view_menu.addAction(action)
        self._build_hardware_menu()

    def _build_timeline_dock(self) -> None:
        self.timeline = TimelinePanel(self.mission, self, settings=self._settings)
        dock = QtWidgets.QDockWidget("Chronologie par pièce", self)
        dock.setObjectName("chronologie")
        dock.setWidget(self.timeline.widget)
        dock.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable | QtWidgets.QDockWidget.DockWidgetFloatable
                         | QtWidgets.QDockWidget.DockWidgetClosable)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.mission_dock, dock)
        self.mission_dock.raise_()
        self.timeline_dock = dock
        action = dock.toggleViewAction()
        action.setText("Chronologie par pièce (alertes)")
        self.view_menu.addAction(action)
        self.timeline.alert_raised.connect(lambda text: self.statusBar().showMessage(text, 20000))
        self.timeline.alerts_changed.connect(self._on_timeline_alerts)

    def _mission_info(self) -> tuple:
        m = self.mission.mission
        return (m.folder if m is not None else None), self.mission.zone_box.currentText().strip()

    def _build_intermittent_dock(self) -> None:
        self.intermittent = IntermittentPanel(self, mission_info=self._mission_info)
        self.intermittent.tune_requested.connect(self._on_sweep_tune)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(self.intermittent.widget)
        scroll.setWidgetResizable(True)
        dock = QtWidgets.QDockWidget("Émetteurs intermittents", self)
        dock.setObjectName("intermittents")
        dock.setWidget(scroll)
        dock.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable | QtWidgets.QDockWidget.DockWidgetFloatable
                         | QtWidgets.QDockWidget.DockWidgetClosable)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.mission_dock, dock)
        self.mission_dock.raise_()
        self.intermittent_dock = dock
        action = dock.toggleViewAction()
        action.setText("Émetteurs intermittents (occupation, maximum)")
        self.view_menu.addAction(action)

    def _build_checklist_dock(self) -> None:
        self.checklist = ChecklistPanel(self.mission, self)
        dock = QtWidgets.QDockWidget("Liste de contrôle", self)
        dock.setObjectName("liste-controle")
        dock.setWidget(self.checklist.widget)
        dock.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable | QtWidgets.QDockWidget.DockWidgetFloatable
                         | QtWidgets.QDockWidget.DockWidgetClosable)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, dock)
        self.tabifyDockWidget(self.mission_dock, dock)
        self.mission_dock.raise_()
        self.checklist_dock = dock
        action = dock.toggleViewAction()
        action.setText("Liste de contrôle par pièce")
        self.view_menu.addAction(action)
        self.checklist.progress_changed.connect(
            lambda done, total: dock.setWindowTitle(f"Liste de contrôle ({100 * done // total} %)" if total
                                                    else "Liste de contrôle"))

    def _build_kit_objects(self) -> None:
        """Objets test du kit : déclarés au départ, en magenta sur le spectre et la cascade une fois repérés."""
        self.kit_objects = KitObjectsController(self, self._settings)
        self.sweep.kit_match = self.kit_objects.match_signal
        self.view_menu.addSeparator()
        self.kit_show_action = self.view_menu.addAction("Faire ressortir les objets test repérés (magenta)")
        self.kit_show_action.setCheckable(True)
        self.kit_show_action.setChecked(self.kit_objects.show_marks)
        self.kit_show_action.toggled.connect(self.kit_objects.set_show)
        self.hardware_menu.addSeparator()
        act = self.hardware_menu.addAction("Objets test du kit (déclarer avant le balayage)…")
        act.triggered.connect(self.kit_objects.edit)

    def _on_timeline_alerts(self, n: int) -> None:
        self.timeline_dock.setWindowTitle(f"Chronologie par pièce ({n} alerte{'s' if n > 1 else ''})" if n
                                          else "Chronologie par pièce")
        if n and self.timeline_dock.isHidden():
            self.timeline_dock.show()

    def _build_hardware_menu(self) -> None:
        """Menu « Matériel » : accès direct à chaque outil, sans chercher dans le panneau Mission."""
        self.hardware_menu = self.menuBar().addMenu("Matériel")
        for text, kind in (("WiFi Pineapple en direct (scan Recon)…", "pineapple"),
                           ("WiFi Coconut en direct…", "coconut"),
                           ("Scanner M5StickC Plus ou ESP32-C5 en direct…", "m5stick"),
                           ("Kismet en direct (Raspberry Pi ou PC Linux)…", "kismet"),
                           ("Importer un fichier (Pineapple, Coconut, WiGLE, M5StickC, ESP32-C5, Kismet)…", "fichier")):
            act = self.hardware_menu.addAction(text)
            act.triggered.connect(lambda _checked=False, k=kind: self._open_hardware(k))
        self.hardware_menu.addSeparator()
        flipper = self.hardware_menu.addAction("Flipper Zero (panneau Sub-GHz)")
        flipper.triggered.connect(self._show_flipper)
        iq = self.hardware_menu.addAction("Capture IQ du PortaPack (carte SD)…")
        iq.triggered.connect(self._choose_capture_source)
        self.hardware_menu.addSeparator()
        loc = self.hardware_menu.addAction("Mode localisation (jauge et bip)…")
        loc.setShortcut(QtGui.QKeySequence("Ctrl+L"))
        loc.triggered.connect(self.open_locator)
        self.hardware_menu.addSeparator()
        profiles = self.hardware_menu.addAction("Profils d'antenne (gain par bande)…")
        profiles.triggered.connect(lambda: self.mission.show_antenna_profiles())
        test = self.hardware_menu.addAction("Test d'antennes (bandes couvertes)…")
        test.triggered.connect(self.open_antenna_test)
        noise = self.hardware_menu.addAction("Test de bruit du PC (réception seule)…")
        noise.triggered.connect(self.open_pc_noise)
        self._build_surveillance_menu()
        self._build_stimulation_menu()
        self._build_region_menu()
        self._build_help_menu()

    def _build_surveillance_menu(self) -> None:
        """Menu « Surveillance » : balayages programmés quand on ne peut pas rester sur place."""
        self.surveillance = SurveillanceController(self)
        self.surveillance_dialog: Optional[SurveillanceDialog] = None
        self.surveillance_menu = self.menuBar().addMenu("Surveillance")
        act = self.surveillance_menu.addAction("Surveillance automatique…")
        act.setShortcut(QtGui.QKeySequence("Ctrl+Shift+S"))
        act.triggered.connect(self.show_surveillance)
        self.surveillance_status = QtWidgets.QLabel()
        self.surveillance.changed.connect(self._on_surveillance_changed)

    def show_surveillance(self) -> SurveillanceDialog:
        if self.surveillance_dialog is None:
            self.surveillance_dialog = SurveillanceDialog(self.surveillance, self._settings, self)
            self.surveillance_dialog.resize(620, 720)
        if not self.surveillance.active:
            self.surveillance_dialog.fill_from_mission()
        self.surveillance_dialog.show()
        self.surveillance_dialog.raise_()
        return self.surveillance_dialog

    def _on_surveillance_changed(self) -> None:
        active = self.surveillance.active
        self.surveillance_status.setText(self.surveillance.status_text() if active else "")

    def open_locator(self):
        """Fenêtre non modale : reste ouverte pendant qu'on règle l'écoute ou le spectre."""
        if self.locator is None:
            from .locator_window import LocatorWindow

            self.locator = LocatorWindow(self, self.listen, hackrf_hint=self._locator_hint,
                                         enable_hackrf=self._locator_enable_hackrf, settings=self._settings,
                                         audio_factory=self._audio_factory)
        self.locator.show()
        self.locator.raise_()
        self.locator.activateWindow()
        return self.locator

    def open_antenna_test(self):
        """Fenêtre non modale alimentée par le balayage (voir ``_refresh_sweep``)."""
        if self.antenna_test is None:
            from .antenna_test_window import AntennaTestWindow

            box = self.mission.antenna_box
            names = [box.itemText(i) for i in range(box.count()) if box.itemText(i) != "Autre"]
            self.antenna_test = AntennaTestWindow(
                self, names=names, store=self.mission.antennas,
                gains_getter=lambda: vars(self.sweep_gains()).copy(),
                prepare_sweep=self._prepare_antenna_sweep,
                folder_getter=lambda: self._mission_info()[0])
            self.antenna_test.profiles_changed.connect(self.mission._on_profiles_changed)
        self.antenna_test.show()
        self.antenna_test.raise_()
        self.antenna_test.activateWindow()
        return self.antenna_test

    def _prepare_antenna_sweep(self) -> str:
        from .antenna_test_window import SWEEP_BIN_HZ, SWEEP_HIGH_MHZ, SWEEP_LOW_MHZ

        self.mode_box.setCurrentText(MODE_SWEEP)
        self.sweep.set_range(SWEEP_LOW_MHZ, SWEEP_HIGH_MHZ, SWEEP_BIN_HZ)
        if not self.running:
            self.start_button.setChecked(True)
        if not self.running:
            return "Balayage réglé, mais la réception n'a pas démarré : vérifiez le HackRF puis cliquez sur Démarrer."
        return (f"Balayage {SWEEP_LOW_MHZ}–{SWEEP_HIGH_MHZ} MHz lancé. Gardez les mêmes gains pour toutes les "
                "antennes ; mesurez d'abord le témoin sans antenne.")

    def open_pc_noise(self):
        """Fenêtre non modale alimentée par le balayage (voir ``_refresh_sweep``)."""
        if self.pc_noise is None:
            from .pc_noise_window import PcNoiseWindow

            self.pc_noise = PcNoiseWindow(
                self, gains_getter=lambda: vars(self.sweep_gains()).copy(),
                prepare_sweep=self._prepare_pc_noise_sweep,
                folder_getter=lambda: self._mission_info()[0])
            self.pc_noise.tune_requested.connect(self._on_sweep_tune)
        self.pc_noise.show()
        self.pc_noise.raise_()
        self.pc_noise.activateWindow()
        return self.pc_noise

    def _prepare_pc_noise_sweep(self) -> str:
        from .pc_noise_window import SWEEP_BIN_HZ, SWEEP_HIGH_MHZ, SWEEP_LOW_MHZ

        self.mode_box.setCurrentText(MODE_SWEEP)
        self.sweep.set_range(SWEEP_LOW_MHZ, SWEEP_HIGH_MHZ, SWEEP_BIN_HZ)
        if not self.running:
            self.start_button.setChecked(True)
        if not self.running:
            return "Balayage réglé, mais la réception n'a pas démarré : vérifiez le HackRF puis cliquez sur Démarrer."
        return (f"Balayage {SWEEP_LOW_MHZ}–{SWEEP_HIGH_MHZ} MHz lancé. Gardez les mêmes gains pour toutes les "
                "conditions ; mesurez d'abord la référence.")

    def _locator_hint(self) -> str:
        if self.sweep_mode:
            return "Le bip suit la fréquence d'écoute du mode zoom : passez en mode zoom."
        if not self.listen.enabled:
            return "Cochez « Activer » dans « Écoute et niveau » (ou le bouton ci-contre)."
        if not self.running:
            return "Lancez la réception (bouton Démarrer)."
        return self.listen.status_label.text()

    def _locator_enable_hackrf(self) -> None:
        self.mode_box.setCurrentText(MODE_ZOOM)
        self.listen.enable_check.setChecked(True)

    # -- région (plan de bandes) ---------------------------------------------------
    def _build_region_menu(self) -> None:
        """Menu « Région » : noms de bandes, plans de balayage et signatures du pays où l'on travaille."""
        self.region_status = QtWidgets.QLabel()
        self.region_menu = self.menuBar().addMenu("Région")
        self._region_group = QtGui.QActionGroup(self)
        self.region_actions: dict[str, QtGui.QAction] = {}
        group = ""
        for r in regions.REGIONS.values():
            if r.group != group:
                group = r.group
                self.region_menu.addSection(group)
            act = self.region_menu.addAction(r.name)
            act.setCheckable(True)
            act.triggered.connect(lambda _checked=False, k=r.key: self._ask_region(k))
            self._region_group.addAction(act)
            self.region_actions[r.key] = act
        self._show_region()

    def _show_region(self) -> None:
        r = regions.active()
        self.region_actions[r.key].setChecked(True)
        self.region_status.setText(f"Région : {r.name}" + ("" if r.tx_allowed else " (émission radio bloquée)"))
        self.region_status.setToolTip(r.note)

    def _region_change_problem(self) -> str:
        """Raison de ne pas changer de région maintenant ("" si rien ne s'y oppose)."""
        if self.surveillance.active:
            return "Arrêtez d'abord la surveillance automatique."
        if self.mission.recording:
            return "Terminez d'abord le relevé de mission en cours."
        if self.stimulation is not None and self.stimulation.transmitting:
            return "Arrêtez d'abord l'émission en cours."
        return ""

    def _ask_region(self, key: str) -> None:
        if key == regions.active().key:
            return
        m = self.mission.mission
        apply = True
        if m is not None and m.surveys and not self._region_change_problem() and m.region != key:
            answer = QtWidgets.QMessageBox.question(
                self, "Région",
                f"La mission « {m.name} » a déjà des relevés faits en région « {regions.get(m.region).name} ».\n"
                f"La passer aussi en « {regions.get(key).name} » ? Ses alertes « téléphone en émission » seront "
                "recalculées avec les bandes de cette région.",
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
            apply = answer == QtWidgets.QMessageBox.Yes
        problem = self.set_region(key, apply)
        if problem:
            QtWidgets.QMessageBox.warning(self, "Région", problem)

    def set_region(self, key: str, apply_to_mission: bool = True) -> str:
        """Change de région ; renvoie la raison du refus ("" si c'est fait)."""
        problem = self._region_change_problem()
        if problem:
            self._show_region()   # le menu a déjà coché la région demandée
            return problem
        r = regions.set_active(key)
        self._settings.setValue("region", r.key)
        self._show_region()
        self.sweep.region_changed()
        self.mission.region_changed(apply_to_mission)
        self.timeline.poll(force=True)
        for window in (self.surveillance_dialog, self.stimulation, self.antenna_test, self.pc_noise):
            if window is not None:
                window.region_changed()
        self.statusBar().showMessage(f"Région : {r.name}. {r.note}", 15000)
        return ""

    def _build_stimulation_menu(self) -> None:
        """Menu « Stimulation » : sons pour les micros VOX ; émissions HackRF dans les bandes libres."""
        self.stimulation: Optional[StimulationDialog] = None
        self.stimulation_menu = self.menuBar().addMenu("Stimulation")
        entries = (("Stimulation acoustique (micros VOX)…", TAB_AUDIO),
                   ("Séquence sonore programmable…", TAB_SEQUENCE),
                   (None, None),
                   ("Porteuse de réveil HackRF (bandes libres)…", TAB_CARRIER),
                   ("Balayage de porteuses (bandes libres)…", TAB_SWEEP),
                   ("Signal de test d'antenne (bandes libres)…", TAB_TEST),
                   (None, None),
                   ("Porteuse de réveil Flipper Zero (868–870 MHz)…", TAB_FLIPPER),
                   ("Balise de test M5StickC / ESP32 (Wi-Fi / Bluetooth)…", TAB_BEACON))
        for text, tab in entries:
            if text is None:
                self.stimulation_menu.addSeparator()
                continue
            action = self.stimulation_menu.addAction(text)
            action.triggered.connect(lambda _checked=False, t=tab: self.show_stimulation(t))
        self.stimulation_menu.addSeparator()
        self.correlation: Optional[CorrelationDialog] = None
        corr = self.stimulation_menu.addAction("Test de corrélation acoustique (preuve d'un micro)…")
        corr.triggered.connect(self.show_correlation)

    def show_correlation(self) -> CorrelationDialog:
        if self.correlation is None:
            self.correlation = CorrelationDialog(self, get_listener=lambda: self.listener,
                                                 mission_info=self._mission_info)
        self.correlation.refresh_target()
        self.correlation.show()
        self.correlation.raise_()
        return self.correlation

    def show_stimulation(self, tab: int = 0) -> StimulationDialog:
        if self.stimulation is None:
            def mission_info():
                m = self.mission.mission
                return (m.folder if m is not None else None), self.mission.zone_box.currentText().strip()

            def set_running(on: bool) -> bool:
                if on != self.running:
                    self.start_button.setChecked(on)
                return self.running == on

            self.stimulation = StimulationDialog(
                self, mission_info=mission_info, is_running=lambda: self.running, set_running=set_running,
                is_simulated=lambda: self.source_box.currentText() == SOURCE_SIMULATED,
                settings=self._settings, hackrf_tx_problem=self.hackrf_tx_problem)
        self.stimulation.tabs.setCurrentIndex(tab)
        self.stimulation.show()
        self.stimulation.raise_()
        return self.stimulation

    def _build_help_menu(self) -> None:
        """Menu « Aide » : la fiche de déroulé OSE embarquée, lisible sans Internet."""
        self.help_menu = self.menuBar().addMenu("Aide")
        self.fiche_action = self.help_menu.addAction("Fiche de déroulé OSE (PDF)")
        self.fiche_action.setShortcut(QtGui.QKeySequence.HelpContents)
        self.fiche_action.triggered.connect(self._open_fiche)
        # La fiche de terrain parle d'Intelliris : absente de l'édition autonome.
        self.fiche_action.setVisible(edition.with_intelliris())
        about = self.help_menu.addAction("À propos de HackRF Spectra")
        about.triggered.connect(self._show_about)

    def _open_fiche(self) -> bool:
        path = fiche_path()
        if path is None:
            QtWidgets.QMessageBox.warning(
                self, "Fiche de déroulé OSE",
                "Le PDF de la fiche est introuvable dans l'installation.\n"
                "Réinstallez le logiciel depuis le dossier du dépôt.")
            return False
        if not QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path))):
            QtWidgets.QMessageBox.warning(
                self, "Fiche de déroulé OSE",
                "Aucune visionneuse PDF n'a pu ouvrir la fiche. Elle se trouve ici :\n" + str(path))
            return False
        return True

    def _show_about(self) -> None:
        path = fiche_path()
        QtWidgets.QMessageBox.about(
            self, "À propos de HackRF Spectra",
            f"HackRF Spectra {__version__}, {edition.label()}\n"
            "Analyseur de spectre pour HackRF One. Il reçoit ; il n'émet que depuis le menu\n"
            "Stimulation (porteuses HackRF ou Flipper, balise M5StickC / ESP32), dans les\n"
            "bandes libres, à faible puissance, avec journal.\n"
            "Licence GPL-3.0-or-later."
            + ("\n\nFiche de déroulé OSE : " + (str(path) if path else "introuvable")
               if edition.with_intelliris() else ""))

    def _open_hardware(self, kind: str) -> None:
        self.mission_dock.show()
        self.mission_dock.raise_()
        self.mission.open_hardware(kind)

    def _show_flipper(self) -> None:
        self.flipper_dock.show()
        self.flipper_dock.raise_()

    def _choose_capture_source(self) -> None:
        if self.running:
            QtWidgets.QMessageBox.information(self, "Matériel", "Arrêtez d'abord la réception (bouton Arrêter).")
            return
        self.source_box.setCurrentText(SOURCE_FILE)
        self._ask_capture_file()

    def _on_signal_menu(self, pos: QtCore.QPoint) -> None:
        table = self.sweep.table
        row = table.rowAt(pos.y())
        if row < 0:
            return
        table.selectRow(row)
        menu = QtWidgets.QMenu(self)
        add = menu.addAction("Ajouter à la liste blanche…")
        add.setEnabled(self.mission.mission is not None)
        if self.mission.mission is None:
            add.setText("Ajouter à la liste blanche… (ouvrez d'abord une mission)")
        listen = menu.addAction("Écouter en mode zoom")
        chosen = menu.exec(table.viewport().mapToGlobal(pos))
        if chosen is add:
            self.mission._ask_whitelist_add()
        elif chosen is listen:
            self.sweep._on_table_double_click(row, 0)

    def _protect_from_wheel(self, root: QtWidgets.QWidget) -> None:
        """La molette fait défiler le panneau sans changer une liste ou un nombre survolé par hasard.

        Il faut cliquer dans le champ pour le régler à la molette (évite de changer le gain ou
        la vue pendant un relevé en faisant défiler les réglages).
        """
        for w in root.findChildren(QtWidgets.QComboBox) + root.findChildren(QtWidgets.QAbstractSpinBox):
            w.setFocusPolicy(QtCore.Qt.StrongFocus)
            w.installEventFilter(self)

    def eventFilter(self, obj: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if (event.type() == QtCore.QEvent.Wheel and isinstance(obj, (QtWidgets.QComboBox, QtWidgets.QAbstractSpinBox))
                and not obj.hasFocus()):
            parent = obj.parentWidget()
            while parent is not None and not isinstance(parent, QtWidgets.QScrollArea):
                parent = parent.parentWidget()
            if parent is not None:
                QtCore.QCoreApplication.sendEvent(parent.verticalScrollBar(), event)
            return True
        return super().eventFilter(obj, event)

    def _mission_problem(self) -> str:
        if not self.sweep_mode:
            return "Les relevés se font en mode « Balayage large bande » : changez de mode, puis démarrez la réception."
        if self.sweep_source is None:
            return "Démarrez d'abord la réception (bouton « Démarrer »)."
        return ""

    @staticmethod
    def _section(title: str) -> QtWidgets.QLabel:
        label = QtWidgets.QLabel(f"<b>{title}</b>")
        label.setContentsMargins(0, 8, 0, 0)
        return label

    def _build_status(self) -> None:
        self.rate_status = QtWidgets.QLabel()
        self.peak_status = QtWidgets.QLabel()
        self.sat_status = QtWidgets.QLabel()
        self.sat_status.setStyleSheet("color: #ef5350; font-weight: bold;")
        sb = self.statusBar()
        sb.addWidget(self.rate_status)
        sb.addWidget(self.peak_status)
        sb.addPermanentWidget(self.sat_status)
        sb.addPermanentWidget(self.surveillance_status)
        sb.addPermanentWidget(self.region_status)

    # -- réglages persistants --------------------------------------------------
    def _load_settings(self) -> None:
        s = self._settings
        path = str(s.value("capture_path", "") or "")
        self.capture_path = path if path and Path(path).exists() else None
        self.source_box.setCurrentText(s.value("source", SOURCE_HACKRF))
        self._on_source_kind()
        self.freq_spin.setValue(float(s.value("center_mhz", 100.0)))
        idx = self.rate_box.findData(float(s.value("sample_rate", 10e6)))
        if idx >= 0:
            self.rate_box.setCurrentIndex(idx)
        self.lna_spin.setValue(int(s.value("lna_db", 16)))
        self.vga_spin.setValue(int(s.value("vga_db", 20)))
        idx = self.fft_box.findData(int(s.value("fft_size", 4096)))
        if idx >= 0:
            self.fft_box.setCurrentIndex(idx)
        self.window_box.setCurrentText(s.value("window", "Blackman-Harris"))
        self.avg_spin.setValue(int(s.value("frames", 8)))
        self.smooth_spin.setValue(float(s.value("smoothing", 0.5)))
        self.wf_low.setValue(float(s.value("wf_low", -100.0)))
        self.wf_high.setValue(float(s.value("wf_high", -20.0)))
        self.ext_lna.load(s)
        self.ext_lna_gain.setValue(self.ext_lna.gain_db)
        self._apply_external_lna()
        self.sweep.load_settings(s)
        self.listen.load_settings(s)
        self.mission.load_settings(s)
        self.mode_box.setCurrentText(s.value("mode", MODE_ZOOM))
        # L'ampli RF et le mode LNA externe ne sont jamais réactivés automatiquement au démarrage.

    def _save_settings(self) -> None:
        s = self._settings
        s.setValue("source", self.source_box.currentText())
        s.setValue("capture_path", self.capture_path or "")
        s.setValue("center_mhz", self.freq_spin.value())
        s.setValue("sample_rate", self.rate_box.currentData())
        s.setValue("lna_db", self.lna_spin.value())
        s.setValue("vga_db", self.vga_spin.value())
        s.setValue("fft_size", self.fft_box.currentData())
        s.setValue("window", self.window_box.currentText())
        s.setValue("frames", self.avg_spin.value())
        s.setValue("smoothing", self.smooth_spin.value())
        s.setValue("wf_low", self.wf_low.value())
        s.setValue("wf_high", self.wf_high.value())
        s.setValue("mode", self.mode_box.currentText())
        self.ext_lna.save(s)
        self.sweep.save_settings(s)
        self.listen.save_settings(s)
        self.mission.save_settings(s)
        s.sync()

    # -- source ----------------------------------------------------------------
    def _default_source_factory(self, kind: str) -> Source:
        if kind == SOURCE_SIMULATED:
            return SimulatedSource()
        if kind == SOURCE_FILE:
            return self._make_file_source()
        return HackRFSource()

    # -- capture IQ du PortaPack --------------------------------------------------
    @property
    def file_mode(self) -> bool:
        return self.source_box.currentText() == SOURCE_FILE

    def set_capture_file(self, path: Optional[str]) -> str:
        """Choisit la capture à rejouer ; renvoie sa description (ou lève CaptureFileError)."""
        if not path:
            self.capture_path = None
            self._on_source_kind()
            return ""
        capture = open_capture(path)
        self.capture_path = str(capture.path)
        self._on_source_kind()
        return capture.describe()

    def _make_file_source(self) -> Source:
        if not self.capture_path:
            raise ValueError("Choisissez d'abord la capture à rejouer (bouton « Choisir la capture »).")
        try:
            return CaptureFileSource(open_capture(self.capture_path))
        except (CaptureFileError, OSError) as exc:
            raise ValueError(f"Capture illisible : {exc}") from exc

    def _ask_capture_file(self) -> None:
        start = str(Path(self.capture_path).parent) if self.capture_path else str(Path.home())
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Capture IQ du PortaPack", start, "Captures PortaPack (*.C16 *.c16 *.C8 *.c8 *.TXT *.txt)")
        if not path:
            return
        try:
            self.set_capture_file(path)
        except CaptureFileError as exc:
            QtWidgets.QMessageBox.warning(self, "Capture", str(exc))
            return
        self.source_box.setCurrentText(SOURCE_FILE)

    def _on_source_kind(self) -> None:
        file_mode = self.file_mode
        self.file_button.setVisible(file_mode)
        self.file_label.setVisible(file_mode)
        if not file_mode:
            return
        if self.capture_path:
            try:
                text = open_capture(self.capture_path).describe()
            except CaptureFileError as exc:
                text = f"Capture illisible : {exc}"
            self.file_label.setText(text + "\nRejouée en boucle, en mode zoom. Gains et fréquence sont ceux "
                                    "de l'enregistrement.")
        else:
            self.file_label.setText("Aucune capture choisie.")

    @staticmethod
    def _default_sweep_factory(kind: str) -> SweepSource:
        if kind == SOURCE_SIMULATED:
            return SimulatedSweepSource()
        return HackRFSweepSource()

    @property
    def sweep_mode(self) -> bool:
        return self.mode_box.currentText() == MODE_SWEEP

    def sweep_gains(self) -> SweepGains:
        return SweepGains(lna_db=self.lna_spin.value() // 8 * 8, vga_db=self.vga_spin.value() // 2 * 2,
                          amp=self.amp_check.isChecked())

    def tuner_settings(self) -> TunerSettings:
        return TunerSettings(
            center_hz=self.freq_spin.value() * 1e6,
            sample_rate=float(self.rate_box.currentData()),
            lna_db=self.lna_spin.value() // 8 * 8,
            vga_db=self.vga_spin.value() // 2 * 2,
            amp=self.amp_check.isChecked(),
        )

    def start(self, interactive: bool = True) -> bool:
        """Démarre la réception. Sans ``interactive`` (surveillance automatique), aucune
        boîte de dialogue : l'erreur est gardée dans ``last_start_error``."""
        info = None
        self.last_start_error = ""
        kind = self.source_box.currentText()
        if kind == SOURCE_FILE and self.sweep_mode:
            self.last_start_error = "Une capture se rejoue en mode zoom : choisissez « " + MODE_ZOOM + " »."
            if interactive:
                QtWidgets.QMessageBox.information(self, "Capture", self.last_start_error)
            return False
        try:
            if self.sweep_mode:
                plan = self.sweep.plan()  # ValueError si la plage est invalide
                src = self.sweep_source = self._sweep_source_factory(kind)
                src.gains = self.sweep_gains()
                src.external_lna = self.ext_lna
                if self.discreet_hackrf:
                    src.lights = False
                elif self._hackrf_dark:
                    src.lights = True
                src.configure(plan)
            else:
                src = self.source = self._source_factory(kind)
                src.apply(self.tuner_settings())
                if isinstance(src, CaptureFileSource):
                    self._show_file_tuning(src)
            # Infos lues avant le flux : pas de requête de contrôle pendant la réception.
            try:
                info = src.device_info()
            except HackRFError as exc:  # firmware ne répondant pas à toutes les requêtes
                self.device_label.setText(f"{src.name} connecté\n(informations indisponibles : {exc})")
            src.start()
        except (HackRFError, ValueError, OSError) as exc:
            self._close_source()
            self.last_start_error = str(exc)
            if interactive:
                QtWidgets.QMessageBox.warning(self, "HackRF", str(exc))
            return False
        if self.sweep_mode:
            self.sweep.attach(self.sweep_source)
            self._note_lights(self.sweep_source)
        elif self.listen.enabled:
            self._start_listener()
        self.device = None
        if info:
            self.device = {"modele": info.board, "numeroSerie": info.serial, "firmware": info.firmware}
            text = f"{info.board}\nFirmware : {info.firmware}"
            if info.serial and info.serial != "-":
                text += f"\nN° de série : …{info.serial[-8:]}"
            if info.library and info.library != "-":
                text += f"\nlibhackrf : {info.library}"
            self.device_label.setText(text)
        self.source_box.setEnabled(False)
        self.file_button.setEnabled(False)
        self.processor.reset()
        self._frames, self._fps_t0 = 0, time.monotonic()
        self.timer.start()
        return True

    def _note_lights(self, src: SweepSource) -> None:
        lights = getattr(src, "lights", None)
        self.hackrf_lights_error = getattr(src, "lights_error", "")
        if lights is None:
            return
        self._hackrf_dark = not lights
        if self.hackrf_lights_error:
            self.hackrf_lights_error = ("voyants du HackRF non " + ("éteints" if not lights else "rallumés")
                                        + f" : {self.hackrf_lights_error}")

    def start_unattended(self) -> str:
        """Surveillance automatique : balayage démarré sans dialogue ; renvoie l'erreur ou ""."""
        if self.running:
            self.stop_unattended()
        if not self.sweep_mode:
            self.mode_box.setCurrentText(MODE_SWEEP)
        ok = self.start(interactive=False)
        self._set_start_button(ok)
        return "" if ok else (self.last_start_error or "réception impossible")

    def stop_unattended(self) -> None:
        if self.running:
            self.stop()
        self._set_start_button(False)

    def _set_start_button(self, on: bool) -> None:
        self.start_button.blockSignals(True)
        self.start_button.setChecked(on)
        self.start_button.blockSignals(False)
        self.start_button.setText("Arrêter" if on else "Démarrer")

    def stop(self) -> None:
        self.timer.stop()
        self._close_source()
        self.source_box.setEnabled(True)
        self.file_button.setEnabled(True)
        self.freq_spin.setEnabled(True)
        self.rate_box.setEnabled(True)
        self.device_label.setText("Aucun appareil")
        self.rate_status.setText("Réception arrêtée")

    @property
    def running(self) -> bool:
        return self.source is not None or self.sweep_source is not None

    def _close_source(self) -> None:
        self._stop_listener()
        if self.source is not None:
            try:
                self.source.close()
            finally:
                self.source = None
        if self.sweep_source is not None:
            self.sweep.attach(None)
            try:
                self.sweep_source.close()
            finally:
                self.sweep_source = None

    def _on_start_toggled(self, checked: bool) -> None:
        if checked:
            # L'ouverture du HackRF peut prendre plusieurs secondes : on le montre, et
            # le bouton désactivé ignore les clics faits pendant l'attente (sinon un
            # second clic arrêterait aussitôt la réception).
            self.start_button.setEnabled(False)
            self.start_button.setText("Connexion…")
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                ok = self.start()
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
                QtWidgets.QApplication.processEvents()
                self.start_button.setEnabled(True)
            if not ok:
                self.start_button.blockSignals(True)
                self.start_button.setChecked(False)
                self.start_button.blockSignals(False)
                self.start_button.setText("Démarrer")
                return
            self.start_button.setText("Arrêter")
        else:
            self.stop()
            self.start_button.setText("Démarrer")

    def _apply_tuner(self) -> None:
        self._update_resolution()
        if self.sweep_source is not None:
            try:
                self.sweep_source.apply_gains(self.sweep_gains())
            except HackRFError as exc:
                self.statusBar().showMessage(str(exc), 5000)
            return
        if self.source is None:
            return
        try:
            self.source.apply(self.tuner_settings())
        except HackRFError as exc:
            self.statusBar().showMessage(str(exc), 5000)
        self.processor.reset()

    def _apply_display(self) -> None:
        self._update_resolution()
        self.processor.reconfigure(SpectrumConfig(
            fft_size=int(self.fft_box.currentData()),
            window=self.window_box.currentText(),
            frames_per_update=self.avg_spin.value(),
            smoothing=self.smooth_spin.value(),
        ))

    def _update_resolution(self) -> None:
        rbw = float(self.rate_box.currentData()) / int(self.fft_box.currentData())
        self.resolution_label.setText(f"{rbw / 1e3:.2f} kHz par case")

    def _on_maxhold(self, enabled: bool) -> None:
        self.processor.max_hold_enabled = enabled
        self.processor.reset_max_hold()

    def _apply_levels(self) -> None:
        self.view.set_levels(self.wf_low.value(), self.wf_high.value())
        self.sweep.view.set_levels(self.wf_low.value(), self.wf_high.value())

    def _auto_levels(self) -> None:
        view = self.sweep.view if self.sweep_mode else self.view
        low, high = view.auto_levels()
        (self.view if self.sweep_mode else self.sweep.view).set_levels(low, high)
        for spin, v in ((self.wf_low, low), (self.wf_high, high)):
            spin.blockSignals(True)
            spin.setValue(v)
            spin.blockSignals(False)

    def _on_tune_requested(self, hz: float) -> None:
        """Double-clic en zoom : se caler sur ce signal.

        Pendant l'écoute, le signal devient la fréquence d'écoute et le centre est
        décalé de 250 kHz pour que la raie du centre (DC) ne tombe pas dans le canal.
        """
        if self.listen.enabled:
            self.listen.set_frequency(hz)
            self.freq_spin.setValue((self.listen.settings().listen_hz - LISTEN_OFFSET_HZ) / 1e6)
        else:
            self.freq_spin.setValue(hz / 1e6)

    def _on_sweep_tune(self, hz: float) -> None:
        """Double-clic en balayage : passer en zoom sur ce signal (comme « JMP » du Looking Glass).

        La fréquence d'écoute prend aussi cette valeur.
        """
        self.listen.set_frequency(hz, snap_to_step=False)
        center = hz - LISTEN_OFFSET_HZ if self.listen.enabled else hz
        self.freq_spin.setValue(center / 1e6)
        self.mode_box.setCurrentText(MODE_ZOOM)

    # -- écoute ----------------------------------------------------------------
    def _on_listen_requested(self, hz: float) -> None:
        """Clic simple sur le spectre (ou repère déplacé) : nouvelle fréquence d'écoute."""
        if not self.sweep_mode:
            self.listen.set_frequency(hz)

    def _show_file_tuning(self, src: CaptureFileSource) -> None:
        """Fréquence du fichier affichée, réglages de réception figés pendant la relecture."""
        self.freq_spin.blockSignals(True)
        self.freq_spin.setValue(src.capture.center_hz / 1e6)
        self.freq_spin.blockSignals(False)
        self.freq_spin.setEnabled(False)
        self.rate_box.setEnabled(False)
        rbw = src.capture.sample_rate / int(self.fft_box.currentData())
        self.resolution_label.setText(f"{rbw / 1e3:.2f} kHz par case".replace(".", ","))

    def _listen_problem(self) -> str:
        """Texte d'alerte si le canal écouté est mal placé dans la fenêtre reçue."""
        ls = self.listen.settings()
        if isinstance(self.source, CaptureFileSource):
            rate, center = self.source.settings.sample_rate, self.source.settings.center_hz
        else:
            rate, center = float(self.rate_box.currentData()), self.freq_spin.value() * 1e6
        offset = ls.listen_hz - center
        if abs(offset) + ls.bandwidth_hz / 2 > 0.4 * rate:
            return "Fréquence d'écoute hors de la fenêtre reçue : niveau et son coupés."
        if abs(offset) < ls.bandwidth_hz / 2 + DC_GUARD_HZ:
            return ("Fréquence d'écoute sur la raie du centre (DC) : double-cliquez sur le signal "
                    "pour décaler le centre de 250 kHz.")
        return ""

    def _recenter_for_listening(self) -> None:
        """Si l'écoute sort de la fenêtre ou tombe sur le DC, déplacer le centre."""
        if self._listen_problem() and not isinstance(self.source, CaptureFileSource):
            self.freq_spin.setValue((self.listen.settings().listen_hz - LISTEN_OFFSET_HZ) / 1e6)

    def _on_listen_changed(self) -> None:
        ls = self.listen.settings()
        channel = (ls.listen_hz, ls.bandwidth_hz, ls.mode)
        if self.listen.enabled and channel != self._last_channel:
            # Seulement si le canal a changé : un réglage de volume ne déplace pas la vue.
            self._recenter_for_listening()
        self._last_channel = channel
        if self.listener is not None:
            self.listener.update(self.listen.settings())
        self._update_channel_marker()

    def _on_listen_enabled(self, enabled: bool) -> None:
        self.listen.meter.setVisible(enabled)
        if enabled:
            self._recenter_for_listening()
            if self.source is not None:
                self._start_listener()
        else:
            self._stop_listener()
        self._update_channel_marker()

    def _update_channel_marker(self) -> None:
        if not self.listen.enabled:
            self.view.set_channel(None)
            return
        ls = self.listen.settings()
        if ls.mode == "USB":
            low, high = ls.listen_hz, ls.listen_hz + ls.bandwidth_hz
        elif ls.mode == "LSB":
            low, high = ls.listen_hz - ls.bandwidth_hz, ls.listen_hz
        else:
            low, high = ls.listen_hz - ls.bandwidth_hz / 2, ls.listen_hz + ls.bandwidth_hz / 2
        self.view.set_channel(ls.listen_hz, low, high)

    def _start_listener(self) -> None:
        if self.listener is not None or self.source is None:
            return
        fifo: Optional[AudioFifo] = None
        self._audio_error = ""
        try:
            self.audio = self._audio_factory()
            self.audio.start()
            fifo = self.audio.fifo
        except AudioUnavailable as exc:
            self.audio = None
            self._audio_error = str(exc)
        self.listener = Listener(self.source, self.listen.settings(), fifo)
        self.listener.start()
        self._level_t = 0.0
        self.listen.clear_levels()

    def _stop_listener(self) -> None:
        if self.listener is not None:
            self.listener.stop()
            self.listener = None
        if self.audio is not None:
            self.audio.stop()
            self.audio = None

    def _refresh_listen(self) -> None:
        if self.listener is None:
            self.listen.set_status(self._listen_problem() if self.listen.enabled else "")
            return
        items = self.listener.levels_since(self._level_t)
        if items:
            self._level_t = items[-1][0]
        self.listen.add_levels(items, self.listener.squelch_open)
        if self.locator is not None and self.locator.isVisible():
            self.locator.feed_hackrf(items)
        problems = [p for p in (self.listener.error, self._audio_error, self._listen_problem()) if p]
        self.listen.set_status("\n".join(problems))

    def _on_mode_changed(self) -> None:
        sweep = self.sweep_mode
        self.mode_stack.setCurrentIndex(1 if sweep else 0)
        self.central_stack.setCurrentIndex(1 if sweep else 0)
        if self.running:
            # Un seul HackRF : on arrête un mode avant de relancer l'autre.
            self.timer.stop()
            self._close_source()
            if not self.start():
                self.stop()
                self.start_button.blockSignals(True)
                self.start_button.setChecked(False)
                self.start_button.blockSignals(False)
                self.start_button.setText("Démarrer")

    # -- mode amplificateur faible bruit (LNA externe) -------------------------
    def set_external_lna(self, on: bool) -> None:
        """Active ou coupe le mode LNA externe (case de « Gains » ou du panneau Mission)."""
        if on == self.ext_lna.enabled:
            self._sync_lna_checks(on)
            return
        if self.mission.recorder is not None:
            # Changer de mode pendant un relevé mélangerait niveaux corrigés et non corrigés.
            self._sync_lna_checks(self.ext_lna.enabled)
            self.statusBar().showMessage("Relevé en cours : terminez-le avant de brancher ou débrancher le LNA.", 8000)
            return
        if on:
            self._if_gain_before_lna = self.lna_spin.value()
            new_if, amp, msg = internal_gains_with_lna(self.lna_spin.value(), self.amp_check.isChecked())
            self.amp_check.setChecked(amp)
            self.lna_spin.setValue(new_if)
            if msg:
                self.statusBar().showMessage(msg, 10000)
        elif self._if_gain_before_lna is not None:
            # Gain IF d'avant le LNA rétabli ; l'ampli RF interne, lui, reste coupé.
            self.lna_spin.setValue(self._if_gain_before_lna)
            self._if_gain_before_lna = None
        self.ext_lna.enabled = on
        self._sync_lna_checks(on)
        self._apply_external_lna()

    def _sync_lna_checks(self, on: bool) -> None:
        for box in (self.ext_lna_check, self.mission.ext_amp_check):
            if box.isChecked() != on:
                box.blockSignals(True)
                box.setChecked(on)
                box.blockSignals(False)

    def _apply_external_lna(self) -> None:
        self.ext_lna.gain_db = float(self.ext_lna_gain.value())
        gain = int(round(self.ext_lna.gain_db))
        self.mission.ext_amp_check.setText(f"Ampli externe (LNA) {gain} dB branché")
        suffix = " (LNA déduit)" if self.ext_lna.enabled else ""
        self.view.set_unit("dBFS" + suffix)
        self.sweep.view.set_unit("dB" + suffix)
        if self.sweep_source is not None and hasattr(self.sweep_source, "set_external_lna"):
            self.sweep_source.set_external_lna(self.ext_lna)
        self.processor.reset_max_hold()
        self._update_lna_label()
        if self.mission.recorder is None and self.sweep.reference is not None:
            self.mission._show_reference_warning()

    def _update_lna_label(self) -> None:
        if not self.ext_lna.enabled:
            self.ext_lna_label.setText("")
            return
        limit = f"{self.ext_lna.max_antenna_dbm():.0f}".replace("-", "−")
        text = (f"{self.ext_lna.describe()} : niveaux ramenés à l'antenne. Saturation plus rapide : "
                f"le HackRF dépasse sa limite (−5 dBm) dès {limit} dBm à l'antenne. Éloignez l'antenne "
                "des émetteurs proches (téléphone, box, borne Wi-Fi). Pas d'émission dans ce mode.")
        if self.amp_check.isChecked():
            text += " Ampli RF interne ET LNA externe : saturation très probable, coupez l'ampli interne."
        self.ext_lna_label.setText(text)

    def _ask_lna_bands(self) -> None:
        text, ok = QtWidgets.QInputDialog.getMultiLineText(
            self, "Gain du LNA externe par bande",
            "Gain mesuré, une bande par ligne en MHz : « début-fin gain », par exemple « 50-1000 22 ».\n"
            "Hors de ces bandes, le gain unique s'applique. Laisser vide pour n'utiliser que le gain unique.",
            self.ext_lna.bands_text())
        if not ok:
            return
        try:
            self.ext_lna.set_bands_text(text)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "LNA externe", str(exc))
            return
        self._apply_external_lna()

    def hackrf_tx_problem(self) -> str:
        """Raison d'interdire une émission du HackRF ("" si rien ne s'y oppose)."""
        return regions.tx_problem() or (LNA_TX_BLOCKED if self.ext_lna.enabled else "")

    # -- boucle d'affichage ----------------------------------------------------
    def refresh(self) -> None:
        if self.sweep_source is not None:
            self._refresh_sweep()
            return
        if self.source is None:
            return
        iq = self.source.read_latest(self.processor.samples_needed)
        if iq is None:
            return
        settings = self.source.settings
        db = self.processor.process(iq)
        freqs = frequency_axis(settings.center_hz, settings.sample_rate, db.size)
        held = self.processor.max_hold if self.processor.max_hold_enabled else None
        offset = self.ext_lna.offsets(freqs)
        if offset is not None:  # LNA externe : niveaux ramenés à l'antenne
            db = db - offset
            held = held - offset if held is not None else None
        self.view.set_axis(freqs)
        self.view.update_spectrum(db, held)
        self.intermittent.feed(freqs, db, unit="dBFS")

        f, level = peak(freqs, db)
        lna = " (LNA déduit)" if offset is not None else ""
        self.peak_status.setText(f"Pic : {f / 1e6:.4f} MHz, {level:.1f} dBFS{lna}")
        sat = saturation_ratio(iq)
        if sat <= SATURATION_THRESHOLD:
            self.sat_status.setText("")
        elif offset is not None:
            self.sat_status.setText("SATURATION avec le LNA externe : éloignez l'antenne ou débranchez le LNA")
        else:
            self.sat_status.setText("SATURATION : baissez les gains")
        self._refresh_listen()

        if isinstance(self.source, CaptureFileSource):
            src = self.source
            self._count_frame(lambda: f"Relecture {src.position_s:.1f} s / {src.capture.duration_s:.1f} s"
                              .replace(".", ","))
        else:
            self._count_frame(lambda: f"{self.source.samples_per_second / 1e6:.2f} Méch./s reçus")

    def _count_frame(self, describe: Callable[[], str]) -> None:
        self._frames += 1
        now = time.monotonic()
        if now - self._fps_t0 >= 1.0:
            self.fps = self._frames / (now - self._fps_t0)
            self._frames, self._fps_t0 = 0, now
            self.rate_status.setText(f"{describe()}, {self.fps:.0f} images/s")

    def _refresh_sweep(self) -> None:
        frame = self.sweep.refresh()
        if frame is None:
            return
        if frame.new_sweeps and frame.peak is not None:
            i = int(np.nanargmax(frame.peak))
            freqs = self.sweep_source.assembler.freqs
            offset = self.sweep_source.level_offset() if hasattr(self.sweep_source, "level_offset") else None
            lna = " (LNA déduit)" if offset is not None else ""
            self.peak_status.setText(f"Pic : {freqs[i] / 1e6:.4f} MHz, {frame.peak[i]:.1f} dB{lna}")
            # La saturation se juge sur le niveau que voit le HackRF, avant déduction du LNA.
            raw = frame.peak + offset if offset is not None else frame.peak
            if not np.nanmax(raw) > SWEEP_SATURATION_DB:
                self.sat_status.setText("")
            elif offset is not None:
                self.sat_status.setText("Saturation proche avec le LNA externe : éloignez l'antenne ou débranchez le LNA")
            else:
                self.sat_status.setText("Niveau proche de la saturation : baissez les gains")
            self.intermittent.feed(freqs, frame.peak, unit="dB",
                                   threshold_db=self.sweep.effective_threshold(frame.new_sweeps),
                                   floor=self.sweep._floor)
            if self.antenna_test is not None and self.antenna_test.measuring:
                self.antenna_test.feed(freqs, frame.peak, frame.mean, frame.new_sweeps)
            if self.pc_noise is not None and self.pc_noise.measuring:
                self.pc_noise.feed(freqs, frame.peak, frame.mean, frame.new_sweeps)
        self._count_frame(lambda: f"{frame.total_sweeps} balayages ({frame.sweeps_per_second:.1f}/s)")

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self._save_settings()
        self.surveillance.shutdown()
        self.kit_objects.shutdown()
        if self.locator is not None:
            self.locator.shutdown()
        self.mission.shutdown()
        self.flipper.shutdown()
        if self.stimulation is not None:
            self.stimulation.shutdown()
        if self.correlation is not None:
            self.correlation.shutdown()
        if self.antenna_test is not None:
            self.antenna_test.shutdown()
        if self.pc_noise is not None:
            self.pc_noise.shutdown()
        self.intermittent.shutdown()
        self.timeline.shutdown()
        self.sweep.shutdown()
        self.stop()
        super().closeEvent(event)
