"""rigctld client.

Talks Hamlib's extended response protocol (``+`` prefix), so every reply ends
with an ``RPRT n`` line and framing is trivial (as in MP Rotor Control).

On connect it reads ``\\dump_state`` (model number, frequency ranges) and
``\\dump_caps`` (make/model, the levels, functions and modes the backend
offers), then polls: a fast set every cycle (frequency, mode, PTT, S-meter)
and a slow set every few cycles (VFO, split, levels, functions, RIT/XIT).
Only what the backend says it can read is polled, and a query the radio
refuses twice is dropped for the rest of the connection (the K3 backend
lists NB and AGC but refuses to read them, for example).

Set commands jump ahead of queued polls. A queued-but-unsent set of the
same kind is replaced, so spinning the tuning wheel doesn't pile up
commands, and a poll answer that predates a set is ignored, so the display
doesn't flick back to the old value.
"""

from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass, field

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtNetwork import QAbstractSocket, QTcpSocket

from . import DEFAULT_RIGCTLD_PORT

# Levels shown 0-100 %; the rest are plain numbers.
PERCENT_LEVELS = {"AF", "RF", "SQL", "NR", "RFPOWER", "MICGAIN", "COMP", "MONITOR_GAIN", "NOTCHF",
                  "VOXGAIN", "ANTIVOX", "BALANCE"}
# Sent a hair above the target: Hamlib 4.5's K3 backend truncates when it converts
# 0..1 to the radio's own steps (mic gain 0.333 -> 19/60, not 20/60).
LEVEL_SET_MARGIN = 0.0004
# Wheel steps for 0..1 levels start at 1 % and double, up to this, until the radio moves.
MAX_PERCENT_STEP = 0.16
SLOW_LEVELS = ("RFPOWER", "AF", "RF", "SQL", "NR", "MICGAIN", "COMP", "KEYSPD", "PREAMP", "ATT", "AGC")
SLOW_FUNCS = ("NB", "NR", "ANF", "APF", "VOX", "COMP", "TUNER", "RIT", "XIT", "LOCK", "MUTE")
# Hamlib error codes that mean "this rig can't do that" rather than a glitch:
# EINVAL, ENIMPL, ETIMEOUT, EPROTO, ENAVAIL. The K3 backend, for one, answers
# NB and AGC reads with EPROTO and APF with a 6 s ETIMEOUT.
UNSUPPORTED = {-1, -4, -5, -8, -11}
# Optional queries: dropped at the first failure, or if one answer takes longer
# than SLOW_QUERY_S (it would hold up the radio for everyone sharing rigctld).
OPTIONAL_PREFIXES = ("level:", "func:", "rit", "xit", "info", "max_power", "split_freq", "ant")
SLOW_QUERY_S = 2.0
# Queries known to fail on a radio, by Hamlib model, so that no client asks them
# even once. Asking costs more than time: on the K3 (Hamlib 4.5.5) reading APF
# fails only after 6 s, and if another client is using rigctld meanwhile, rigctld
# stops serving every client until it is restarted.
KNOWN_REFUSED: dict[int, frozenset[str]] = {
    2029: frozenset({"func:APF", "func:NB", "level:AGC"}),     # Elecraft K3
}
# Raw switch-tap commands that start the internal ATU's tune cycle, from the
# Elecraft K3S/K3/KX3 Programmer's Reference rev. F6: Table 7 (K3: "ATU Tune",
# nn 19) and Table 8 (KX3: "ATU TUNE", nn 44). Hamlib's K3/KX3 backends offer
# no TUNE vfo_op, so these go through send_raw.
ATU_TUNE_RAW = {2029: "SWT19;",      # K3
                2043: "SWT19;",      # K3S
                2045: "SWT44;"}      # KX3
AGC_NAMES = {0: "Off", 1: "Super fast", 2: "Fast", 3: "Slow", 4: "User", 5: "Medium", 6: "Auto"}


