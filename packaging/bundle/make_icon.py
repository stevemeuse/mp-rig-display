"""Render the app's SVG icon (data/<name>.svg) for a bundle: make_icon.py OUT.ico (the
Windows .exe) or make_icon.py OUT.png (macOS: PyInstaller turns it into the .app's .icns,
with Pillow)."""

import sys
from pathlib import Path

from PyQt6.QtGui import QGuiApplication, QIcon

root = Path(__file__).resolve().parents[2]
svgs = sorted((root / "data").glob("*.svg"))
if len(svgs) != 1:
    sys.exit(f"expected one SVG icon in {root / 'data'}, found {len(svgs)}")
out = Path(sys.argv[1])
app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
size = 1024 if out.suffix.lower() == ".png" else 256
img = QIcon(str(svgs[0])).pixmap(size, size).toImage()
if img.isNull() or not img.save(str(out), out.suffix.lstrip(".").upper()):
    sys.exit(f"could not write {out}")
