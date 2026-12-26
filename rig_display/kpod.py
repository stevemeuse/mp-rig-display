"""Elecraft K-Pod (USB knob, eight buttons and a rocker) through Linux's hidraw.

The protocol is Elecraft's "KPod USB Application Interface Specification" v1.03: 8-byte
commands, each answered by one 8-byte report. The K-Pod sends nothing on its own, so it
is asked for news ('u') every POLL_MS. Nothing here changes the K-Pod's own settings,
LEDs or AUX outputs.
"""

from __future__ import annotations

import os
import struct
import sys
import time
from pathlib import Path
from typing import NamedTuple

from PyQt6.QtCore import QObject, QSocketNotifier, QTimer, pyqtSignal

POLL_MS = 40                 # knob ticks add up inside the K-Pod between polls
RETRY_MS = 2000              # look for a K-Pod this often while there is none
REPLY_S = 1.0                # it answers within about 2 ms; after this it's taken for dead
HID_ID = "HID_ID=0003:000004D8:0000F12D"
ROCKER_CENTER, ROCKER_RIGHT, ROCKER_LEFT = 0, 1, 2      # printed VFO B, RIT/XIT, VFO A
BUTTONS = range(1, 9)
TICKS_PER_TURN = 200


class Report(NamedTuple):
    news: bool               # False: nothing happened, and the other fields mean nothing
    ticks: int               # knob, since the last report; positive = clockwise
    button: int              # 1-8, 0 = none
    hold: bool
    rocker: int


def decode(data: bytes) -> Report:
    cmd, ticks, controls = struct.unpack_from("<BhB", data)
    return Report(cmd == ord("u"), ticks, controls & 0x0F, bool(controls & 0x10), controls >> 5 & 3)


def supported() -> bool:
    return sys.platform.startswith("linux")


def find_device(sysfs: str = "/sys/class/hidraw") -> str | None:
    """The K-Pod's device file, such as /dev/hidraw13."""
    for node in sorted(Path(sysfs).glob("hidraw*")):
        try:
            if HID_ID in (node / "device" / "uevent").read_text():
                return f"/dev/{node.name}"
        except OSError:
            continue                       # unplugged while we looked
    return None


def open_device(path: str) -> int:
    """Open and lock it: each event is reported once, so two readers would share them out."""
    import fcntl                           # not on Windows
    fd = os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        raise
    return fd


class KPod(QObject):
    """Finds the K-Pod, polls it, and finds it again after it's unplugged."""

    turned = pyqtSignal(int)               # ticks, positive = clockwise
    pressed = pyqtSignal(int, bool)        # button 1-8, True = held
    rockerMoved = pyqtSignal(int)          # ROCKER_*
    statusChanged = pyqtSignal(bool, str)  # connected, what to tell the user

    def __init__(self, parent=None, find=find_device, opener=open_device):
        super().__init__(parent)
        self._find, self._open = find, opener
        self._fd: int | None = None
        self._notifier: QSocketNotifier | None = None
        self._asked_at: float | None = None
        self._settling = False
        self._status: tuple[bool, str] | None = None
        self.rocker: int | None = None     # not known until the K-Pod's first report
        self._poll = QTimer(self, interval=POLL_MS, timeout=self._ask)
        self._retry = QTimer(self, interval=RETRY_MS, timeout=self._connect)

    @property
    def is_connected(self) -> bool:
        return self._fd is not None

    def start(self) -> None:
        if not self.is_connected and not self._retry.isActive():
            self._retry.start()
            self._connect()

    def stop(self) -> None:
        self._retry.stop()
        self._close()
        self._status = None

    # ---- connection -----------------------------------------------------------
    def _connect(self) -> None:
        path = self._find()
        if path is None:
            self._say(False, "No K-Pod found")
            return
        try:
            self._fd = self._open(path)
        except PermissionError:
            self._say(False, f"No permission to use the K-Pod ({path}): see the user guide")
            return
        except BlockingIOError:
            self._say(False, "Another program is using the K-Pod")
            return
        except OSError as e:
            self._say(False, f"Can't open the K-Pod: {e.strerror}")
            return
        self._retry.stop()
        self._asked_at = None
        self._settling = True
        self.rocker = None
        self._notifier = QSocketNotifier(self._fd, QSocketNotifier.Type.Read, self)
        self._notifier.activated.connect(self._on_readable)
        self._poll.start()
        self._say(True, f"K-Pod connected ({path})")

    def _close(self) -> None:
        self._poll.stop()
        if self._notifier is not None:
            self._notifier.setEnabled(False)
            self._notifier.deleteLater()
            self._notifier = None
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def _lost(self) -> None:
        self._close()
        self._say(False, "K-Pod disconnected")
        self._retry.start()

    def _say(self, connected: bool, text: str) -> None:
        if self._status != (connected, text):
            self._status = (connected, text)
            self.statusChanged.emit(connected, text)

    # ---- polling --------------------------------------------------------------
    def _ask(self) -> None:
        if self._asked_at is not None:     # one command at a time
            if time.monotonic() - self._asked_at > REPLY_S:
                self._lost()
            return
        try:
            # hidraw wants a report number first: 0, as the K-Pod doesn't use them
            os.write(self._fd, b"\0" + b"u".ljust(8, b"\0"))
        except OSError:
            self._lost()
            return
        self._asked_at = time.monotonic()

    def _on_readable(self) -> None:
        if self._fd is None:
            return
        try:
            data = os.read(self._fd, 64)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if len(data) < 4:
            self._lost()
            return
        self._asked_at = None
        self._handle(decode(data))

    def _handle(self, r: Report) -> None:
        if self._settling:
            # Whatever was turned or pressed before we connected is still queued in the
            # K-Pod: let it go, so the radio doesn't jump. Only the rocker is of use.
            if r.news:
                self.rocker = r.rocker
            else:
                self._settling = False
            return
        if not r.news:
            return
        # A first report that comes with a turn or a press only tells where the rocker
        # already was; one with neither means it was moved.
        moved = r.rocker != self.rocker and (self.rocker is not None or not (r.ticks or r.button))
        self.rocker = r.rocker
        if moved:
            self.rockerMoved.emit(r.rocker)
        if r.ticks:
            self.turned.emit(r.ticks)
        if r.button in BUTTONS:
            self.pressed.emit(r.button, r.hold)