@dataclass
class RigCaps:
    model_number: int = 0
    manufacturer: str = ""
    model: str = ""
    get_levels: set[str] = field(default_factory=set)
    set_levels: set[str] = field(default_factory=set)
    level_ranges: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    get_funcs: set[str] = field(default_factory=set)
    set_funcs: set[str] = field(default_factory=set)
    modes: list[str] = field(default_factory=list)
    vfos: list[str] = field(default_factory=list)
    vfo_ops: set[str] = field(default_factory=set)
    preamp: list[int] = field(default_factory=list)       # dB steps the rig offers
    attenuator: list[int] = field(default_factory=list)
    rx_ranges: list[tuple[int, int]] = field(default_factory=list)
    tx_ranges: list[tuple[int, int]] = field(default_factory=list)
    can_get_ant: bool = False
    can_set_ant: bool = False
    antennas: list[int] = field(default_factory=list)     # antenna port numbers: [1, 2]
    ext_levels: set[str] = field(default_factory=set)     # backend extras, e.g. the K3's rx_ant

    @property
    def name(self) -> str:
        return f"{self.manufacturer} {self.model}".strip() or (
            f"Hamlib model {self.model_number}" if self.model_number else "")

    def can_receive(self, hz: int) -> bool:
        return not self.rx_ranges or any(lo <= hz <= hi for lo, hi in self.rx_ranges)


def _names(text: str, label: str) -> list[str]:
    m = re.search(rf"^{re.escape(label)}:[ \t]*(.*)$", text, re.M)
    if not m:
        return []
    return [w.split("(")[0] for w in m.group(1).split() if w and w != "None"]


def _extras(text: str, label: str) -> set[str]:
    """Names in a ``dump_caps`` "Extra levels:" (or functions, parameters) section:
    one tab in, each followed by its Type / Label lines two tabs in."""
    m = re.search(rf"^{re.escape(label)}:[ \t]*\n((?:\t.*\n?)*)", text, re.M)
    return set(re.findall(r"^\t(\w+)\s*$", m.group(1), re.M)) if m else set()


def caps_from_dump_caps(text: str, caps: RigCaps | None = None) -> RigCaps:
    """Parse ``\\dump_caps`` / ``rigctl -u`` output."""
    caps = caps or RigCaps()
    if m := re.search(r"^Model name:\s*(.+)$", text, re.M):
        caps.model = m.group(1).strip()
    if m := re.search(r"^Mfg name:\s*(.+)$", text, re.M):
        caps.manufacturer = m.group(1).strip()
    if m := re.search(r"^Caps dump for model:\s*(\d+)", text, re.M):
        caps.model_number = caps.model_number or int(m.group(1))
    caps.get_levels = set(_names(text, "Get level"))
    caps.set_levels = set(_names(text, "Set level"))
    if m := re.search(r"^Get level:[ \t]*(.*)$", text, re.M):
        for name, lo, hi, step in re.findall(r"(\w+)\((-?[\d.]+)\.\.(-?[\d.]+)/(-?[\d.]+)\)", m.group(1)):
            caps.level_ranges[name] = (float(lo), float(hi), float(step))
    caps.get_funcs = set(_names(text, "Get functions"))
    caps.set_funcs = set(_names(text, "Set functions"))
    caps.modes = _names(text, "Mode list")
    caps.vfos = _names(text, "VFO list")
    caps.vfo_ops = set(_names(text, "VFO Ops"))
    for label, attr in (("Preamp", "preamp"), ("Attenuator", "attenuator")):
        if m := re.search(rf"^{label}:[ \t]*(.*)$", text, re.M):
            setattr(caps, attr, [int(v) for v in re.findall(r"(\d+)dB", m.group(1)) if int(v)])
    caps.ext_levels = _extras(text, "Extra levels")
    caps.can_get_ant = bool(re.search(r"^Can get Ant:\s*Y", text, re.M))
    caps.can_set_ant = bool(re.search(r"^Can set Ant:\s*Y", text, re.M))
    # every frequency range lists its antennas ("Antenna list: ANT1 ANT2")
    caps.antennas = sorted({int(n) for line in re.findall(r"^\s*Antenna list:(.*)$", text, re.M)
                            for n in re.findall(r"\bANT(\d+)\b", line)})
    return caps


