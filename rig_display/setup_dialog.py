"""Setup dialog: where rigctld is, how often to poll it, the theme, update checks and the K-Pod."""

from __future__ import annotations

from dataclasses import replace

from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout,
                             QGroupBox, QLabel, QLineEdit, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from . import kpod
from .settings import KPOD_STEPS, POLL_RATES, Settings
from .theme import THEMES


class SetupDialog(QDialog):
    def __init__(self, settings: Settings, parent=None, kpod_actions=()):
        super().__init__(parent)
        self.setWindowTitle("Setup")
        self._s = replace(settings)

        conn = QGroupBox("Connect to rigctld")
        self.host = QLineEdit(self._s.host)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(self._s.port)
        self.poll = QComboBox()
        for ms, text in POLL_RATES:
            self.poll.addItem(text, ms)
        self.poll.setCurrentIndex(max(self.poll.findData(self._s.poll_ms), 0))
        form = QFormLayout(conn)
        form.addRow("Host:", self.host)
        form.addRow("Port:", self.port)
        form.addRow("Poll the radio:", self.poll)
        note = QLabel("rigctld is shared with your other programs (WSJT-X, loggers …). "
                      "A gentler poll leaves more of the radio's serial link for them.")
        note.setWordWrap(True)
        form.addRow(note)

        look = QGroupBox("Appearance")
        self.theme = QComboBox()
        for key, label in THEMES:
            self.theme.addItem(label.replace("&", ""), key)
        self.theme.setCurrentIndex(max(self.theme.findData(self._s.theme), 0))
        self.theme.setToolTip("Menus, dialogs and title bar. System follows the desktop's setting.")
        self.check_updates = QCheckBox("Check GitHub for a newer version once a day")
        self.check_updates.setChecked(self._s.check_updates)
        look_form = QFormLayout(look)
        look_form.addRow("Theme:", self.theme)
        look_form.addRow(self.check_updates)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        general = QWidget()
        lay = QVBoxLayout(general)
        lay.addWidget(conn)
        lay.addWidget(look)
        lay.addStretch(1)
        tabs = QTabWidget()
        tabs.addTab(general, "General")
        kpod_tab = self._kpod_tab(kpod_actions)
        if kpod.supported():
            tabs.addTab(kpod_tab, "K-Pod")
        else:
            kpod_tab.setParent(self)
            kpod_tab.hide()
        self.tabs = tabs
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)
        lay.addWidget(buttons)

    def _kpod_tab(self, actions) -> QWidget:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        self.kpod = QCheckBox("Use an Elecraft K-Pod plugged into this computer")
        self.kpod.setChecked(self._s.kpod)
        lay.addWidget(self.kpod)
        body = QWidget()
        body.setEnabled(self._s.kpod)
        self.kpod.toggled.connect(body.setEnabled)
        lay.addWidget(body)
        lay.addStretch(1)
        self.kpod_step = QComboBox()
        for hz in KPOD_STEPS:
            self.kpod_step.addItem(f"{hz} Hz ({hz * kpod.TICKS_PER_TURN / 1000:g} kHz a turn)", hz)
        self.kpod_step.setCurrentIndex(max(self.kpod_step.findData(self._s.kpod_step), 0))
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.addWidget(QLabel("Tuning step:"), 0, 0)
        grid.addWidget(self.kpod_step, 0, 1, 1, 2)
        grid.addWidget(QLabel("Tap"), 1, 1)
        grid.addWidget(QLabel("Hold"), 1, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        self.kpod_buttons: dict[str, list[QComboBox]] = {"tap": [], "hold": []}
        saved = self._s.kpod_buttons()
        for n in kpod.BUTTONS:
            grid.addWidget(QLabel(f"Button {n}:"), n + 1, 0)
            for col, press in enumerate(("tap", "hold"), 1):
                box = QComboBox()
                for action, label in actions:
                    box.addItem(label, action)
                action = saved[press][n - 1]
                if box.findData(action) < 0:
                    box.addItem(action, action)       # from another version: keep it
                box.setCurrentIndex(box.findData(action))
                self.kpod_buttons[press].append(box)
                grid.addWidget(box, n + 1, col)
        return tab

    def result_settings(self) -> Settings:
        s = self._s
        s.host = self.host.text().strip() or "localhost"
        s.port = self.port.value()
        s.poll_ms = int(self.poll.currentData())
        s.theme = self.theme.currentData()
        s.kpod = self.kpod.isChecked()
        s.kpod_step = self.kpod_step.currentData()
        s.set_kpod_buttons(*([b.currentData() for b in self.kpod_buttons[p]] for p in ("tap", "hold")))
        s.check_updates = self.check_updates.isChecked()
        return s
