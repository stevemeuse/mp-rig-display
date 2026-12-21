"""Setup dialog: where rigctld is, how often to poll it, the theme and update checks."""

from __future__ import annotations

from dataclasses import replace

from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
                             QLabel, QLineEdit, QSpinBox, QVBoxLayout)

from .settings import POLL_RATES, Settings
from .theme import THEMES


class SetupDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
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
        lay = QVBoxLayout(self)
        lay.addWidget(conn)
        lay.addWidget(look)
        lay.addWidget(buttons)

    def result_settings(self) -> Settings:
        s = self._s
        s.host = self.host.text().strip() or "localhost"
        s.port = self.port.value()
        s.poll_ms = int(self.poll.currentData())
        s.theme = self.theme.currentData()
        s.check_updates = self.check_updates.isChecked()
        return s
