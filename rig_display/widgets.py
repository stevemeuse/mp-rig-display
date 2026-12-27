"""Custom painted widgets on the dark canvas: the big frequency display, the
S-meter / power bar and the level boxes."""

from __future__ import annotations

import math
import time

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from .hamlib import format_freq, s_units
from .style import (BAD_COLOR, DIM_TEXT, FORWARD_COLOR, GOOD_COLOR, OFFLINE, REFLECTED_COLOR,
                    RING_COLOR, TEXT_COLOR, TICK_TEXT, TRACK_COLOR, ReadoutBox, big_font,
                    paint_panel)

SLIDER_FILL = REFLECTED_COLOR.darker(250)     # a setting, so quieter than the readings


def _small(base: QFont) -> QFont:
    f = QFont(base)
    f.setPointSizeF(max(base.pointSizeF() * 0.85, 6))
    return f


class FrequencyDisplay(QWidget):
    """The VFO read-out: a small grey label row, the frequency in a very large
    bold face, and a second line with mode, filter width, split and RIT, plus (K3)
    the text of the radio's VFO B display, plain (not bold) at the right.

    Spin the mouse wheel over a digit to tune by that digit's place value;
    the digit under the pointer is underlined. Double-click to type a frequency."""

    tuneRequested = pyqtSignal(int)          # new frequency in Hz
    editRequested = pyqtSignal()
    sizeHintChanged = pyqtSignal()           # the content got wider or narrower

    SCALE = 4.2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.freq: int | None = None
        self.label = "VFO A"
        self.mode = ""
        self.width_text = ""
        self.right_text = ""          # e.g. "TX 14.076.000" when split
        self.right_color = REFLECTED_COLOR
        self.aux_text = ""            # the radio's second display, e.g. "PA 34C" (K3 VFO B)
        self.tx = False
        self.dim = True
        self.read_only = False        # Minimal layout: show only, no tuning
        self.show_txrx = False        # Minimal layout: RX / TX / OFFLINE in the corner
        self._digits: list[tuple[QRectF, int]] = []   # rect, place value in Hz
        self._hover: int | None = None
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(self.TUNE_TIP)

    TUNE_TIP = "Mouse wheel over a digit tunes by that digit · double-click to enter a frequency"

    def set_read_only(self, on: bool) -> None:
        """Informational display: the wheel and double-click do nothing."""
        self.read_only = on
        self._hover = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setToolTip("" if on else self.TUNE_TIP)
        self.update()

    def set_show_txrx(self, on: bool) -> None:
        if on != self.show_txrx:
            self.show_txrx = on
            self.updateGeometry()
            self.update()

    def _big(self) -> QFont:
        return big_font(self.font(), self.SCALE)

    def _sub(self) -> QFont:
        return big_font(self.font(), 1.6)

    def _aux(self) -> QFont:
        """The mode's size, but not bold: it's there to glance at."""
        f = self._sub()
        f.setBold(False)
        return f

    PAD = 14          # left and right inside the panel

    def _freq_sample(self) -> str:
        """The widest frequency to leave room for: two MHz digits (all of HF and
        6 m), or as many as the present frequency has."""
        digits = max(2, len(str(self.freq // 1_000_000))) if self.freq else 2
        return "8" * digits + ".888.888"

    def sizeHint(self) -> QSize:
        fm_b, fm_s, fm_m = QFontMetrics(self._big()), QFontMetrics(self.font()), QFontMetrics(self._sub())
        bold = QFont(self.font())
        bold.setBold(True)
        # row 1: label ... corner; row 2: frequency + MHz; row 3: mode width ... split / RIT
        label_w = fm_s.horizontalAdvance(self.label.upper()) + 24 + \
            QFontMetrics(bold).horizontalAdvance("TRANSMIT" if not self.show_txrx else "OFFLINE")
        freq_w = fm_b.horizontalAdvance(self._freq_sample()) + 8 + fm_s.horizontalAdvance("MHz")
        sub_w = fm_m.horizontalAdvance(self.mode or "—") + 14 + fm_s.horizontalAdvance(self.width_text)
        if self.right_text:
            sub_w += 24 + fm_m.horizontalAdvance(self.right_text)
        if self.aux_text:
            sub_w += 24 + QFontMetrics(self._aux()).horizontalAdvance(self.aux_text)
        w = max(label_w, freq_w, sub_w) + 2 * self.PAD + 2
        return QSize(int(w), fm_s.height() + fm_b.height() + fm_m.height() + 18)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def set_state(self, freq: int | None, label: str, mode: str, width_text: str, right_text: str,
                  tx: bool, dim: bool, right_color: QColor = REFLECTED_COLOR) -> None:
        new = (freq, label, mode, width_text, right_text, tx, dim, right_color)
        old = (self.freq, self.label, self.mode, self.width_text, self.right_text, self.tx, self.dim,
               self.right_color)
        if new != old:
            before = self.sizeHint()
            (self.freq, self.label, self.mode, self.width_text, self.right_text, self.tx, self.dim,
             self.right_color) = new
            if self.sizeHint() != before:
                self.updateGeometry()
                self.sizeHintChanged.emit()
            self.update()

    def set_aux_text(self, text: str) -> None:
        if text != self.aux_text:
            before = self.sizeHint()
            self.aux_text = text
            if self.sizeHint() != before:
                self.updateGeometry()
                self.sizeHintChanged.emit()
            self.update()

    def _place_at(self, pos: QPointF) -> int | None:
        for r, place in self._digits:
            if r.adjusted(-1, 0, 1, 0).contains(pos):
                return place
        return None

    def mouseMoveEvent(self, e) -> None:
        if self.read_only:
            return
        place = self._place_at(e.position())
        if place != self._hover:
            self._hover = place
            self.setCursor(Qt.CursorShape.SizeVerCursor if place else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, e) -> None:
        self._hover = None
        self.update()
        super().leaveEvent(e)

    def wheelEvent(self, e) -> None:
        place = self._place_at(e.position())
        if place is None or self.freq is None or self.dim or self.read_only:
            e.ignore()
            return
        steps = e.angleDelta().y() / 120
        if steps:
            # round to the digit so tuning by 1 kHz lands on whole kHz
            base = (self.freq // place) * place if steps > 0 else -(-self.freq // place) * place
            self.tuneRequested.emit(max(0, int(base + round(steps) * place)))
        e.accept()

    def mouseDoubleClickEvent(self, _e) -> None:
        if not self.read_only:
            self.editRequested.emit()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        border = QPen(BAD_COLOR, 2) if self.tx else None
        paint_panel(p, r, border=border)
        small = QFont(self.font())
        fm_s = QFontMetrics(small)
        big = self._big()
        fm_b = QFontMetrics(big)
        sub = self._sub()
        fm_m = QFontMetrics(sub)
        x, y = r.left() + 14, r.top() + 6

        # label row
        p.setFont(small)
        p.setPen(DIM_TEXT)
        p.drawText(QPointF(x, y + fm_s.ascent()), self.label.upper())
        corner, corner_color = "", DIM_TEXT
        if self.show_txrx:
            bold = QFont(small)
            bold.setBold(True)
            p.setFont(bold)
            if self.dim:
                corner, corner_color = "OFFLINE", OFFLINE
            elif self.tx:
                corner, corner_color = "TX", BAD_COLOR
            else:
                corner, corner_color = "RX", GOOD_COLOR
        elif self.tx:
            corner, corner_color = "TRANSMIT", BAD_COLOR
        if corner:
            p.setPen(corner_color)
            p.drawText(QRectF(r.left(), y, r.width() - 14, fm_s.height()),
                       Qt.AlignmentFlag.AlignRight, corner)
            p.setFont(small)
        y += fm_s.height()

        # frequency, character by character so each digit has a rect to tune
        text = format_freq(self.freq) if self.freq is not None else "—.———.———"
        p.setFont(big)
        color = OFFLINE if self.dim else (BAD_COLOR if self.tx else FORWARD_COLOR)
        self._digits = []
        total = fm_b.horizontalAdvance(text)
        cx = x
        digits_left = sum(ch.isdigit() for ch in text)
        base_y = y + fm_b.ascent()
        for ch in text:
            w = fm_b.horizontalAdvance(ch)
            if ch.isdigit() and self.freq is not None:
                digits_left -= 1
                place = 10 ** digits_left
                rect = QRectF(cx, y + 4, w, fm_b.height() - 8)
                self._digits.append((rect, place))
                if place == self._hover and not self.dim:
                    p.setPen(QPen(REFLECTED_COLOR, 3))
                    p.drawLine(QPointF(cx + 2, base_y + 6), QPointF(cx + w - 2, base_y + 6))
            p.setPen(color)
            p.drawText(QPointF(cx, base_y), ch)
            cx += w
        p.setFont(small)
        p.setPen(DIM_TEXT)
        p.drawText(QPointF(x + total + 8, base_y), "MHz")
        y += fm_b.height()

        # mode, width ... split / RIT
        p.setFont(sub)
        p.setPen(OFFLINE if self.dim else REFLECTED_COLOR)
        p.drawText(QPointF(x, y + fm_m.ascent()), self.mode or "—")
        mx = x + fm_m.horizontalAdvance(self.mode or "—") + 14
        if self.width_text:
            p.setFont(small)
            p.setPen(DIM_TEXT)
            p.drawText(QPointF(mx, y + fm_m.ascent()), self.width_text)
        right_edge = r.width() - 14
        if self.right_text:
            p.setFont(sub)
            p.setPen(OFFLINE if self.dim else self.right_color)
            p.drawText(QRectF(r.left(), y, right_edge, fm_m.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self.right_text)
            right_edge -= fm_m.horizontalAdvance(self.right_text) + 24
        if self.aux_text:
            # on the mode's baseline, left of any split / RIT text
            aux = self._aux()
            p.setFont(aux)
            p.setPen(OFFLINE if self.dim else REFLECTED_COLOR)   # a second reading
            ax = r.left() + right_edge - QFontMetrics(aux).horizontalAdvance(self.aux_text)
            p.drawText(QPointF(ax, y + fm_m.ascent()), self.aux_text)
        p.end()


class SMeter(QWidget):
    """S-meter while receiving (S1…S9 then +dB, with a falling peak marker),
    power in watts, or ALC in bars, while transmitting."""

    ALC_BARS = 7          # the K3's ALC scale
    S9_FRAC = 0.6         # S9 sits at 60 % of the scale; +60 dB at the end

    def __init__(self, parent=None):
        super().__init__(parent)
        self.db: float | None = None
        self.watts: float | None = None
        self.alc: float | None = None     # 0..1
        self.full_w = 100.0
        self.tx = False
        self.tx_alc = False               # transmitting, and the meter shows ALC
        self.peak_db: float | None = None
        self._peak_t = 0.0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(420, fm.height() + QFontMetrics(_small(self.font())).height() + 22)

    def minimumSizeHint(self) -> QSize:
        return QSize(260, self.sizeHint().height())

    def set_rx(self, db: float | None) -> None:
        self.tx, self.db = False, db
        now = time.monotonic()
        if db is not None:
            # hold the peak a second, then let it fall 10 dB/s
            if self.peak_db is None or db >= self.peak_db:
                self.peak_db, self._peak_t = db, now
            elif now - self._peak_t > 1.0:
                self.peak_db = max(db, self.peak_db - 10 * (now - self._peak_t - 1.0))
                self._peak_t = now - 1.0
        else:
            self.peak_db = None
        self.update()

    def set_tx(self, watts: float | None, full_w: float | None) -> None:
        self.tx, self.tx_alc, self.watts = True, False, watts
        if full_w:
            self.full_w = full_w
        self.update()

    def set_tx_alc(self, alc: float | None) -> None:
        self.tx, self.tx_alc, self.alc = True, True, alc
        self.update()

    def _label(self) -> str:
        if self.tx:
            return "ALC" if self.tx_alc else "POWER"
        return "S-METER"

    @classmethod
    def frac_db(cls, db: float) -> float:
        if db <= 0:
            return max(0.0, (db + 54) / 54) * cls.S9_FRAC
        return cls.S9_FRAC + min(db, 60) / 60 * (1 - cls.S9_FRAC)

    def _value_text(self) -> str:
        if self.tx and self.tx_alc:
            return "—" if self.alc is None else f"{self.alc * self.ALC_BARS:.0f}"
        if self.tx:
            return "—" if self.watts is None else f"{self.watts:.0f} W"
        return "—" if self.db is None else s_units(self.db)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        paint_panel(p, outer)
        fm = QFontMetrics(self.font())
        small = _small(self.font())
        sfm = QFontMetrics(small)
        bold = QFont(self.font())
        bold.setBold(True)
        value_w = QFontMetrics(bold).horizontalAdvance("S9+60") + 20
        label_w = fm.horizontalAdvance("S-METER") + 22
        x0, x1 = outer.left() + label_w, outer.right() - value_w
        bar_h = fm.height() - 2
        top = outer.top() + 8

        p.setFont(self.font())
        p.setPen(DIM_TEXT)
        p.drawText(QRectF(outer.left() + 10, top, label_w, bar_h), Qt.AlignmentFlag.AlignVCenter,
                   self._label())
        p.setFont(bold)
        p.setPen(BAD_COLOR if self.tx else TEXT_COLOR)
        p.drawText(QRectF(x1, top, value_w - 10, bar_h),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self._value_text())

        track = QRectF(x0, top, x1 - x0, bar_h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(TRACK_COLOR)
        p.drawRoundedRect(track, 4, 4)

        if self.tx and self.tx_alc:
            frac = max(0.0, min(self.alc or 0.0, 1.0))
            stops = [(0.0, FORWARD_COLOR)]
        elif self.tx:
            frac = 0.0 if self.watts is None else max(0.0, min(self.watts / self.full_w, 1.0))
            stops = [(0.0, FORWARD_COLOR)]
        else:
            frac = 0.0 if self.db is None else self.frac_db(self.db)
            stops = [(0.0, GOOD_COLOR), (self.S9_FRAC, BAD_COLOR)]
        w = track.width() * frac
        if w > 0.5:
            # green to S9, red beyond it; a single colour when transmitting
            for i, (start, color) in enumerate(stops):
                end = stops[i + 1][0] if i + 1 < len(stops) else 1.0
                seg_l = x0 + track.width() * start
                seg_r = min(x0 + w, x0 + track.width() * end)
                if seg_r <= seg_l:
                    continue
                grad = QLinearGradient(track.topLeft(), track.bottomLeft())
                grad.setColorAt(0, color.lighter(120))
                grad.setColorAt(1, color)
                p.setBrush(grad)
                p.drawRoundedRect(QRectF(seg_l, top, max(seg_r - seg_l, 6), bar_h), 4, 4)
        if not self.tx and self.peak_db is not None:
            px = x0 + track.width() * self.frac_db(self.peak_db)
            p.setPen(QPen(TEXT_COLOR, 2))
            p.drawLine(QPointF(px, top - 3), QPointF(px, top + bar_h + 3))

        p.setFont(small)
        if self.tx and self.tx_alc:
            ticks = [(i / self.ALC_BARS, str(i)) for i in range(self.ALC_BARS + 1)]
        elif self.tx:
            step = _nice_step(self.full_w)
            ticks = [(i * step / self.full_w, f"{i * step:g}") for i in range(int(self.full_w / step) + 1)]
            ticks[-1] = (ticks[-1][0], ticks[-1][1] + " W")
        else:
            ticks = [(self.frac_db((s - 9) * 6), str(s)) for s in (1, 3, 5, 7, 9)]
            ticks += [(self.frac_db(d), f"+{d}") for d in (20, 40, 60)]
        ty = top + bar_h + 4
        for frac_t, text in ticks:
            tx = x0 + track.width() * frac_t
            p.setPen(QPen(RING_COLOR, 1))
            p.drawLine(QPointF(tx, ty), QPointF(tx, ty + 3))
            tw = sfm.horizontalAdvance(text)
            p.setPen(TICK_TEXT)
            p.drawText(QPointF(min(max(tx - tw / 2, x0), x1 - tw), ty + 3 + sfm.ascent()), text)
        p.end()


def _nice_step(full: float, n: int = 5) -> float:
    step = full / n
    mag = 10 ** math.floor(math.log10(step))
    for m in (1, 2, 2.5, 5, 10):
        if step <= m * mag:
            return m * mag
    return step


class LevelBox(ReadoutBox):
    """A read-out the mouse wheel adjusts (AF gain, RF power, keyer speed …)."""

    wheeled = pyqtSignal(int)        # +1 / −1 per notch

    def __init__(self, label: str, sample: str = "100 %", adjustable: bool = False, parent=None):
        super().__init__(label, sample, parent)
        self.adjustable = adjustable

    def set_adjustable(self, on: bool) -> None:
        self.adjustable = on
        self.setCursor(Qt.CursorShape.SizeVerCursor if on else Qt.CursorShape.ArrowCursor)

    def wheelEvent(self, e) -> None:
        steps = round(e.angleDelta().y() / 120)
        if self.adjustable and steps:
            self.wheeled.emit(steps)
            e.accept()
        else:
            e.ignore()


class LevelSlider(QWidget):
    """A vertical slider for a 0..1 level (AF gain, RF gain).

    Drag up or down from anywhere on it: the level moves with the pointer from where it
    is, so a stray click can't jump the volume. The mouse wheel works as on a LevelBox."""

    moved = pyqtSignal(float)        # new level, 0..1, in whole per cents
    wheeled = pyqtSignal(int)        # +1 / −1 per notch

    HANDLE_H = 14

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self.label = label.upper()
        self.value: float | None = None
        self._drag: tuple[float, float] | None = None     # pointer y, level when grabbed
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.set(None)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(max(fm.horizontalAdvance(self.label) + 20, 48), fm.height() * 6)

    def minimumSizeHint(self) -> QSize:
        return QSize(self.sizeHint().width(), QFontMetrics(self.font()).height() * 5)

    def set(self, value: float | None) -> None:
        """The radio's level; None when it isn't known (then the slider is off).
        While it's being dragged the pointer wins over the radio's answers."""
        if value is None:
            self._drag = None
        elif self._drag:
            return
        self.setEnabled(value is not None)
        self.setCursor(Qt.CursorShape.ArrowCursor if value is None else Qt.CursorShape.SizeVerCursor)
        if value != self.value:
            self.value = value
            self.update()

    def _track(self) -> QRectF:
        """The handle's centre travels from the bottom of this to the top."""
        top = 6 + QFontMetrics(self.font()).height() + 4 + self.HANDLE_H / 2
        return QRectF(self.width() / 2 - 3, top, 6,
                      max(self.height() - top - 8 - self.HANDLE_H / 2, 1))

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and self.value is not None:
            self._drag = (e.position().y(), self.value)
            self.update()
        else:
            e.ignore()

    def mouseMoveEvent(self, e) -> None:
        if not self._drag:
            e.ignore()
            return
        y, start = self._drag
        value = start + (y - e.position().y()) / self._track().height()
        value = round(max(0.0, min(value, 1.0)), 2)
        if value != round(self.value, 2):
            self.value = value
            self.update()
            self.moved.emit(value)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and self._drag:
            self._drag = None
            self.update()
        else:
            e.ignore()

    def hideEvent(self, e) -> None:
        self._drag = None
        super().hideEvent(e)

    def wheelEvent(self, e) -> None:
        steps = round(e.angleDelta().y() / 120)
        if self.value is not None and steps and not self._drag:
            self.wheeled.emit(steps)
            e.accept()
        else:
            e.ignore()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        paint_panel(p, r)
        p.setPen(DIM_TEXT)
        p.drawText(r.adjusted(0, 5, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                   self.label)
        track = self._track()
        for i in range(5):                # 0, 25, 50, 75, 100 %
            y = track.bottom() - track.height() * i / 4
            p.setPen(QPen(RING_COLOR, 1))
            p.drawLine(QPointF(track.left() - 9, y), QPointF(track.left() - 5, y))
            p.drawLine(QPointF(track.right() + 5, y), QPointF(track.right() + 9, y))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(TRACK_COLOR)
        p.drawRoundedRect(track, 3, 3)
        if self.value is not None:
            y = track.bottom() - track.height() * max(0.0, min(self.value, 1.0))
            p.setBrush(SLIDER_FILL)
            p.drawRoundedRect(QRectF(track.left(), y, track.width(), track.bottom() - y), 3, 3)
            p.setBrush(SLIDER_FILL if self._drag else TEXT_COLOR)
            p.drawRoundedRect(QRectF(track.center().x() - 13, y - self.HANDLE_H / 2, 26, self.HANDLE_H),
                              4, 4)
        p.end()