def caps_from_dump_state(text: str, caps: RigCaps | None = None) -> RigCaps:
    """Model number and RX/TX frequency ranges from ``\\dump_state``."""
    caps = caps or RigCaps()
    lines = [ln.strip() for ln in text.splitlines()
             if ln.strip() and not ln.startswith(("dump_state", "RPRT"))]
    if len(lines) < 3:
        return caps
    try:
        caps.model_number = int(lines[1])
    except ValueError:
        return caps
    ranges: list[list[tuple[int, int]]] = [[], []]
    which = 0
    for ln in lines[3:]:
        parts = ln.split()
        if len(parts) < 2:
            break
        try:
            lo, hi = float(parts[0]), float(parts[1])
        except ValueError:
            break
        if lo == 0 and hi == 0:
            which += 1
            if which > 1:
                break
            continue
        ranges[which].append((int(lo), int(hi)))
    caps.rx_ranges, caps.tx_ranges = ranges
    return caps


@dataclass
class RigState:
    freq: int | None = None
    mode: str = ""
    passband: int = 0
    vfo: str = ""
    ptt: bool = False
    split: bool = False
    tx_vfo: str = ""
    split_freq: int | None = None
    rit: int = 0
    xit: int = 0
    strength: float | None = None        # dB relative to S9
    power_w: float | None = None         # RFPOWER_METER_WATTS while transmitting
    max_power_w: float | None = None     # RFPOWER 1.0 in watts on this band / mode
    info: str = ""
    ant: int | None = None               # antenna port in use (1, 2 …)
    levels: dict[str, float] = field(default_factory=dict)
    funcs: dict[str, bool] = field(default_factory=dict)


def _value(text: str, key: str) -> str | None:
    m = re.search(rf"^{re.escape(key)}:\s*(.*)$", text, re.M)
    return m.group(1).strip() if m else None


def _bare_value(reply: list[str]) -> str | None:
    """get_level / get_func answer: the line between the echo and RPRT."""
    body = [ln for ln in reply[1:-1] if ln]
    return body[-1] if body else None


