"""One QApplication for every test module (window tests need a full one)."""

import os
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# keep tests away from the real ~/.config/mp-rig-display
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="mp-rig-display-test-")

from PyQt6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
