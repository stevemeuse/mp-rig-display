"""MP Rig Display main window, in the MP Rotor Control / MP Power Meter style."""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import QByteArray, QSize, Qt, QTimer
from PyQt6.QtGui import QAction, QActionGroup, QIcon, QKeySequence, QPalette
from PyQt6.QtWidgets import (QApplication, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                             QMainWindow, QMenu, QVBoxLayout, QWidget)

from . import __author__, __url__, __version__
from .helpmenu import show_about, show_user_guide
from .hamlib import AGC_NAMES, PERCENT_LEVELS, RigCaps, RigClient, RigState, format_freq
from .kpod import KPod, ROCKER_CENTER, ROCKER_LEFT, ROCKER_RIGHT
from .settings import KPOD_STEPS, Settings
from .settings_base import with_profile
from .setup_dialog import SetupDialog
from .style import (BAD_COLOR, BG_COLOR, DIM_TEXT, FORWARD_COLOR, GOOD_COLOR, REFLECTED_COLOR,
                    TEXT_COLOR, WARN_COLOR, PillButton, ReadoutBox)
from .theme import THEMES, ThemeManager
from .updates import Updates
from .widgets import FrequencyDisplay, LevelBox, LevelSlider, SMeter

APP_NAME = "MP Rig Display"
ROOT = Path(__file__).resolve().parent.parent

# Hamlib mode -> button text
MODE_LABELS = {"LSB": "LSB", "USB": "USB", "CW": "CW", "CWR": "CW-R", "AM": "AM", "FM": "FM",
               "RTTY": "RTTY", "RTTYR": "RTTY-R", "PKTUSB": "DATA", "PKTLSB": "DATA-L",
               "PKTFM": "DATA-FM", "WFM": "WFM", "FMN": "FM-N", "AMS": "SAM", "DSB": "DSB"}
MODE_ORDER = ["LSB", "USB", "CW", "CWR", "AM", "FM", "RTTY", "RTTYR", "PKTUSB", "PKTLSB", "PKTFM"]

# band, low Hz, high Hz, default spot (Hz, mode) when the band has no memory yet
BANDS = [("160", 1_800_000, 2_000_000, (1_900_000, "LSB")),
         ("80", 3_500_000, 4_000_000, (3_800_000, "LSB")),
         ("60", 5_330_500, 5_406_400, (5_357_000, "USB")),
         ("40", 7_000_000, 7_300_000, (7_200_000, "LSB")),
         ("30", 10_100_000, 10_150_000, (10_120_000, "CW")),
         ("20", 14_000_000, 14_350_000, (14_200_000, "USB")),
         ("17", 18_068_000, 18_168_000, (18_130_000, "USB")),
         ("15", 21_000_000, 21_450_000, (21_300_000, "USB")),
         ("12", 24_890_000, 24_990_000, (24_950_000, "USB")),
         ("10", 28_000_000, 29_700_000, (28_400_000, "USB")),
         ("6", 50_000_000, 54_000_000, (50_125_000, "USB")),
         ("2", 144_000_000, 148_000_000, (144_200_000, "USB")),
         ("70cm", 420_000_000, 450_000_000, (432_100_000, "USB"))]

# Function toggles: (hamlib name, button text, tooltip). PRE and ATT are levels.
FUNCS = [("PRE", "PRE", "Preamp"), ("ATT", "ATT", "Attenuator"),
         ("NB", "NB", "Noise blanker"), ("NR", "NR", "Noise reduction"),
         ("ANF", "ANF", "Automatic notch"), ("APF", "APF", "Audio peak filter"),
         ("VOX", "VOX", "Voice-operated transmit"), ("COMP", "COMP", "Speech processor"),
         ("RIT", "RIT", "Receive incremental tuning"), ("XIT", "XIT", "Transmit incremental tuning"),
         ("TUNER", "ATU", "Antenna tuner in line"), ("LOCK", "LOCK", "Lock the VFO knob")]

# Read-outs: (hamlib level, label, sample)
LEVELS = [("RFPOWER", "Power", "100 W"), ("AF", "AF Gain", "100 %"), ("RF", "RF Gain", "100 %"),
          ("SQL", "Squelch", "100 %"), ("KEYSPD", "Keyer", "50 wpm"), ("NR", "NR Level", "100 %"),
          ("MICGAIN", "Mic", "100 %"), ("COMP", "Comp", "100 %"), ("AGC", "AGC", "Super fast")]

# Vertical sliders right of the mode / band / function buttons: (hamlib level, label, tooltip)
SLIDERS = [("AF", "AF", "AF gain (volume)"), ("RF", "RF", "RF gain")]

# View ▸ Layout: Full is everything; Compact is the VFO panel, its buttons and
# small mode / band buttons.
# Minimal is the frequency panel alone, for information only.
LAYOUTS = (("full", "&Full", "Ctrl+Shift+1"),
           ("compact", "&Compact", "Ctrl+Shift+2"),
           ("minimal", "M&inimal", "Ctrl+Shift+3"))
DEFAULT_SIZES = {"full": QSize(1000, 470), "compact": QSize(560, 0)}   # Minimal fits its contents

# K-Pod: in the RIT/XIT position the knob moves the offset RIT_STEP Hz every RIT_TICKS
# ticks (500 Hz a turn), up to the K3's limit. On its way between VFO A and RIT/XIT the
# rocker passes VFO B, so it has to stay put for ROCKER_MS before the VFO changes.
RIT_STEP, RIT_TICKS, RIT_MAX = 10, 4, 9990
ROCKER_MS = 150