class RigClient(QObject):
    """Asynchronous rigctld client. One command in flight at a time."""

    connectedChanged = pyqtSignal(bool)
    capsChanged = pyqtSignal(object)        # RigCaps
    stateChanged = pyqtSignal(object)       # RigState (the same object, updated in place)
    statusMessage = pyqtSignal(str)        # notes for the status bar; "" clears them
    errorOccurred = pyqtSignal(str)
    droppedChanged = pyqtSignal(int, object)   # model number, set of refused queries

    # Never cut the connection while rigctld is mid-command: Hamlib 4.5's rigctld
    # can wedge for good when a client disconnects during a radio transaction.
    # After SLOW_MS we only say the radio is slow; after DEAD_MS rigctld itself
    # is assumed stuck and the connection is dropped.
    SLOW_MS = 8000
    DEAD_MS = 60000
    RECONNECT_MS = 3000
    SLOW_EVERY = 5               # slow poll once per this many fast cycles

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sock = QTcpSocket(self)
        self._sock.connected.connect(self._on_connected)
        self._sock.disconnected.connect(self._on_disconnected)
        self._sock.readyRead.connect(self._on_ready_read)
        self._sock.errorOccurred.connect(self._on_socket_error)
        self._host, self._port = "localhost", DEFAULT_RIGCTLD_PORT
        self._want = False
        self._connected = False
        # (kind, command line, is_set)
        self._queue: deque[tuple[str, str, bool]] = deque()
        self._inflight: tuple[str, str, bool] | None = None
        self._inflight_seq = 0
        self._seq = 0
        self._last_set_seq: dict[str, int] = {}
        self._buf = b""
        self._reply: list[str] = []
        self._fails: dict[str, int] = {}
        self._dropped: set[str] = set()
        self._cycle = 0
        self._max_power_key: tuple | None = None
        self._level_step: dict[str, float] = {}      # learned wheel step per level
        self._nudge: tuple[str, float, int, float] | None = None
        # per level: (value the wheel asked for, value the radio settled on)
        self._wheel_pos: dict[str, tuple[float, float]] = {}
        self.caps = RigCaps()
        self.state = RigState()
        self.poll_ms = 500
        self._sent_at = 0.0
        self.known_bad: dict[int, set[str]] = {}     # model number -> queries it refuses
        self.builtin_refused = KNOWN_REFUSED          # the same, known in advance
        self._poll = QTimer(self, timeout=self._queue_poll)
        # After ATU Tune: watch PTT closely so a short tune cycle shows up.
        self._watch_tx_until = 0.0
        self._watch_tx_seen = False
        self._tx_watch = QTimer(self, interval=100, timeout=self._watch_tx)
        self._cmd_timer = QTimer(self, singleShot=True, interval=self.SLOW_MS,
                                 timeout=self._on_cmd_slow)
        self._dead_timer = QTimer(self, singleShot=True, interval=self.DEAD_MS,
                                  timeout=self._on_cmd_timeout)
        self._reconnect = QTimer(self, singleShot=True, interval=self.RECONNECT_MS,
                                 timeout=self._try_connect)

    # ------------------------------------------------------------------ API
    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def dropped(self) -> set[str]:
        """Queries the radio refused, so no longer polled (e.g. 'level:AGC')."""
        return self._dropped

    @property
    def address(self) -> str:
        return f"{self._host}:{self._port}"

    def start(self, host: str, port: int, poll_ms: int = 500) -> None:
        self.stop()
        self._host, self._port, self.poll_ms = host, port, poll_ms
        self._want = True
        self._try_connect()

    def stop(self, wait_ms: int = 8000) -> None:
        """Disconnect, but first let a command already sent to the radio finish
        (up to ``wait_ms``): see SLOW_MS."""
        self._want = False
        for t in (self._poll, self._reconnect, self._tx_watch):
            t.stop()
        self._queue.clear()
        if self._inflight and self._sock.state() == QAbstractSocket.SocketState.ConnectedState:
            deadline = time.monotonic() + wait_ms / 1000
            while self._inflight and time.monotonic() < deadline:
                if self._sock.waitForReadyRead(200):
                    self._on_ready_read()
        for t in (self._cmd_timer, self._dead_timer):
            t.stop()
        self._inflight = None
        if self._sock.state() == QAbstractSocket.SocketState.ConnectedState:
            self._sock.disconnectFromHost()
            if self._sock.state() != QAbstractSocket.SocketState.UnconnectedState:
                self._sock.waitForDisconnected(500)
        if self._sock.state() != QAbstractSocket.SocketState.UnconnectedState:
            self._sock.abort()
        self._set_connected(False)

    # set commands --------------------------------------------------------
    def set_freq(self, hz: int) -> None:
        hz = max(int(hz), 0)
        self.state.freq = hz
        self._set("freq", f"+F {hz}")
        self.stateChanged.emit(self.state)

    def set_mode(self, mode: str) -> None:
        self.state.mode = mode
        self._set("mode", f"+M {mode} -1")            # -1: keep the current passband
        self.stateChanged.emit(self.state)

    def set_vfo(self, vfo: str) -> None:
        self.state.vfo = vfo
        self._set("vfo", f"+V {vfo}")
        self._queue_once("freq", "+f")
        self._queue_once("mode", "+m")
        self.stateChanged.emit(self.state)

    def set_split(self, on: bool) -> None:
        self.state.split = on
        rx = self.state.vfo or "VFOA"
        tx = "VFOA" if rx == "VFOB" else "VFOB"
        self._set("split", f"+S {1 if on else 0} {tx if on else rx}")
        self.stateChanged.emit(self.state)

    def set_ant(self, n: int) -> None:
        """Switch to antenna port ``n`` (Hamlib's generic set_ant; option 0)."""
        self.state.ant = n
        self._set("ant", f"+Y {n} 0")
        self._queue_next("ant", "+y 0")
        self.stateChanged.emit(self.state)

    def vfo_op(self, op: str) -> None:
        self._set(f"op:{op}", f"+G {op}")
        self._queue_once("freq", "+f")

    def set_func(self, name: str, on: bool) -> None:
        self.state.funcs[name] = on
        self._set(f"func:{name}", f"+U {name} {1 if on else 0}")
        self.stateChanged.emit(self.state)

    def set_level(self, name: str, value: float) -> None:
        self.state.levels[name] = value
        if name in PERCENT_LEVELS:
            text = f"{min(1.0, value + LEVEL_SET_MARGIN):.4f}" if value > 0 else "0"
        else:
            text = f"{value:.0f}"
        self._set(f"level:{name}", f"+L {name} {text}")
        self.stateChanged.emit(self.state)

    def _level_bounds(self, name: str) -> tuple[float, float, float]:
        """(low, high, smallest step) for the mouse wheel."""
        if name in PERCENT_LEVELS:
            return 0.0, 1.0, 0.01
        lo, hi, step = self.caps.level_ranges.get(name, (0.0, 0.0, 0.0))
        if hi <= lo:
            lo, hi = float("-inf"), float("inf")
        return lo, hi, step or 1.0

    def nudge_level(self, name: str, steps: int) -> None:
        """Mouse wheel on a level: move it ``steps`` notches. Many radios have
        coarser steps than 1 % (the K3's squelch has about 29), so the value is
        read back; if the radio didn't move, the step doubles and it tries again,
        and the bigger step is kept for that level."""
        cur = self.state.levels.get(name)
        if cur is None or not steps:
            return
        asked, settled = self._wheel_pos.get(name, (None, None))
        if asked is not None and abs(cur - settled) < 1e-6:
            # step from where the wheel asked to be, not from the radio's rounded
            # value, so rounding doesn't pile up notch after notch
            cur = asked
        lo, hi, base = self._level_bounds(name)
        step = self._level_step.get(name, base)
        target = min(hi, max(lo, cur + steps * step))
        if name in PERCENT_LEVELS:
            target = round(target, 4)
        if target == cur:
            return                                  # already at the end of its range
        self._nudge = (name, self.state.levels[name], steps, target)
        self.set_level(name, target)
        self._queue_next(f"level:{name}", f"+l {name}")

    def _nudge_result(self, name: str, actual: float) -> None:
        name_, before, steps, target = self._nudge
        self._nudge = None
        lo, hi, base = self._level_bounds(name)
        if abs(actual - before) > 1e-6:
            self._wheel_pos[name] = (target, actual)
            if name in self._level_step:
                # it took a bigger step to move: keep the radio's own step size,
                # as just seen, so later notches move exactly one step
                self._level_step[name] = max(base, round(abs(actual - before) / abs(steps), 6))
                self._wheel_pos[name] = (actual, actual)
            return
        self._wheel_pos.pop(name, None)
        bigger = self._level_step.get(name, base) * 2
        limit = MAX_PERCENT_STEP if name in PERCENT_LEVELS else base * 8
        if bigger <= limit + 1e-9:
            self._level_step[name] = bigger
            self.nudge_level(name, steps)

    def can_atu_tune(self) -> bool:
        return self.caps.model_number in ATU_TUNE_RAW

    def atu_tune(self) -> None:
        """Tap ATU TUNE: the radio transmits while its internal ATU tunes."""
        raw = ATU_TUNE_RAW.get(self.caps.model_number)
        if raw:
            self.send_raw("atu_tune", raw)
            self._watch_tx_until = time.monotonic() + 10.0
            self._watch_tx_seen = False
            self._tx_watch.start()

    def _watch_tx(self) -> None:
        """Poll PTT every 100 ms for up to 10 s, or until the radio has keyed and unkeyed."""
        done = self._watch_tx_seen and not self.state.ptt
        if done or time.monotonic() > self._watch_tx_until or not self._connected:
            self._tx_watch.stop()
            return
        urgent = [("ptt", "+t")]
        if self.state.ptt:
            self._watch_tx_seen = True
            if "RFPOWER_METER_WATTS" in self.caps.get_levels:
                urgent.append(("level:RFPOWER_METER_WATTS", "+l RFPOWER_METER_WATTS"))
        # first in line after any set, ahead of the routine polls
        sets = sum(1 for c in self._queue if c[2])
        for kind, line in reversed(urgent):
            if self._inflight and self._inflight[0] == kind:
                continue
            self._queue = deque(c for c in self._queue if c[0] != kind or c[2])
            self._queue.insert(sets, (kind, line, False))
        self._pump()

    def send_raw(self, kind: str, text: str) -> None:
        """A raw radio command that has no reply (Elecraft SET commands).
        "send_raw 0" reads nothing back; plain "w" would wait for a CR the
        K3 never sends, and hold rigctld for a long time."""
        self._set(kind, f"+\\send_raw 0 {text}")

    def set_rit(self, hz: int) -> None:
        self.state.rit = hz
        self._set("rit", f"+J {hz}")
        self.stateChanged.emit(self.state)

    # ------------------------------------------------------------ internals
    def _set(self, kind: str, line: str) -> None:
        """Queue a set ahead of the polls, replacing an unsent one of the same kind."""
        self._queue = deque(c for c in self._queue if not (c[2] and c[0] == kind))
        sets = sum(1 for c in self._queue if c[2])
        self._queue.insert(sets, (kind, line, True))
        self._pump()

    def _queue_next(self, kind: str, line: str) -> None:
        """A read to send straight after the queued sets (reading back a change)."""
        self._queue = deque(c for c in self._queue if c[0] != kind or c[2])
        sets = sum(1 for c in self._queue if c[2])
        self._queue.insert(sets, (kind, line, False))
        self._pump()

    def _queue_once(self, kind: str, line: str) -> None:
        if kind in self._dropped:
            return
        if any(c[0] == kind and not c[2] for c in self._queue):
            return
        if self._inflight and self._inflight[0] == kind and not self._inflight[2]:
            return
        self._queue.append((kind, line, False))

    def _try_connect(self) -> None:
        if not self._want or self._sock.state() != QAbstractSocket.SocketState.UnconnectedState:
            return
        self._sock.connectToHost(self._host, self._port)

    def _set_connected(self, value: bool) -> None:
        if value != self._connected:
            self._connected = value
            self.connectedChanged.emit(value)

    def _on_connected(self) -> None:
        self._buf, self._reply, self._inflight = b"", [], None
        self._fails.clear()
        self._dropped.clear()
        self._last_set_seq.clear()
        self._cycle = 0
        self._max_power_key = None
        self._level_step.clear()
        self._wheel_pos.clear()
        self._nudge = None
        self.caps = RigCaps()
        self.state = RigState()
        self._set_connected(True)
        self.statusMessage.emit("")       # the status bar's connection label says the rest
        self._queue.append(("dump_state", "+\\dump_state", False))
        self._queue.append(("dump_caps", "+\\dump_caps", False))
        self._queue.append(("info", "+\\get_info", False))
        self._queue_poll()
        self._poll.start(self.poll_ms)

    def _on_disconnected(self) -> None:
        self._poll.stop()
        self._tx_watch.stop()
        self._cmd_timer.stop()
        self._dead_timer.stop()
        self._inflight = None
        self._queue.clear()
        self._set_connected(False)
        if self._want:
            self.statusMessage.emit("Lost connection to rigctld; retrying …")
            self._reconnect.start(self.RECONNECT_MS)

    def _on_socket_error(self, _err) -> None:
        if self._want and not self._connected:
            self.statusMessage.emit(f"rigctld not reachable at {self.address} "
                                    f"({self._sock.errorString()}); retrying …")
            self._sock.abort()
            self._reconnect.start(self.RECONNECT_MS)

    def _queue_poll(self) -> None:
        if any(not c[2] for c in self._queue):
            # the last cycle hasn't finished: never pile polls up behind a slow radio
            self._pump()
            return
        if self._cycle > 0 and any(k.startswith("dump") for k, *_ in
                                   [*self._queue, *([self._inflight] if self._inflight else [])]):
            # still waiting for the capability dumps: don't flood the queue
            self._pump()
            return
        c = self.caps
        self._queue_once("freq", "+f")
        self._queue_once("mode", "+m")
        self._queue_once("ptt", "+t")
        if self.state.ptt and "RFPOWER_METER_WATTS" in c.get_levels:
            self._queue_once("level:RFPOWER_METER_WATTS", "+l RFPOWER_METER_WATTS")
        elif "STRENGTH" in c.get_levels or not c.get_levels:
            self._queue_once("level:STRENGTH", "+l STRENGTH")
        if self._cycle % self.SLOW_EVERY == 0:
            self._queue_once("vfo", "+v")
            self._queue_once("split", "+s")
            if self.state.split:
                self._queue_once("split_freq", "+i")
            for name in SLOW_LEVELS:
                if name in c.get_levels:
                    self._queue_once(f"level:{name}", f"+l {name}")
            for name in SLOW_FUNCS:
                if name in c.get_funcs:
                    self._queue_once(f"func:{name}", f"+u {name}")
            if "RIT" in c.get_funcs:
                self._queue_once("rit", "+j")
            if "XIT" in c.get_funcs:
                self._queue_once("xit", "+z")
            if c.can_get_ant and len(c.antennas) > 1:
                self._queue_once("ant", "+y 0")     # 0: the antenna in use
            if "rx_ant" in c.ext_levels:
                self._queue_once("level:rx_ant", "+l rx_ant")
            self._queue_max_power()
        self._cycle += 1
        self._pump()

    def _queue_max_power(self) -> None:
        """Full-scale watts (RFPOWER = 1.0) for this band and mode, for the power bar."""
        s = self.state
        if s.freq is None or not s.mode:
            return
        key = (s.freq // 1_000_000, s.mode)
        if key != self._max_power_key:
            self._max_power_key = key
            self._queue_once("max_power", f"+\\power2mW 1.0 {s.freq} {s.mode}")

    def _pump(self) -> None:
        if not self._connected or self._inflight or not self._queue:
            return
        self._inflight = self._queue.popleft()
        self._seq += 1
        self._inflight_seq = self._seq
        if self._inflight[2]:
            self._last_set_seq[self._inflight[0]] = self._seq
        self._reply = []
        self._sent_at = time.monotonic()
        self._sock.write((self._inflight[1] + "\n").encode())
        self._cmd_timer.start()
        self._dead_timer.start()

    def _on_ready_read(self) -> None:
        self._buf += bytes(self._sock.readAll())
        while b"\n" in self._buf:
            raw, self._buf = self._buf.split(b"\n", 1)
            line = raw.decode(errors="replace").rstrip()
            if not line.strip():
                continue
            self._reply.append(line)
            if line.startswith("RPRT"):
                self._finish_reply()

    def _stale(self, kind: str, seq: int) -> bool:
        """A poll answer that a newer (or still queued) set has overtaken."""
        if any(c[2] and c[0] == kind for c in self._queue):
            return True
        return self._last_set_seq.get(kind, 0) > seq

    def _finish_reply(self) -> None:
        self._cmd_timer.stop()
        self._dead_timer.stop()
        took = time.monotonic() - self._sent_at
        if self._inflight is None:
            self._reply = []
            return
        kind, line, is_set = self._inflight
        seq = self._inflight_seq
        reply, self._reply, self._inflight = self._reply, [], None
        try:
            code = int(reply[-1].split()[1])
        except (IndexError, ValueError):
            code = 0
        if took > self.SLOW_MS / 1000:
            self.statusMessage.emit("")   # clear "Waiting for the radio …"
        if code != 0:
            self._on_failure(kind, line, is_set, code)
        elif not is_set and not self._stale(kind, seq):
            self._apply(kind, reply)
            if took > SLOW_QUERY_S and kind.startswith(OPTIONAL_PREFIXES):
                self._drop(kind)
        elif is_set and kind.startswith("op:"):
            self._queue_once("freq", "+f")
        self._pump()

    def _on_failure(self, kind: str, line: str, is_set: bool, code: int) -> None:
        if is_set:
            self.errorOccurred.emit(f"The radio refused '{line.lstrip('+')}' (Hamlib error {code})")
            # read the real value back
            self._cycle = 0
            return
        if kind.startswith(OPTIONAL_PREFIXES) and code in UNSUPPORTED:
            self._drop(kind)
        elif code in UNSUPPORTED or kind.startswith("dump"):
            # core queries (frequency, mode …): only give up after repeated failures
            self._fails[kind] = self._fails.get(kind, 0) + 1
            if self._fails[kind] >= 3 and kind not in ("freq", "mode"):
                self._drop(kind)

    def _drop(self, kind: str) -> None:
        """Stop polling a query, and remember it for this radio model."""
        if kind in self._dropped:
            return
        self._dropped.add(kind)
        if kind.startswith("func:"):
            self.state.funcs.pop(kind[5:], None)
        elif kind.startswith("level:"):
            self.state.levels.pop(kind[6:], None)
        model = self.caps.model_number
        if model and kind.startswith(OPTIONAL_PREFIXES):
            self.known_bad.setdefault(model, set()).add(kind)
            self.droppedChanged.emit(model, set(self.known_bad[model]))
        self.stateChanged.emit(self.state)

    def _apply(self, kind: str, reply: list[str]) -> None:
        text = "\n".join(reply)
        s = self.state
        if kind == "dump_state":
            caps_from_dump_state(text, self.caps)
            model = self.caps.model_number
            self._dropped |= self.known_bad.get(model, set()) | self.builtin_refused.get(model, set())
            return
        if kind == "dump_caps":
            caps_from_dump_caps(text, self.caps)
            self.capsChanged.emit(self.caps)
            return
        if kind == "info":
            v = _value(text, "Info")
            s.info = "" if v in (None, "None") else v
        elif kind == "freq":
            if (v := _value(text, "Frequency")) is not None:
                s.freq = int(float(v))
        elif kind == "mode":
            s.mode = _value(text, "Mode") or s.mode
            try:
                s.passband = int(_value(text, "Passband") or 0)
            except ValueError:
                pass
        elif kind == "vfo":
            s.vfo = _value(text, "VFO") or s.vfo
        elif kind == "ptt":
            was = s.ptt
            s.ptt = (_value(text, "PTT") or "0") != "0"
            if s.ptt != was:
                s.power_w = None
                s.strength = None
        elif kind == "split":
            s.split = (_value(text, "Split") or "0") != "0"
            s.tx_vfo = _value(text, "TX VFO") or ""
        elif kind == "split_freq":
            if (v := _value(text, "TX Frequency")) is not None:
                s.split_freq = int(float(v))
        elif kind == "rit":
            s.rit = int(float(_value(text, "RIT") or 0))
        elif kind == "xit":
            s.xit = int(float(_value(text, "XIT") or 0))
        elif kind == "ant":
            if m := re.match(r"ANT(\d+)", _value(text, "AntCurr") or ""):
                s.ant = int(m.group(1))
        elif kind == "max_power":
            if (v := _value(text, "Power mW")) is not None:
                s.max_power_w = float(v) / 1000.0
        elif kind.startswith("level:"):
            name = kind[6:]
            v = _bare_value(reply)
            try:
                val = float(v) if v is not None else None
            except ValueError:
                val = None
            if val is None:
                return
            if name == "STRENGTH":
                s.strength = val
            elif name == "RFPOWER_METER_WATTS":
                s.power_w = val
            else:
                s.levels[name] = val
                if self._nudge and self._nudge[0] == name:
                    self._nudge_result(name, val)
        elif kind.startswith("func:"):
            v = _bare_value(reply)
            if v is not None and v.strip() in ("0", "1"):
                s.funcs[kind[5:]] = v.strip() == "1"
        self.stateChanged.emit(s)

    def _on_cmd_slow(self) -> None:
        kind = self._inflight[0] if self._inflight else "?"
        self.statusMessage.emit(f"Waiting for the radio (rigctld still working on '{kind}') …")

    def _on_cmd_timeout(self) -> None:
        kind = self._inflight[0] if self._inflight else "?"
        self.errorOccurred.emit(f"rigctld hasn't answered '{kind}' in {self.DEAD_MS // 1000} s; "
                                "it may need restarting. Reconnecting …")
        self._cmd_timer.stop()
        self._inflight = None
        self._sock.abort()
        self._on_disconnected()


def s_units(db_over_s9: float) -> str:
    """Hamlib STRENGTH (dB relative to S9, 6 dB per S unit) as S-meter text."""
    if db_over_s9 > 0.5:
        return f"S9+{round(db_over_s9):d}"
    s = max(0, min(9, round(9 + db_over_s9 / 6)))
    return f"S{s}"


def format_freq(hz: int) -> str:
    """14074000 -> '14.074.000' (MHz.kHz.Hz)."""
    mhz, rest = divmod(int(hz), 1_000_000)
    khz, h = divmod(rest, 1000)
    return f"{mhz}.{khz:03d}.{h:03d}"
