# Vendored from mp-common 0.4.0 (sha256 59221651b7709401): edit it there, then run `make sync-common`.
"""Light / dark / follow-the-desktop appearance for the window chrome: the menu
bar, menus, dialogs and (on X11) the title bar. The app's own canvas is
always dark.

Dark is the Fusion style with a palette built from the canvas's own colours.
Light is the style and palette Qt started with, or plain Fusion if those were
dark. "System" asks the desktop which it prefers and follows it as it changes.
"""

from __future__ import annotations

import ctypes
import ctypes.util

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor, QGuiApplication, QPalette
from PyQt6.QtWidgets import QApplication, QStyleFactory, QWidget
from PyQt6 import sip

try:
    from PyQt6.QtDBus import (QDBus, QDBusArgument, QDBusConnection, QDBusMessage,
                              QDBusVariant)
except ImportError:            # no D-Bus: fall back to Qt's own idea of the palette
    QDBusMessage = None

from .style import BG_COLOR, REFLECTED_COLOR, SPACE_COLOR, TEXT_COLOR

THEMES = (("system", "&System"), ("light", "&Light"), ("dark", "&Dark"))

PORTAL = ("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
          "org.freedesktop.portal.Settings")


def dark_palette() -> QPalette:
    R, G = QPalette.ColorRole, QPalette.ColorGroup
    text = TEXT_COLOR
    disabled = QColor("#76828d")
    p = QPalette()
    for role, c in ((R.Window, SPACE_COLOR), (R.WindowText, text),
                    (R.Base, BG_COLOR), (R.AlternateBase, QColor("#202b36")),
                    (R.Text, text), (R.Button, QColor("#25313c")), (R.ButtonText, text),
                    (R.BrightText, QColor("#ffffff")),
                    (R.Light, QColor("#3a4a59")), (R.Midlight, QColor("#2e3b47")),
                    (R.Mid, QColor("#1d2731")), (R.Dark, QColor("#0b1014")),
                    (R.Shadow, QColor("#000000")),
                    (R.Highlight, QColor("#1f7fa3")), (R.HighlightedText, QColor("#ffffff")),
                    (R.Link, REFLECTED_COLOR), (R.LinkVisited, QColor("#9fb7ff")),
                    (R.ToolTipBase, QColor("#25313c")), (R.ToolTipText, text),
                    (R.PlaceholderText, disabled)):
        p.setColor(role, c)
    for role in (R.WindowText, R.Text, R.ButtonText, R.HighlightedText):
        p.setColor(G.Disabled, role, disabled)
    p.setColor(G.Disabled, R.Highlight, QColor("#2e3b47"))
    p.setColor(G.Disabled, R.Button, QColor("#1f2933"))
    return p


def is_dark(p: QPalette) -> bool:
    return p.color(QPalette.ColorRole.Window).lightness() < 128


# ---- what the desktop prefers ---------------------------------------------------------

def _unwrap(v):
    while isinstance(v, QDBusVariant):
        v = v.variant()
    if isinstance(v, QDBusArgument):
        return None
    return v


def _portal_read(namespace: str, key: str):
    """One value from the desktop portal's settings, or None."""
    if QDBusMessage is None:
        return None
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return None
    msg = QDBusMessage.createMethodCall(*PORTAL, "Read")
    msg.setArguments([namespace, key])
    reply = bus.call(msg, QDBus.CallMode.Block, 500)
    if reply.type() != QDBusMessage.MessageType.ReplyMessage or not reply.arguments():
        return None
    return _unwrap(reply.arguments()[0])


def scheme_from_settings(appearance, gnome_scheme, gtk_theme) -> str | None:
    """'dark', 'light' or None from the portal's org.freedesktop.appearance
    color-scheme (1 dark, 2 light), GNOME's color-scheme and the GTK theme name."""
    if appearance == 1:
        return "dark"
    if appearance == 2:
        return "light"
    if gnome_scheme == "prefer-dark":
        return "dark"
    if gnome_scheme == "prefer-light":
        return "light"
    if isinstance(gtk_theme, str) and gtk_theme:
        return "dark" if "dark" in gtk_theme.lower() else "light"
    return None


def _qt_scheme() -> str | None:
    """Qt 6.5 and later know the desktop's colour scheme themselves."""
    hints = QGuiApplication.styleHints()
    if not hasattr(hints, "colorScheme"):
        return None
    cs = hints.colorScheme()
    if cs == Qt.ColorScheme.Dark:
        return "dark"
    if cs == Qt.ColorScheme.Light:
        return "light"
    return None


# ---- the X11 title bar ------------------------------------------------------------------

class _X11:
    """Sets _GTK_THEME_VARIANT on a window, which Mutter, Muffin (Cinnamon),
    Marco and other GTK-themed window managers use to draw a dark title bar."""

    def __init__(self):
        self.ok = False
        name = ctypes.util.find_library("X11")
        if not name:
            return
        try:
            x = ctypes.CDLL(name)
        except OSError:
            return
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x.XInternAtom.restype = ctypes.c_ulong
        x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        x.XDeleteProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
        x.XFlush.argtypes = [ctypes.c_void_p]
        self.dpy = x.XOpenDisplay(None)
        if not self.dpy:
            return
        self.x = x
        self.variant = x.XInternAtom(self.dpy, b"_GTK_THEME_VARIANT", 0)
        self.utf8 = x.XInternAtom(self.dpy, b"UTF8_STRING", 0)
        self.ok = True

    def set_dark(self, wid: int, dark: bool) -> None:
        if dark:
            self.x.XChangeProperty(self.dpy, wid, self.variant, self.utf8, 8, 0, b"dark", 4)
        else:
            self.x.XDeleteProperty(self.dpy, wid, self.variant)
        self.x.XFlush(self.dpy)


