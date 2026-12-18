# Vendored from mp-common 0.3.4 (sha256 eba616b12ed6b522): edit it there, then run `make sync-common`.
"""The MP Rotor Control look: a dark canvas with translucent rounded panels,
small grey upper-case labels and big bold values (orange for the main
reading, cyan for the second), pill buttons with a cyan border when active."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QAbstractButton, QWidget

# Same values as rotor_control/basemap.py and controlpanel.py
BG_COLOR = QColor("#10161c")
SPACE_COLOR = QColor("#1a232c")
TEXT_COLOR = QColor("#e8eef2")
DIM_TEXT = QColor(200, 210, 220)
OFFLINE = QColor(150, 150, 150)
FORWARD_COLOR = QColor("#ff9f1c")       # rotor's ROTOR_COLOR
REFLECTED_COLOR = QColor("#3ad6ff")     # rotor's TARGET_COLOR
GOOD_COLOR = QColor("#3ddc84")          # rotor's AUTO_COLOR
WARN_COLOR = QColor("#ffd60a")          # rotor's LONG_PATH_COLOR
BAD_COLOR = QColor("#ff5d5d")           # rotor's ERROR_COLOR
REC_COLOR = QColor("#e63946")           # rotor's STATION_COLOR
RING_COLOR = QColor(255, 255, 255, 70)
TICK_TEXT = QColor(255, 255, 255, 150)
PANEL_BG = QColor(16, 22, 28, 200)
PANEL_HOVER = QColor(48, 62, 76, 230)
PANEL_DOWN = QColor(255, 159, 28, 150)
PANEL_BORDER = QColor(255, 255, 255, 60)
TRACK_COLOR = QColor(255, 255, 255, 22)

CANVAS_STYLE = f"background: {BG_COLOR.name()};"


def swr_color(swr: float) -> QColor:
    if swr < 1.5:
        return GOOD_COLOR
    if swr < 2.0:
        return WARN_COLOR
    return BAD_COLOR


def big_font(base: QFont, scale: float = 1.45) -> QFont:
    f = QFont(base)
    f.setPointSizeF(f.pointSizeF() * scale)
    f.setBold(True)
    return f


def paint_panel(p: QPainter, r: QRectF, bg: QColor = PANEL_BG, border: QPen | None = None) -> None:
    p.setPen(border if border is not None else QPen(PANEL_BORDER, 1))
    p.setBrush(bg)
    p.drawRoundedRect(r, 6, 6)


class ReadoutBox(QWidget):
    """A preset-style box: small grey label on the left, big bold value on the right."""

    def __init__(self, label: str, sample: str = "8888.8 W", parent=None):
        super().__init__(parent)
        self.label = label.upper()
        self.value = "—"
        self.color = TEXT_COLOR
        self.sample = sample

    def _fonts(self):
        return QFont(self.font()), big_font(self.font())

    def sizeHint(self) -> QSize:
        small, big = self._fonts()
        w = QFontMetrics(small).horizontalAdvance(self.label) + 14 + \
            QFontMetrics(big).horizontalAdvance(self.sample) + 24
        return QSize(w, QFontMetrics(big).height() + 10)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def set(self, value: str, color: QColor | None = None) -> None:
        color = color or TEXT_COLOR
        if value != self.value or color != self.color:
            self.value, self.color = value, color
            self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        paint_panel(p, r)
        small, big = self._fonts()
        p.setFont(small)
        p.setPen(DIM_TEXT)
        p.drawText(r.adjusted(10, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   self.label)
        p.setFont(big)
        p.setPen(self.color)
        p.drawText(r.adjusted(0, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   self.value)
        p.end()


class PillButton(QAbstractButton):
    """Rotor's PanelButton: one centred bold label. Checkable ones get a cyan
    border while checked; ``fill`` makes the checked state a solid colour
    instead (like rotor's green A button). ``set_highlight`` tints the whole
    button in a colour to show a state, whether or not it's enabled.
    ``set_compact`` makes a smaller pill for tight layouts."""

    def __init__(self, label: str, tooltip: str = "", checkable: bool = False,
                 fill: QColor | None = None, parent=None):
        super().__init__(parent)
        self.setText(label)
        self.setToolTip(tooltip)
        self.setCheckable(checkable)
        self.fill = fill
        self.highlight: QColor | None = None
        self.compact = False
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)

    def _font(self) -> QFont:
        f = QFont(self.font())
        f.setBold(True)
        return f

    def set_compact(self, on: bool) -> None:
        """Smaller pill: normal-height text box and tight padding."""
        if on != self.compact:
            self.compact = on
            self.updateGeometry()
            self.update()

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._font())
        if self.compact:
            return QSize(max(fm.horizontalAdvance(self.text()) + 16, 38), fm.height() + 10)
        h = QFontMetrics(big_font(self.font())).height() + 10
        return QSize(max(fm.horizontalAdvance(self.text()) + 28, 64), h)

    def set_highlight(self, color: QColor | None) -> None:
        if color != self.highlight:
            self.highlight = color
            self.update()

    def changeEvent(self, e):
        if e.type() == QEvent.Type.EnabledChange:
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.isEnabled()
                           else Qt.CursorShape.ArrowCursor)
        super().changeEvent(e)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.highlight is not None:
            c = self.highlight
            bg = QColor(c.red(), c.green(), c.blue(), 60)
            border = QPen(QColor(c.red(), c.green(), c.blue(), 170), 1.5)
            paint_panel(p, r, bg, border)
            p.setFont(self._font())
            p.setPen(c.lighter(120))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text())
            p.end()
            return
        text = TEXT_COLOR
        if self.isChecked() and self.fill is not None:
            bg = self.fill.lighter(115) if self.underMouse() and not self.isDown() else self.fill
            border = QPen(self.fill.darker(140), 2)
            text = QColor("white")
        else:
            if self.isDown():
                bg = PANEL_DOWN
            elif self.underMouse():
                bg = PANEL_HOVER
            else:
                bg = PANEL_BG
            active = self.isChecked()
            border = QPen(REFLECTED_COLOR, 2) if active else QPen(PANEL_BORDER, 1)
            if active:
                text = REFLECTED_COLOR
        if not self.isEnabled():
            text = OFFLINE
        paint_panel(p, r, bg, border)
        p.setFont(self._font())
        p.setPen(text)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class Hud(QWidget):
    """The big read-out, like rotor's ROTOR / TARGET corner: rows of a small
    grey label over a big bold coloured value, on a translucent panel."""

    clicked = pyqtSignal()

    def __init__(self, rows: list[tuple[str, str, float]], parent=None):
        """rows: (key, label, font scale)."""
        super().__init__(parent)
        self.rows = [[key, label.upper(), scale, "—", OFFLINE] for key, label, scale in rows]
        self.samples = {}
        self.horizontal = False
        self.scale_override: float | None = None
        self.dim = False                       # grey every value (no live data)
        self.show_dot = False                  # connection dot (Small layout)
        self.dot_color: QColor = OFFLINE
        self.mode_letter = ""                  # a mode letter under the dot (Small layout)
        self.warning = ""                      # red dot beside it, and this added to the tooltip
        self._status_tip = ""

    DOT = 10       # diameter of the connection dot
    DOT_ROOM = 22  # space kept for it on the right
    WARN_ROOM = 16   # and for the warning dot to its left

    def set_dim(self, on: bool) -> None:
        """Grey out the values but keep them: the last reading before the
        connection or the meter went away."""
        if on != self.dim:
            self.dim = on
            self.update()

    def set_status(self, color: QColor, tooltip: str) -> None:
        """Colour of the connection dot, and what hovering the read-out says."""
        self.dot_color = color
        self._status_tip = tooltip
        self._update_tip()
        self.update()

    def set_warning(self, text: str) -> None:
        """Show a red dot beside the connection dot, explained by ``text`` in the
        tooltip ("Red dot: ..."); "" takes it away."""
        if text != self.warning:
            self.warning = text
            self._update_tip()
            self.update()

    def _update_tip(self) -> None:
        tip = self._status_tip
        if self.warning and self.show_dot:
            tip += "\n" + self.warning
        self.setToolTip(tip)

    def set_mode_letter(self, letter: str) -> None:
        """A one-letter mode (the LP-100A's w / W / T, say), under the connection dot."""
        if letter != self.mode_letter:
            self.mode_letter = letter
            self.update()

    def set_show_dot(self, on: bool) -> None:
        if on != self.show_dot:
            self.show_dot = on
            self._update_tip()
            self.updateGeometry()
            self.update()

    def set_horizontal(self, on: bool, scale: float | None = None) -> None:
        """Side by side, every row at ``scale`` (the compact Small layout)."""
        self.horizontal = on
        self.scale_override = scale if on else None
        self.updateGeometry()
        self.update()

    def _scale(self, row_scale: float) -> float:
        return self.scale_override or row_scale

    def _row_width(self, key: str, label: str, scale: float) -> int:
        fm = QFontMetrics(big_font(self.font(), self._scale(scale)))
        return max(fm.horizontalAdvance(self.samples.get(key, "8888.8 W")),
                   QFontMetrics(self.font()).horizontalAdvance(label))

    def set(self, key: str, value: str, color: QColor, label: str | None = None) -> None:
        for row in self.rows:
            if row[0] == key:
                changed = (row[3], row[4]) != (value, color) or (label and label.upper() != row[1])
                row[3], row[4] = value, color
                if label and label.upper() != row[1]:
                    row[1] = label.upper()
                    self.updateGeometry()
                if changed:
                    self.update()

    def sample(self, key: str, text: str) -> None:
        """Size the row for this widest value."""
        self.samples[key] = text
        self.updateGeometry()

    GAP = 24       # between columns when horizontal

    def sizeHint(self) -> QSize:
        small = QFontMetrics(self.font())
        if self.horizontal:
            w = sum(self._row_width(k, lab, sc) for k, lab, sc, *_ in self.rows)
            w += self.GAP * (len(self.rows) - 1)
            tallest = max(QFontMetrics(big_font(self.font(), self._scale(sc))).height()
                          for _k, _l, sc, *_ in self.rows)
            return QSize(w + 24 + (self.DOT_ROOM + self.WARN_ROOM if self.show_dot else 0),
                         small.height() + tallest + 12)
        w, h = 0, 10
        for key, label, scale, *_ in self.rows:
            w = max(w, self._row_width(key, label, scale))
            h += small.height() + QFontMetrics(big_font(self.font(), scale)).height() + 2
        return QSize(w + 24 + (self.DOT_ROOM + self.WARN_ROOM if self.show_dot else 0), h)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_panel(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), QColor(16, 22, 28, 170),
                    QPen(Qt.PenStyle.NoPen))
        small = QFont(self.font())
        fm_s = QFontMetrics(small)
        x, y = 12, 6
        for key, label, scale, value, color in self.rows:
            big = big_font(self.font(), self._scale(scale))
            fm_b = QFontMetrics(big)
            p.setFont(small)
            p.setPen(DIM_TEXT)
            p.drawText(x, y + fm_s.ascent(), label)
            p.setFont(big)
            p.setPen(OFFLINE if self.dim else color)
            p.drawText(x, y + fm_s.height() + fm_b.ascent(), value)
            if self.horizontal:
                x += self._row_width(key, label, scale) + self.GAP
            else:
                y += fm_s.height() + fm_b.height() + 2
        if self.show_dot:
            d = self.DOT
            cx, cy = self.width() - 8 - d, 8 + fm_s.ascent() / 2
            glow = QColor(self.dot_color)
            glow.setAlpha(70)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QRectF(cx - 3, cy - d / 2 - 3, d + 6, d + 6))
            p.setBrush(self.dot_color)
            p.drawEllipse(QRectF(cx, cy - d / 2, d, d))
            if self.warning:
                ax = cx - self.WARN_ROOM
                glow = QColor(BAD_COLOR)
                glow.setAlpha(70)
                p.setBrush(glow)
                p.drawEllipse(QRectF(ax - 3, cy - d / 2 - 3, d + 6, d + 6))
                p.setBrush(BAD_COLOR)
                p.drawEllipse(QRectF(ax, cy - d / 2, d, d))
            if self.mode_letter:
                f = QFont(self.font())
                f.setBold(True)
                f.setPointSizeF(f.pointSizeF() * 1.25)
                p.setFont(f)
                p.setPen(OFFLINE if self.dim else TEXT_COLOR)
                top = cy + d / 2 + 4
                p.drawText(QRectF(cx + d / 2 - 15, top, 30, self.height() - top - 4),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                           self.mode_letter)
        p.end()