OK_COLOR = GOOD_COLOR.name()
ERR_COLOR = BAD_COLOR.name()


def band_of(hz: int | None) -> str | None:
    if hz is None:
        return None
    for name, lo, hi, _spot in BANDS:
        if lo <= hz <= hi:
            return name
    return None


def parse_freq(text: str) -> int | None:
    """'14.074' / '14074' / '14074000' / '14.074.000' / '7,074.5 kHz' -> Hz."""
    t = text.strip().lower().replace(",", "").replace(" ", "")
    unit = None
    for suffix, mult in (("mhz", 1_000_000), ("khz", 1000), ("hz", 1)):
        if t.endswith(suffix):
            t, unit = t[: -len(suffix)], mult
            break
    if t.count(".") > 1:                       # 14.074.000: dotted Hz
        t, unit = t.replace(".", ""), 1
    try:
        v = float(t)
    except ValueError:
        return None
    if unit is None:
        unit = 1_000_000 if v < 1000 else (1000 if v < 1_000_000 else 1)
    hz = int(round(v * unit))
    return hz if hz > 0 else None


def fmt_offset(hz: int) -> str:
    return f"{hz / 1000:+.2f} kHz"


def kpod_actions() -> list[tuple[str, str]]:
    """(action, label) for everything a K-Pod button can do."""
    return [("", "Nothing"),
            *((f"band:{name}", f"Band {MainWindow._band_text(name, compact=False)}") for name, *_ in BANDS),
            *((f"mode:{m}", f"Mode {MODE_LABELS[m]}") for m in MODE_ORDER),
            *((f"func:{name}", f"{text} on / off") for name, text, _ in FUNCS),
            ("split", "Split on / off"), ("copy", "A=B"), ("swap", "A/B"),
            ("ant", "Next antenna"), ("rx_ant", "RX ANT on / off"),
            ("step", "Next tuning step"), ("atu", "ATU Tune (transmits)")]


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, theme: ThemeManager | None = None):
        super().__init__()
        self.settings = settings
        self.theme = theme
        self.caps = RigCaps()
        self.rig = RigClient(self)
        self.rig.connectedChanged.connect(self._on_connected_changed)
        self.rig.capsChanged.connect(self._on_caps)
        self.rig.stateChanged.connect(self._on_state)
        self.rig.statusMessage.connect(lambda t: self.message(t))
        self.rig.errorOccurred.connect(lambda t: self.message(t, error=True, timeout=6))
        self.rig.known_bad = settings.refused_queries()
        self.rig.droppedChanged.connect(self._on_refused)
        self.updates = Updates(self, lambda: self.settings, APP_NAME, __version__, __url__)
        self.kpod = KPod(self)
        self.kpod.turned.connect(self._kpod_turned)
        self.kpod.pressed.connect(self._kpod_pressed)
        self.kpod.rockerMoved.connect(self._kpod_rocker)
        self.kpod.statusChanged.connect(self._kpod_status)
        self._rit_ticks = 0
        self._rocker_timer = QTimer(self, interval=ROCKER_MS, singleShot=True,
                                    timeout=self._apply_rocker)
        self._msg_error = False
        self._layout: str | None = None
        self.conn_override: tuple[tuple[str, int], tuple[str, int]] | None = None
        self._build_ui()
        self._build_menus()
        self._apply_settings()
        self._show_offline()

    # ---- UI ----------------------------------------------------------------
    def _build_ui(self) -> None:
        canvas = QWidget()
        pal = canvas.palette()
        pal.setColor(QPalette.ColorRole.Window, BG_COLOR)
        pal.setColor(QPalette.ColorRole.WindowText, TEXT_COLOR)
        canvas.setPalette(pal)
        canvas.setAutoFillBackground(True)

        # top row: VFO A / B, A=B, Split ... radio name, RX/TX
        self.top_row = QWidget()
        top = QHBoxLayout(self.top_row)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(4)
        self.b_vfo_a = PillButton("VFO A", "Receive on VFO A", checkable=True)
        self.b_vfo_b = PillButton("VFO B", "Receive on VFO B", checkable=True)
        self.b_vfo_a.clicked.connect(lambda: self._set_vfo("VFOA"))
        self.b_vfo_b.clicked.connect(lambda: self._set_vfo("VFOB"))
        self.b_copy = PillButton("A=B", "Copy VFO A to VFO B")
        self.b_copy.clicked.connect(lambda: self.rig.vfo_op("CPY"))
        self.b_swap = PillButton("A/B", "Swap VFO A and VFO B")
        self.b_swap.clicked.connect(lambda: self.rig.vfo_op("XCHG"))
        self.b_split = PillButton("Split", "Transmit on the other VFO", checkable=True,
                                  fill=WARN_COLOR.darker(130))
        self.b_split.clicked.connect(lambda on: self.rig.set_split(on))
        self.b_atu = PillButton("ATU Tune", "Tap ATU TUNE: the internal tuner tunes, and the radio "
                                            "transmits while it does", fill=BAD_COLOR)
        self.b_atu.clicked.connect(self.atu_tune)
        self.b_ant = PillButton("ANT 1", "Switch to the next antenna port "
                                         "(not while transmitting)")
        self.b_ant.clicked.connect(self.next_antenna)
        self.b_rx_ant = PillButton("RX ANT", "Receive on the separate RX antenna input",
                                   checkable=True)
        self.b_rx_ant.clicked.connect(lambda on: self.rig.set_level("rx_ant", 1 if on else 0))
        for b in (self.b_vfo_a, self.b_vfo_b, self.b_copy, self.b_swap):
            top.addWidget(b)
        top.addSpacing(10)
        top.addWidget(self.b_split)
        top.addSpacing(10)
        top.addWidget(self.b_ant)
        top.addWidget(self.b_rx_ant)
        top.addWidget(self.b_atu)
        top.addStretch(1)
        self.radio_box = ReadoutBox("Radio", sample="Elecraft K3S")
        self.radio_box.setToolTip("Hamlib backend reported by rigctld")
        self.txrx_box = ReadoutBox("PTT", sample="TX")
        top.addWidget(self.radio_box)
        top.addWidget(self.txrx_box)

        # frequency + S-meter on the left, read-out grid on the right
        self.freq = FrequencyDisplay()
        self.freq.tuneRequested.connect(self.rig.set_freq)
        self.freq.editRequested.connect(self.enter_frequency)
        self.freq.sizeHintChanged.connect(self._refit)
        self.smeter = SMeter()
        left = QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(self.freq)
        left.addWidget(self.smeter)
        left.addStretch(1)

        self.level_boxes: dict[str, LevelBox] = {}
        self.levels_panel = QWidget()
        grid = QGridLayout(self.levels_panel)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        for i, (name, label, sample) in enumerate(LEVELS):
            box = LevelBox(label, sample)
            box.wheeled.connect(lambda steps, n=name: self._nudge_level(n, steps))
            self.level_boxes[name] = box
            grid.addWidget(box, i // 2, i % 2)
        self.offset_box = ReadoutBox("RIT/XIT", sample="+9.99 kHz")
        self.offset_box.setToolTip("RIT / XIT offset")
        grid.addWidget(self.offset_box, len(LEVELS) // 2, len(LEVELS) % 2)
        self.swr_box = ReadoutBox("SWR", sample="99.9")
        self.swr_box.setToolTip("SWR while transmitting")
        self.swr_box.hide()
        grid.setRowStretch(len(LEVELS) // 2 + 2, 1)
        self.levels_grid = grid

        mid = QHBoxLayout()
        mid.setSpacing(10)
        mid.addLayout(left, 1)
        mid.addWidget(self.levels_panel)

        # rows of buttons: mode, band, functions
        self.mode_row, self.mode_buttons = self._button_row()
        self.band_row, self.band_buttons = self._button_row()
        for name, *_ in BANDS:
            b = PillButton(self._band_text(name, compact=False),
                           "Go to the last spot used on this band", checkable=True)
            b.clicked.connect(lambda _=False, n=name: self.go_band(n))
            self.band_buttons[name] = b
            self.band_row.layout().insertWidget(self.band_row.layout().count() - 1, b)
        self.func_row, self.func_buttons = self._button_row()
        for name, text, tip in FUNCS:
            b = PillButton(text, tip, checkable=True)
            b.clicked.connect(lambda on, n=name: self._toggle_func(n, on))
            self.func_buttons[name] = b
            self.func_row.layout().insertWidget(self.func_row.layout().count() - 1, b)

        outer = QVBoxLayout(canvas)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(10)
        self.outer = outer
        outer.addWidget(self.top_row)
        outer.addLayout(mid)
        self.row_labels: list[QLabel] = []
        self.func_panel = self._labelled("Functions", self.func_row)
        self.mode_panel = self._labelled("Mode", self.mode_row)
        self.band_panel = self._labelled("Band", self.band_row)
        rows = QVBoxLayout()
        rows.addWidget(self.mode_panel)
        rows.addWidget(self.band_panel)
        rows.addWidget(self.func_panel)
        rows.addStretch(1)
        self.rows = rows

        # AF / RF gain sliders, right of the rows
        self.sliders: dict[str, LevelSlider] = {}
        self.slider_panel = QWidget()
        sl = QHBoxLayout(self.slider_panel)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(4)
        for name, label, tip in SLIDERS:
            slider = LevelSlider(label)
            slider.setToolTip(f"{tip}: drag up or down, or use the mouse wheel")
            slider.moved.connect(lambda v, n=name: self.rig.slide_level(n, v))
            slider.wheeled.connect(lambda steps, n=name: self._nudge_level(n, steps))
            self.sliders[name] = slider
            sl.addWidget(slider)
        lower = QHBoxLayout()
        lower.setSpacing(10)
        lower.addLayout(rows, 1)
        lower.addWidget(self.slider_panel)
        outer.addLayout(lower, 1)
        canvas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        canvas.customContextMenuRequested.connect(self._context_menu)
        self.setCentralWidget(canvas)

        sb = self.statusBar()
        sb.setStyleSheet(f"QStatusBar {{ background: {BG_COLOR.name()}; }}"
                         f"QStatusBar, QStatusBar QLabel {{ color: {DIM_TEXT.name()}; }}"
                         "QStatusBar::item { border: none; }")
        self.st_msg = QLabel()
        self.conn_label = QLabel()
        sb.addWidget(self.st_msg, 1)
        self.kpod_label = QLabel()
        self.kpod_label.hide()
        sb.addPermanentWidget(self.kpod_label)
        sb.addPermanentWidget(self.conn_label)
        self.resize(1000, 470)

    @staticmethod
    def _button_row() -> tuple[QWidget, dict[str, PillButton]]:
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addStretch(1)
        return w, {}

    @staticmethod
    def _band_text(name: str, compact: bool) -> str:
        if compact or name.endswith("cm"):
            return name
        return f"{name} m"

    def _labelled(self, text: str, row: QWidget) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lab = QLabel(text.upper())
        pal = lab.palette()
        pal.setColor(QPalette.ColorRole.WindowText, DIM_TEXT)
        lab.setPalette(pal)
        lab.setFixedWidth(lab.fontMetrics().horizontalAdvance("FUNCTIONS") + 12)
        self.row_labels.append(lab)
        lay.addWidget(lab)
        lay.addWidget(row, 1)
        return w

    def _build_menus(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&Main")
        a = m.addAction("&Setup…", self.open_setup)
        a.setShortcut(QKeySequence("Ctrl+,"))
        a = m.addAction("Re&connect", self.start)
        a.setShortcut(QKeySequence("Ctrl+Shift+R"))
        m.addSeparator()
        a = m.addAction("&Quit", self.close)
        a.setShortcut(QKeySequence.StandardKey.Quit)

        v = mb.addMenu("&Radio")
        a = v.addAction("Enter &frequency…", self.enter_frequency)
        a.setShortcut(QKeySequence("Ctrl+F"))
        v.addSeparator()
        for key, delta in (("Up", 1), ("Down", -1), ("PgUp", 10), ("PgDown", -10)):
            a = v.addAction(f"Tune {'up' if delta > 0 else 'down'} {abs(delta) * 100} Hz",
                            lambda d=delta: self._tune_by(d * 100))
            a.setShortcut(QKeySequence(key))

        w = mb.addMenu("&View")
        lg = QActionGroup(self)
        self.layout_actions: dict[str, QAction] = {}
        for key, label, sc in LAYOUTS:
            a = QAction(label, self, checkable=True)
            a.setShortcut(QKeySequence(sc))
            a.triggered.connect(lambda _=False, k=key: self.set_layout(k))
            lg.addAction(a)
            w.addAction(a)
            self.layout_actions[key] = a
        w.addSeparator()
        self.act_top = QAction("Always on &top", self, checkable=True)
        self.act_top.toggled.connect(self.set_on_top)
        w.addAction(self.act_top)
        w.addSeparator()
        t = w.addMenu("T&heme")
        tg = QActionGroup(self)
        self.theme_actions: dict[str, QAction] = {}
        for key, label in THEMES:
            a = QAction(label, self, checkable=True)
            a.triggered.connect(lambda _=False, k=key: self.set_theme(k))
            tg.addAction(a)
            t.addAction(a)
            self.theme_actions[key] = a

        h = mb.addMenu("&Help")
        a = h.addAction("&User guide", self.show_help)
        a.setShortcut(QKeySequence.StandardKey.HelpContents)
        h.addSeparator()
        h.addAction("Check for &updates…", self.updates.check_now)
        h.addAction(f"&About {APP_NAME}", self.about)

    def _display_menu(self, parent: QMenu) -> QMenu | None:
        """Radio-specific: what the radio's second display (K3: VFO B) shows."""
        modes = self.rig.display_modes() if self.rig.is_connected else ()
        if not modes:
            return None
        sub = QMenu("VFO B &display", parent)
        for n, label in modes:
            sub.addAction(label, lambda n=n: self.rig.set_display_mode(n))
        return sub

    def _context_menu(self, pos) -> None:
        menu = QMenu(self)
        quick = False
        if self._layout != "minimal":
            menu.addAction("Enter frequency…", self.enter_frequency)
            quick = True
        if sub := self._display_menu(menu):
            menu.addMenu(sub)
            quick = True
        if quick:
            menu.addSeparator()
        for key, *_ in LAYOUTS:
            menu.addAction(self.layout_actions[key])
        menu.addSeparator()
        menu.addAction(self.act_top)
        menu.addAction("Setup…", self.open_setup)
        menu.exec(self.centralWidget().mapToGlobal(pos))

    def _apply_settings(self) -> None:
        self.act_top.setChecked(self.settings.always_on_top)
        self.set_theme(self.settings.theme)
        self.set_layout(self.settings.layout)

    # ---- layouts -------------------------------------------------------------
    @property
    def compact(self) -> bool:
        return self._layout == "compact"

    def set_layout(self, key: str) -> None:
        """Full: everything. Compact: VFO buttons, the frequency panel (with an
        RX/TX corner) and small mode / band buttons; no S-meter, read-outs,
        sliders or function buttons.
        Minimal: the frequency panel alone, read-only, with an RX/TX corner."""
        if key not in dict((k, 1) for k, *_ in LAYOUTS):
            key = "full"
        if self._layout is not None and self._layout != key:
            self._remember_size(self._layout)
        self._layout = self.settings.layout = key
        compact, minimal, full = key == "compact", key == "minimal", key == "full"
        for w in (self.radio_box, self.txrx_box, self.smeter, self.levels_panel, self.func_panel,
                  self.slider_panel):
            w.setVisible(full)
        for w in (self.top_row, self.mode_panel, self.band_panel):
            w.setVisible(not minimal)
        self.statusBar().setVisible(not minimal)
        self.freq.set_read_only(minimal)
        self.freq.set_show_txrx(not full)      # RX / TX / OFFLINE in the panel's corner
        for lab in self.row_labels:
            lab.setVisible(not compact)
        for b in self.mode_buttons.values():
            b.set_compact(compact)
        for name, b in self.band_buttons.items():
            b.setText(self._band_text(name, compact))
            b.set_compact(compact)
        self.outer.setSpacing(10 if full else 6)
        self.rows.setSpacing(10 if full else 6)
        m = 8 if full else 6
        self.outer.setContentsMargins(m, m, m, m)
        self.layout_actions[key].setChecked(True)
        # let the layouts settle before sizing the window to them
        QTimer.singleShot(0, lambda: self._size_for_layout(key))

    def _size_for_layout(self, key: str) -> None:
        """Full is freely resizable; Compact is only as tall as its contents, and
        Minimal is exactly the size of the frequency panel's contents.
        Only the size changes: the window stays where it is."""
        if key != self._layout:
            return
        if self.isMaximized():
            self.showNormal()
        self.centralWidget().layout().activate()
        hint = self.minimumSizeHint()
        if key == "minimal":
            self.setFixedSize(hint)
            return
        if key != "full":
            self.setMinimumWidth(hint.width())
            self.setMaximumWidth(16777215)
            self.setFixedHeight(hint.height())
        else:
            self.setMinimumSize(0, 0)
            self.setMaximumSize(16777215, 16777215)
        default = DEFAULT_SIZES[key]
        size = Settings.qsettings().value(f"size/{key}", default)
        if not isinstance(size, QSize):
            size = default
        self.resize(max(size.width(), hint.width()),
                    hint.height() if key != "full" else max(size.height(), hint.height()))

    def _refit(self) -> None:
        """The frequency panel's content changed width (e.g. split turned on)."""
        if self._layout == "minimal":
            QTimer.singleShot(0, lambda: self._size_for_layout("minimal"))

    def _remember_size(self, key: str) -> None:
        if key == "minimal":
            return            # always sized to fit
        q = Settings.qsettings()
        q.setValue(f"size/{key}", self.normalGeometry().size() if self.isMaximized() else self.size())

    def restore_session(self) -> None:
        if self.settings.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(self.settings.window_geometry.encode("ascii")))

    # ---- connection -----------------------------------------------------------
    def start(self) -> None:
        self._show_offline()
        self.conn_label.setText(f"  Connecting to {self.settings.describe()} …")
        self.conn_label.setStyleSheet("")
        self.rig.start(self.settings.host, self.settings.port, self.settings.poll_ms)

    def _on_connected_changed(self, ok: bool) -> None:
        if ok:
            self.conn_label.setText(f"  ● Connected: {self.settings.describe()}")
            self.conn_label.setStyleSheet(f"color: {OK_COLOR};")
            if self._msg_error:
                self.message("")
        else:
            self.conn_label.setText("  ○ Not connected")
            self.conn_label.setStyleSheet(f"color: {ERR_COLOR};")
            self._show_offline()

    def message(self, text: str, error: bool = False, timeout: float = 0) -> None:
        self.st_msg.setText(text)
        self._msg_error = error
        if timeout:
            QTimer.singleShot(int(timeout * 1000),
                              lambda: self.st_msg.text() == text and self.message(""))

    def _show_offline(self) -> None:
        self.freq.set_state(None, "VFO", "", "", "", False, True)
        self.freq.set_aux_text("")
        self.smeter.set_rx(None)
        self.radio_box.set("—")
        self.txrx_box.set("—")
        for box in self.level_boxes.values():
            box.set("—")
        for slider in self.sliders.values():
            slider.set(None)
        self.offset_box.set("—")
        self.swr_box.set("—")
        for buttons in (self.mode_buttons, self.band_buttons, self.func_buttons):
            for b in buttons.values():
                b.setChecked(False)
                b.setEnabled(False)
        for b in (self.b_vfo_a, self.b_vfo_b, self.b_copy, self.b_swap, self.b_split, self.b_atu,
                  self.b_ant, self.b_rx_ant):
            b.setChecked(False)
            b.setEnabled(False)
        self.b_ant.setText("ANT")
        self.setWindowTitle(with_profile(APP_NAME))

    # ---- capabilities -----------------------------------------------------------
    def _on_caps(self, caps: RigCaps) -> None:
        """Show only the controls this rig's backend can do."""
        self.caps = caps
        self.radio_box.sample = caps.name or "Unknown"
        self.radio_box.updateGeometry()
        self.radio_box.set(caps.name or "Unknown")
        self.setWindowTitle(with_profile(f"{APP_NAME} — {caps.name}" if caps.name else APP_NAME))

        # modes, in a sensible order
        lay = self.mode_row.layout()
        for b in self.mode_buttons.values():
            lay.removeWidget(b)
            b.deleteLater()
        self.mode_buttons.clear()
        modes = [m for m in MODE_ORDER if m in caps.modes] + [m for m in caps.modes if m not in MODE_ORDER]
        for mode in modes:
            b = PillButton(MODE_LABELS.get(mode, mode), f"Hamlib mode {mode}", checkable=True)
            b.set_compact(self.compact)
            b.clicked.connect(lambda _=False, m=mode: self.rig.set_mode(m))
            self.mode_buttons[mode] = b
            lay.insertWidget(lay.count() - 1, b)

        for name, lo, _hi, _spot in BANDS:
            self.band_buttons[name].setVisible(caps.can_receive(lo))

        has_vfo_b = "VFOB" in caps.vfos
        self.b_vfo_a.setVisible(has_vfo_b)
        self.b_vfo_b.setVisible(has_vfo_b)
        self.b_copy.setVisible("CPY" in caps.vfo_ops)
        self.b_swap.setVisible("XCHG" in caps.vfo_ops)
        self.b_split.setVisible(has_vfo_b)
        self.b_atu.setVisible(self.rig.can_atu_tune())
        self.b_ant.setVisible(self._can_switch_antenna())
        self.b_rx_ant.setVisible("rx_ant" in caps.ext_levels)

        for name, b in self.func_buttons.items():
            if name == "PRE":
                ok = "PREAMP" in caps.set_levels
            elif name == "ATT":
                ok = "ATT" in caps.set_levels
            else:
                ok = name in caps.set_funcs or name in caps.get_funcs
            b.setVisible(ok)

        for name, box in self.level_boxes.items():
            box.setVisible(name in caps.get_levels)
            box.set_adjustable(name in caps.set_levels and name != "AGC")
            if box.adjustable:
                box.setToolTip("Mouse wheel to adjust")
        for name, slider in self.sliders.items():
            slider.setVisible(name in caps.get_levels and name in caps.set_levels)
        self.offset_box.setVisible("RIT" in caps.get_funcs or "XIT" in caps.get_funcs)
        if self._layout != "full":
            # rows just filled in or emptied: refit the height
            QTimer.singleShot(0, lambda k=self._layout: self._size_for_layout(k))

    # ---- state ----------------------------------------------------------------------
    def _on_state(self, s: RigState) -> None:
        connected = self.rig.is_connected
        caps = self.caps

        # frequency panel
        vfo = {"VFOA": "VFO A", "VFOB": "VFO B", "Main": "Main", "Sub": "Sub"}.get(s.vfo, s.vfo or "VFO")
        label = vfo + (f" · {s.info}" if s.info else "")
        width = f"{s.passband / 1000:g} kHz" if s.passband else ""
        right, right_color = "", REFLECTED_COLOR
        if s.split:
            right = f"TX {format_freq(s.split_freq)}" if s.split_freq else "SPLIT"
            right_color = WARN_COLOR
        elif s.funcs.get("RIT") and s.rit:
            right = f"RIT {fmt_offset(s.rit)}"
        elif s.funcs.get("XIT") and s.xit:
            right = f"XIT {fmt_offset(s.xit)}"
        self.freq.set_state(s.freq, label, MODE_LABELS.get(s.mode, s.mode), width, right, s.ptt,
                            not connected, right_color)
        self.freq.set_aux_text(s.display_text if connected else "")

        # meter
        if s.ptt:
            if s.tx_meter == "alc":
                self.smeter.set_tx_alc(s.alc)
            else:
                self.smeter.set_tx(s.power_w, s.max_power_w)
        else:
            self.smeter.set_rx(s.strength)
        self.txrx_box.set("TX" if s.ptt else "RX", BAD_COLOR if s.ptt else GOOD_COLOR)

        # read-outs
        for name, box in self.level_boxes.items():
            box.setVisible(name in caps.get_levels and f"level:{name}" not in self.rig.dropped)
            v = s.levels.get(name)
            if v is None:
                box.set("—")
            elif name == "RFPOWER" and s.max_power_w:
                box.set(f"{v * s.max_power_w:.0f} W", FORWARD_COLOR)
            elif name in PERCENT_LEVELS:
                box.set(f"{v * 100:.0f} %")
            elif name == "KEYSPD":
                box.set(f"{v:.0f} wpm")
            elif name == "AGC":
                box.set(AGC_NAMES.get(int(v), str(int(v))))
            else:
                box.set(f"{v:g}")
        for name, slider in self.sliders.items():
            slider.setVisible(name in caps.get_levels and name in caps.set_levels
                              and f"level:{name}" not in self.rig.dropped)
            slider.set(s.levels.get(name) if connected else None)
        offsets = []
        if "RIT" in caps.get_funcs:
            offsets.append(fmt_offset(s.rit) if s.funcs.get("RIT") else "off")
        if "XIT" in caps.get_funcs and s.funcs.get("XIT"):
            offsets.append("X " + fmt_offset(s.xit))
        self.offset_box.set(" / ".join(offsets) if offsets else "—")
        self._show_swr(s)

        # buttons
        for b in (self.b_vfo_a, self.b_vfo_b, self.b_copy, self.b_swap, self.b_split, self.b_atu):
            b.setEnabled(connected)
        self.b_ant.setText(f"ANT {s.ant}" if s.ant else "ANT")
        self.b_ant.setEnabled(connected and not s.ptt)
        self.b_rx_ant.setVisible("rx_ant" in caps.ext_levels
                                 and "level:rx_ant" not in self.rig.dropped)
        self.b_rx_ant.setEnabled(connected)
        self.b_rx_ant.setChecked(bool(s.levels.get("rx_ant")))
        self.b_vfo_a.setChecked(s.vfo == "VFOA")
        self.b_vfo_b.setChecked(s.vfo == "VFOB")
        self.b_split.setChecked(s.split)
        for mode, b in self.mode_buttons.items():
            b.setEnabled(connected)
            b.setChecked(mode == s.mode)
        band = band_of(s.freq)
        for name, b in self.band_buttons.items():
            b.setEnabled(connected)
            b.setChecked(name == band)
        if band and s.freq and s.mode:
            self.settings.remember_band(band, s.freq, s.mode)
        for name, b in self.func_buttons.items():
            if name == "PRE":
                on = bool(s.levels.get("PREAMP"))
            elif name == "ATT":
                on = bool(s.levels.get("ATT"))
            else:
                on = bool(s.funcs.get(name))
            b.setChecked(on)
            b.setEnabled(connected and (name in ("PRE", "ATT") or name in caps.set_funcs))

    def _show_swr(self, s: RigState) -> None:
        show = self.rig.can_read_swr()
        if show:
            # next to RIT/XIT, in AGC's place when the radio can't read AGC
            row = len(LEVELS) // 2 + (0 if self.level_boxes["AGC"].isHidden() else 1)
            at = self.levels_grid.indexOf(self.swr_box)
            if at < 0 or self.levels_grid.getItemPosition(at)[0] != row:
                self.levels_grid.addWidget(self.swr_box, row, 0)
        self.swr_box.setVisible(show)
        if s.swr is None or not s.ptt:
            self.swr_box.set("—")
        else:
            self.swr_box.set(f"{s.swr:.1f}", BAD_COLOR if s.swr > 2.5 else
                             WARN_COLOR if s.swr > 2 else TEXT_COLOR)

    def _on_refused(self, model: int, kinds: set) -> None:
        self.settings.set_refused(model, kinds)
        self.settings.save()

    # ---- actions -----------------------------------------------------------------
    def _set_vfo(self, vfo: str) -> None:
        self.rig.set_vfo(vfo)

    def atu_tune(self) -> None:
        if self.rig.is_connected and self.rig.can_atu_tune():
            self.rig.atu_tune()
            self.message("ATU tune started", timeout=4)

    def _can_switch_antenna(self) -> bool:
        return self.caps.can_set_ant and len(self.caps.antennas) > 1

    def next_antenna(self) -> None:
        """ANT 1 -> ANT 2 -> ... -> ANT 1. Never while transmitting."""
        s = self.rig.state
        if not (self.rig.is_connected and self._can_switch_antenna()) or s.ptt:
            return
        ants = self.caps.antennas
        n = ants[(ants.index(s.ant) + 1) % len(ants)] if s.ant in ants else ants[0]
        self.rig.set_ant(n)
        self.message(f"Antenna {n}", timeout=3)

    def _toggle_func(self, name: str, on: bool) -> None:
        if name == "PRE":
            self.rig.set_level("PREAMP", (self.caps.preamp or [1])[0] if on else 0)
        elif name == "ATT":
            self.rig.set_level("ATT", (self.caps.attenuator or [1])[0] if on else 0)
        else:
            self.rig.set_func(name, on)

    def _nudge_level(self, name: str, steps: int) -> None:
        self.rig.nudge_level(name, steps)

    def _tune_by(self, hz: int) -> None:
        f = self.rig.state.freq
        if f is not None and self.rig.is_connected and self._layout != "minimal":
            self.rig.set_freq(f + hz)

    # ---- K-Pod --------------------------------------------------------------------
    def start_kpod(self) -> None:
        """Start or stop using the K-Pod, as Setup says."""
        self.kpod_label.setVisible(self.settings.kpod)
        if self.settings.kpod:
            self.kpod.start()
        else:
            self._rocker_timer.stop()
            self.kpod.stop()

    def _kpod_status(self, connected: bool, text: str) -> None:
        self.kpod_label.setText("  ● K-Pod" if connected else "  ○ K-Pod")
        self.kpod_label.setStyleSheet(f"color: {OK_COLOR if connected else ERR_COLOR};")
        self.kpod_label.setToolTip(text)

    def _kpod_turned(self, ticks: int) -> None:
        """The knob tunes in every layout, Minimal too: unlike the mouse, it isn't turned
        by accident on the way to something else."""
        if not self.rig.is_connected:
            return
        if self._rocker_timer.isActive():
            self._apply_rocker()             # already tuning, so the rocker is where it's meant to be
        if self.kpod.rocker == ROCKER_RIGHT:
            self._kpod_offset(ticks)
        elif self.rig.freq_known:
            self.rig.set_freq(self.rig.state.freq + ticks * self.settings.kpod_step)

    def _kpod_offset(self, ticks: int) -> None:
        """RIT, or XIT if only that is on. If both are off, turn RIT on."""
        s, can = self.rig.state, self.caps.set_funcs
        xit = bool(s.funcs.get("XIT")) and not s.funcs.get("RIT")
        if not xit and "RIT" not in can:
            self.message("This radio's RIT can't be set through Hamlib", timeout=4)
            return
        self._rit_ticks += ticks
        steps = int(self._rit_ticks / RIT_TICKS)          # towards zero, both ways
        if not steps:
            return
        self._rit_ticks -= steps * RIT_TICKS
        if not xit and not s.funcs.get("RIT"):
            self.rig.set_func("RIT", True)
        hz = (s.xit if xit else s.rit) + steps * RIT_STEP
        (self.rig.set_xit if xit else self.rig.set_rit)(max(-RIT_MAX, min(RIT_MAX, hz)))

    def _kpod_rocker(self, _position: int) -> None:
        self._rit_ticks = 0
        self._rocker_timer.start()

    def _apply_rocker(self) -> None:
        self._rocker_timer.stop()
        b = {ROCKER_LEFT: self.b_vfo_a, ROCKER_CENTER: self.b_vfo_b}.get(self.kpod.rocker)
        if b is not None and not b.isChecked():
            self._press(b)

    def _kpod_pressed(self, button: int, hold: bool) -> None:
        action = self.settings.kpod_buttons()["hold" if hold else "tap"][button - 1]
        kind, _, name = action.partition(":")
        if kind == "step":
            self.next_kpod_step()
            return
        b = {"band": self.band_buttons, "mode": self.mode_buttons,
             "func": self.func_buttons}.get(kind, {}).get(name) or {
            "split": self.b_split, "copy": self.b_copy, "swap": self.b_swap, "ant": self.b_ant,
            "rx_ant": self.b_rx_ant, "atu": self.b_atu}.get(kind)
        if action and not (b is not None and self._press(b)):
            label = dict(kpod_actions()).get(action, action)
            self.message(f"K-Pod button {button}: {label} isn't available now", timeout=4)

    @staticmethod
    def _press(b: PillButton) -> bool:
        """Click an on-screen button, if this radio has it and it's enabled. isHidden() is
        about the button itself: one in a row the layout leaves out still counts."""
        if b.isHidden() or not b.isEnabled():
            return False
        b.click()
        return True

    def next_kpod_step(self) -> None:
        step = next((s for s in KPOD_STEPS if s > self.settings.kpod_step), KPOD_STEPS[0])
        self.settings.kpod_step = step
        self.settings.save()
        self.message(f"K-Pod tuning step {step} Hz", timeout=3)

    def go_band(self, band: str) -> None:
        spot = self.settings.band_spot(band)
        if spot is None:
            spot = next(s for n, *_r, s in BANDS if n == band)
        hz, mode = spot
        cur = band_of(self.rig.state.freq)
        if cur and self.rig.state.freq and self.rig.state.mode:
            self.settings.remember_band(cur, self.rig.state.freq, self.rig.state.mode)
        self.rig.set_freq(hz)
        if mode in self.caps.modes and mode != self.rig.state.mode:
            self.rig.set_mode(mode)

    def enter_frequency(self) -> None:
        if not self.rig.is_connected or self._layout == "minimal":
            return
        cur = self.rig.state.freq
        text, ok = QInputDialog.getText(self, "Frequency", "Frequency (MHz, kHz or Hz):",
                                        text=f"{cur / 1e6:.6f}".rstrip("0").rstrip(".") if cur else "")
        if not ok:
            return
        hz = parse_freq(text)
        if hz is None:
            self.message(f"'{text}' isn't a frequency", error=True, timeout=5)
        elif not self.caps.can_receive(hz):
            self.message(f"{format_freq(hz)} MHz is outside this radio's range", error=True, timeout=5)
        else:
            self.rig.set_freq(hz)

    def open_setup(self) -> None:
        dlg = SetupDialog(self.settings, self, kpod_actions())
        if dlg.exec():
            new = dlg.result_settings()
            reconnect = (new.host, new.port, new.poll_ms) != (self.settings.host, self.settings.port,
                                                               self.settings.poll_ms)
            self.settings = new
            self.set_theme(new.theme)
            self.settings.save()
            self.start_kpod()
            if reconnect:
                self.start()

    def set_on_top(self, on: bool) -> None:
        self.settings.always_on_top = on
        geo = self.saveGeometry()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        self.restoreGeometry(geo)
        self.show()

    def set_theme(self, key: str) -> None:
        """Light, dark or follow the desktop, for the menus, dialogs and title bar."""
        if key not in self.theme_actions:
            key = "system"
        self.settings.theme = key
        self.theme_actions[key].setChecked(True)
        if self.theme is not None and self.theme.mode != key:
            self.theme.set_mode(key)

    def show_help(self) -> None:
        show_user_guide(self, ROOT / "docs" / "USER_GUIDE.md", f"{APP_NAME} — User Guide")

    def about(self) -> None:
        # No Hamlib version line: rigctld doesn't report one, and it may be on another machine.
        show_about(self, APP_NAME, __version__, "Shows and controls a radio through Hamlib's rigctld.",
                   __author__, __url__)

    def closeEvent(self, e) -> None:
        self._rocker_timer.stop()
        self.kpod.stop()
        self.rig.stop()
        self._remember_size(self._layout)
        if self.conn_override and (self.settings.host, self.settings.port) == self.conn_override[1]:
            # --host / --port were for this run only
            self.settings.host, self.settings.port = self.conn_override[0]
        self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
        self.settings.save()
        super().closeEvent(e)


def set_identity(app: QApplication) -> None:
    """Names for QSettings, the desktop file and the window icon. No display name: Qt
    adds it to the end of every window title that doesn't already end with it, which
    doubled "{APP_NAME} — <context>" (see MP-STYLE, Naming)."""
    app.setOrganizationName("mp-rig-display")
    app.setApplicationName("mp-rig-display")
    app.setDesktopFileName("mp-rig-display")


def main(host: str | None = None, port: int | None = None) -> int:
    """host / port (from --host / --port) override the saved connection for this run only."""
    app = QApplication(sys.argv)
    set_identity(app)
    icon = QIcon.fromTheme("mp-rig-display")
    if icon.isNull():                    # running from the source tree, not installed
        icon = QIcon(str(ROOT / "data" / "mp-rig-display.svg"))
    app.setWindowIcon(icon)
    settings = Settings.load()
    saved = (settings.host, settings.port)
    if host:
        settings.host = host
    if port:
        settings.port = port
    theme = ThemeManager(app)
    theme.set_mode(settings.theme)
    w = MainWindow(settings, theme)
    if (settings.host, settings.port) != saved:
        w.conn_override = (saved, (settings.host, settings.port))
    w.restore_session()
    if settings.always_on_top:
        w.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    w.show()
    w.start()
    w.start_kpod()
    w.updates.start()
    return app.exec()