# ---- the manager ------------------------------------------------------------------------

class ThemeManager(QObject):
    """Owns the application's style and palette. ``set_mode`` picks
    system / light / dark; ``changed`` fires with True when the result is dark."""

    changed = pyqtSignal(bool)

    def __init__(self, app: QApplication):
        super().__init__(app)
        self.app = app
        self.mode = "system"
        self.dark = False
        self._orig_style = app.style().name()
        self._orig_palette = QPalette(app.palette())
        self._x11 = _X11() if QGuiApplication.platformName() == "xcb" else None
        if self._x11 is not None and not self._x11.ok:
            self._x11 = None
        self._system = self._detect()
        # The filter only colours title bars, which happens only on X11. Elsewhere don't
        # install it: an app-wide filter hands Python every event of every object, even
        # one Qt is part-way through destroying, and wrapping that crashed tests on
        # Windows (and its window list did on macOS, see _apply).
        if self._x11 is not None:
            app.installEventFilter(self)
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda _cs: self._system_changed())
        self._watch_portal()

    # what the desktop wants
    def _detect(self) -> str:
        found = _qt_scheme() or scheme_from_settings(
            _portal_read("org.freedesktop.appearance", "color-scheme"),
            _portal_read("org.gnome.desktop.interface", "color-scheme"),
            _portal_read("org.gnome.desktop.interface", "gtk-theme"))
        return found or ("dark" if is_dark(self._orig_palette) else "light")

    def system_is_dark(self) -> bool:
        return self._system == "dark"

    def _watch_portal(self) -> None:
        if QDBusMessage is None:
            return
        bus = QDBusConnection.sessionBus()
        if bus.isConnected():
            bus.connect(PORTAL[0], PORTAL[1], PORTAL[2], "SettingChanged", self._on_portal)

    @(pyqtSlot(QDBusMessage) if QDBusMessage is not None else (lambda f: f))
    def _on_portal(self, msg) -> None:
        args = msg.arguments()
        if tuple(args[:2]) in (("org.freedesktop.appearance", "color-scheme"),
                                ("org.gnome.desktop.interface", "color-scheme"),
                                ("org.gnome.desktop.interface", "gtk-theme")):
            # Several keys often change together: read them once they have.
            QTimer.singleShot(200, self._system_changed)

    def _system_changed(self) -> None:
        now = self._detect()
        if now != self._system:
            self._system = now
            if self.mode == "system":
                self._apply()

    # applying it
    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in dict(THEMES) else "system"
        self._apply()

    def follows_desktop(self) -> bool:
        """True when the app looks like the desktop, so native (desktop-drawn)
        dialogs will match it."""
        return self.dark == self.system_is_dark()

    def _apply(self) -> None:
        dark = self.mode == "dark" or (self.mode == "system" and self.system_is_dark())
        if dark:
            self.app.setStyle(QStyleFactory.create("Fusion"))
            self.app.setPalette(dark_palette())
        elif is_dark(self._orig_palette):
            fusion = QStyleFactory.create("Fusion")
            self.app.setStyle(fusion)
            self.app.setPalette(fusion.standardPalette())
        else:
            self.app.setStyle(QStyleFactory.create(self._orig_style))
            self.app.setPalette(self._orig_palette)
        self.dark = dark
        # Title bars are only coloured on X11. Elsewhere don't even list the windows:
        # wrapping each one for Python can touch a widget Qt is already destroying,
        # which crashed the theme tests on macOS.
        if self._x11 is not None:
            for w in self.app.topLevelWidgets():
                self._title_bar(w)
        self.changed.emit(dark)

    def _title_bar(self, w: QWidget) -> None:
        """Only real windows and dialogs that are already on screen: menus and
        tool tips have no title bar, and winId() would create a native window."""
        if (self._x11 is None or not w.isWindow() or not w.isVisible()
                or w.windowType() not in (Qt.WindowType.Window, Qt.WindowType.Dialog)):
            return
        self._x11.set_dark(window_id(w), self.dark)

    def _title_bar_later(self, w: QWidget) -> None:
        if not sip.isdeleted(w):
            self._title_bar(w)

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
            self._title_bar(obj)
            # Changing a flag such as stays-on-top makes Qt's xcb backend replace the X
            # window while showing it, after this event: mark the new one too.
            QTimer.singleShot(0, lambda w=obj: self._title_bar_later(w))
        return False


def window_id(w: QWidget) -> int:
    """The X window on screen now. QWidget.winId() keeps the first one's id: when Qt's
    xcb backend replaces the X window (as it does when stays-on-top changes), only the
    QWindow has the new one."""
    h = w.windowHandle()
    return int(h.winId()) if h is not None else int(w.winId())
