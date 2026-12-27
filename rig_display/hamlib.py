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

from PyQt6.QtCore import QTimer, pyqtSignal

from . import DEFAULT_RIGCTLD_PORT
from .hamlib_client import Command, HamlibClient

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
OPTIONAL_PREFIXES = ("level:", "func:", "rit", "xit", "info", "max_power", "split_freq", "ant",
                     "display_text")
SLOW_QUERY_S = 2.0
# The transmit meters, by RigState.tx_meter.
TX_METERS = {"power": "RFPOWER_METER_WATTS", "alc": "ALC"}
TX_METER_KINDS = {f"level:{name}" for name in TX_METERS.values()}
# Radios with one transmit bar graph, showing power or ALC as selected on the radio.
# Their Hamlib backend reads only the one selected and answers EINVAL for the other,
# so a refusal means "the other meter", not "can't do that".
SHARED_TX_METER = {2029, 2043, 2047}      # Elecraft K3, K3S, K4 (same backend code)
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
# Raw command that reads the text of a second display, shown in the VFO panel. On the
# K3 / K3S, "DB;" returns whatever VFO B's display shows (its frequency, or what DISP
# selects there, such as "PA  34C"): K3S/K3/KX3 Programmer's Reference rev. F6, DB.
DISPLAY_TEXT_RAW = {2029: "DB;",       # K3
                    2043: "DB;"}       # K3S
# What that display can be set to show, by "DBnn;" (the same reference, DB SET
# format 2). K3 modes 08-11 need CONFIG:TECH MD on, so they aren't offered.
K3_DISPLAY_MODES = ((0, "Normal (VFO B frequency)"), (1, "Time"), (2, "Date"),
                    (3, "RIT/XIT offset"), (4, "Supply voltage"), (5, "Supply current"),
                    (6, "PA temperature"), (7, "Front panel temperature"))
DISPLAY_MODES = {2029: K3_DISPLAY_MODES, 2043: K3_DISPLAY_MODES}
# Raw command that reads the SWR of the latest transmission, in tenths ("SW014;" = 1.4:1).
# Hamlib's K3 backend offers no SWR level. Programmer's Reference rev. G5, SW: needs K3
# firmware 5.66. The radio keeps the last value while receiving, and that one can be junk
# from the power dropping (20.9 on a K3 into 1.0:1).
SWR_RAW = {2029: "SW;",      # K3
           2043: "SW;"}      # K3S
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
    alc: float | None = None             # ALC, 0..1, while transmitting
    swr: float | None = None             # while transmitting
    tx_meter: str = "power"              # which TX_METERS entry is being read
    max_power_w: float | None = None     # RFPOWER 1.0 in watts on this band / mode
    info: str = ""
    ant: int | None = None               # antenna port in use (1, 2 …)
    display_text: str = ""               # the radio's second display (K3: VFO B), as text
    levels: dict[str, float] = field(default_factory=dict)
    funcs: dict[str, bool] = field(default_factory=dict)


def _value(text: str, key: str) -> str | None:
    m = re.search(rf"^{re.escape(key)}:\s*(.*)$", text, re.M)
    return m.group(1).strip() if m else None


def display_text(answer: str) -> str:
    """The text in a ``DB;`` answer: 'DBPA  34C;' -> 'PA 34C'."""
    answer = answer.strip()
    if answer.startswith("DB"):
        answer = answer[2:]
    return " ".join(answer.rstrip(";").split())


def parse_swr(answer: str) -> float | None:
    """The SWR in an ``SW;`` answer: 'SW014;' -> 1.4; None if it isn't one ('?;')."""
    m = re.fullmatch(r"SW(\d{3});?", answer.strip())
    return int(m.group(1)) / 10 if m else None


def _bare_value(reply: list[str]) -> str | None:
    """get_level / get_func answer: the line between the echo and RPRT."""
    body = [ln for ln in reply[1:-1] if ln]
    return body[-1] if body else None


class RigClient(HamlibClient):
    """Asynchronous rigctld client. One command in flight at a time; the connection,
    queue and reply framing come from hamlib_client.HamlibClient."""

    capsChanged = pyqtSignal(object)        # RigCaps
    stateChanged = pyqtSignal(object)       # RigState (the same object, updated in place)
    droppedChanged = pyqtSignal(int, object)   # model number, set of refused queries

    DAEMON = "rigctld"
    # Never cut the connection while rigctld is mid-command: Hamlib 4.5's rigctld
    # can wedge for good when a client disconnects during a radio transaction.
    # After SLOW_MS we only say the radio is slow; after DEAD_MS rigctld itself
    # is assumed stuck and the connection is dropped.
    SLOW_MS = 8000
    DEAD_MS = 60000
    DEAD_HINT = "It may need restarting."
    SLOW_EVERY = 5               # slow poll once per this many fast cycles

    def __init__(self, parent=None):
        super().__init__(parent)
        self._host, self._port = "localhost", DEFAULT_RIGCTLD_PORT
        self._fails: dict[str, int] = {}
        self._dropped: set[str] = set()
        self._cycle = 0
        self._freq_known = False
        self._max_power_key: tuple | None = None
        self._level_step: dict[str, float] = {}      # learned wheel step per level
        self._nudge: tuple[str, float, int, float] | None = None
        # per level: (value the wheel asked for, value the radio settled on)
        self._wheel_pos: dict[str, tuple[float, float]] = {}
        self.caps = RigCaps()
        self.state = RigState()
        self.poll_ms = 500
        self.known_bad: dict[int, set[str]] = {}     # model number -> queries it refuses
        self.builtin_refused = KNOWN_REFUSED          # the same, known in advance
        # After ATU Tune: watch PTT closely so a short tune cycle shows up.
        self._watch_tx_until = 0.0
        self._watch_tx_seen = False
        self._meter_switched = False      # already tried the other TX meter this poll
        self._swr_raw: float | None = None       # the radio's latest answer
        self._swr_old: float | None = None       # left over from the last transmission
        self._swr_same = 0                       # polls with power that still gave that one
        self._swr_new: float | None = None       # shown once PTT is seen to be still on
        self._tx_watch = QTimer(self, interval=100, timeout=self._watch_tx)

    # ------------------------------------------------------------------ API
    @property
    def dropped(self) -> set[str]:
        """Queries the radio refused, so no longer polled (e.g. 'level:AGC')."""
        return self._dropped

    def start(self, host: str, port: int, poll_ms: int = 500) -> None:
        self.stop()
        self.poll_ms = poll_ms
        self.connect_to(host, port)

    def stop(self, wait_ms: int = 8000) -> None:
        """Disconnect, but first let a command already sent to the radio finish
        (up to ``wait_ms``): see SLOW_MS."""
        self._tx_watch.stop()
        self.close_link(wait_ms)

    @property
    def freq_known(self) -> bool:
        """False from a VFO change until the new VFO's frequency has been read: until then
        state.freq is still the other VFO's, so nothing may tune up or down from it."""
        return self._freq_known and self.state.freq is not None

    # set commands --------------------------------------------------------
    def set_freq(self, hz: int) -> None:
        hz = max(int(hz), 0)
        self._freq_known = True
        self.state.freq = hz
        self._set("freq", f"+F {hz}")
        self.stateChanged.emit(self.state)

    def set_mode(self, mode: str) -> None:
        self.state.mode = mode
        self._set("mode", f"+M {mode} -1")            # -1: keep the current passband
        self.stateChanged.emit(self.state)

    def set_vfo(self, vfo: str) -> None:
        self.state.vfo = vfo
        self._freq_known = False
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

    def can_read_swr(self) -> bool:
        return self.caps.model_number in SWR_RAW and "swr" not in self._dropped

    def vfo_op(self, op: str) -> None:
        self._freq_known = False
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

    def slide_level(self, name: str, value: float) -> None:
        """A slider on a level: go straight to ``value``. Forgets where the mouse wheel
        was, so its next notch starts from here."""
        if self._nudge and self._nudge[0] == name:
            self._nudge = None
        self._wheel_pos.pop(name, None)
        self.set_level(name, value)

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
        if done or time.monotonic() > self._watch_tx_until or not self.is_connected:
            self._tx_watch.stop()
            return
        urgent = [("ptt", "+t")]
        if self.state.ptt:
            self._watch_tx_seen = True
            if meter := self._tx_meter_query():
                self._meter_switched = False
                urgent.append(meter)
        # first in line after any set, ahead of the routine polls
        for kind, line in reversed(urgent):
            if self._inflight and self._inflight.kind == kind:
                continue
            self._read_next(kind, line)
        self.pump()

    def display_modes(self) -> tuple[tuple[int, str], ...]:
        """(number, label) for what the radio's second display can show; () if none."""
        if "display_text" in self._dropped:
            return ()
        return DISPLAY_MODES.get(self.caps.model_number, ())

    def set_display_mode(self, n: int) -> None:
        """Choose what the second display shows (K3: "DB06;" for PA temperature)."""
        raw = DISPLAY_TEXT_RAW.get(self.caps.model_number)
        if raw and any(n == m for m, _ in self.display_modes()):
            self.send_raw("display_mode", f"DB{n:02d};")
            self._queue_next("display_text", f"+\\send_raw ; {raw}")

    def send_raw(self, kind: str, text: str) -> None:
        """A raw radio command that has no reply (Elecraft SET commands).
        "send_raw 0" reads nothing back; plain "w" would wait for a CR the
        K3 never sends, and hold rigctld for a long time."""
        self._set(kind, f"+\\send_raw 0 {text}")

    def set_rit(self, hz: int) -> None:
        self.state.rit = hz
        self._set("rit", f"+J {hz}")
        self.stateChanged.emit(self.state)

    def set_xit(self, hz: int) -> None:
        self.state.xit = hz
        self._set("xit", f"+Z {hz}")
        self.stateChanged.emit(self.state)

    # ------------------------------------------------------------ internals
    def _set(self, kind: str, line: str) -> None:
        """Queue a set ahead of the polls, replacing an unsent one of the same kind."""
        self.enqueue_set(kind, line)
        self.pump()

    def _read_next(self, kind: str, line: str) -> None:
        """A read straight after the queued sets, replacing a waiting read of its kind."""
        self._queue = deque(c for c in self._queue if c.kind != kind or c.is_set)
        sets = sum(1 for c in self._queue if c.is_set)
        self._queue.insert(sets, Command(kind, line))

    def _queue_next(self, kind: str, line: str) -> None:
        """A read to send straight after the queued sets (reading back a change)."""
        self._read_next(kind, line)
        self.pump()

    def _queue_once(self, kind: str, line: str) -> None:
        if kind not in self._dropped:
            self.enqueue(kind, line)

    def on_link_up(self) -> None:
        self._fails.clear()
        self._dropped.clear()
        self._cycle = 0
        self._freq_known = False
        self._max_power_key = None
        self._swr_raw = self._swr_old = self._swr_new = None
        self._swr_same = 0
        self._level_step.clear()
        self._wheel_pos.clear()
        self._nudge = None
        self.caps = RigCaps()
        self.state = RigState()
        self.statusMessage.emit("")       # the status bar's connection label says the rest
        self.enqueue("dump_state", "+\\dump_state")
        self.enqueue("dump_caps", "+\\dump_caps")
        self.enqueue("info", "+\\get_info")

    def on_link_down(self) -> None:
        self._tx_watch.stop()
        self._queue.clear()

    def queue_poll(self) -> None:
        if any(not c.is_set for c in self._queue):
            # the last cycle hasn't finished: never pile polls up behind a slow radio
            self.pump()
            return
        if self._cycle > 0 and any(k.startswith("dump") for k, *_ in
                                   [*self._queue, *([self._inflight] if self._inflight else [])]):
            # still waiting for the capability dumps: don't flood the queue
            self.pump()
            return
        c = self.caps
        self._queue_once("freq", "+f")
        self._queue_once("mode", "+m")
        self._queue_once("ptt", "+t")
        if self.state.ptt and (meter := self._tx_meter_query()):
            self._meter_switched = False
            self._queue_once(*meter)
        elif "STRENGTH" in c.get_levels or not c.get_levels:
            self._queue_once("level:STRENGTH", "+l STRENGTH")
        # SWR: while transmitting, plus once on connecting to learn what is left over
        # from before (and whether the firmware knows the command)
        if self.can_read_swr() and (self.state.ptt or self._swr_raw is None):
            self._queue_once("swr", self._swr_line())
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
            if raw := DISPLAY_TEXT_RAW.get(c.model_number):
                # ";" ends the answer: Elecraft replies have no newline
                self._queue_once("display_text", f"+\\send_raw ; {raw}")
            self._queue_max_power()
        self._cycle += 1
        self.pump()

    def _swr_line(self) -> str:
        return f"+\\send_raw ; {SWR_RAW[self.caps.model_number]}"

    def _apply_swr(self, val: float | None) -> None:
        s = self.state
        if val is None:                   # "?;": unknown command, or the radio is busy
            if self._swr_raw is None:
                self._fails["swr"] = self._fails.get("swr", 0) + 1
                if self._fails["swr"] >= 3:
                    self._drop("swr")
            return
        self._fails.pop("swr", None)
        self._swr_raw = val
        if not s.ptt:
            self._swr_old = val
            return
        # The radio updates the value only once there is power: take an unchanged one
        # for real only after a few polls with the transmit meter up.
        if val == self._swr_old:
            self._swr_same += bool(s.power_w or s.alc)
            if self._swr_same < 3:
                return
        self._swr_old = None
        # Read as the radio unkeys, it can be junk: wait for the next PTT answer.
        self._swr_new = val

    def _shared_tx_meter(self) -> bool:
        return (self.caps.model_number in SHARED_TX_METER
                and set(TX_METERS.values()) <= self.caps.get_levels)

    def _tx_meter_query(self) -> tuple[str, str] | None:
        """(kind, command) that reads the transmit meter; None if the radio has none."""
        name = TX_METERS[self.state.tx_meter]
        if name not in self.caps.get_levels or f"level:{name}" in self._dropped:
            return None
        return f"level:{name}", f"+l {name}"

    def _try_other_tx_meter(self, kind: str) -> None:
        """The radio refused this TX meter: read the other one, at most once per poll."""
        s = self.state
        if self._meter_switched or not s.ptt or kind != f"level:{TX_METERS[s.tx_meter]}":
            return
        self._meter_switched = True
        s.tx_meter = "alc" if s.tx_meter == "power" else "power"
        s.power_w = s.alc = None
        self._queue_next(*self._tx_meter_query())
        self.stateChanged.emit(s)

    def _queue_max_power(self) -> None:
        """Full-scale watts (RFPOWER = 1.0) for this band and mode, for the power bar."""
        s = self.state
        if s.freq is None or not s.mode:
            return
        key = (s.freq // 1_000_000, s.mode)
        if key != self._max_power_key:
            self._max_power_key = key
            self._queue_once("max_power", f"+\\power2mW 1.0 {s.freq} {s.mode}")

    def on_reply(self, cmd: Command, reply: list[str], code: int, seq: int, took: float) -> None:
        kind, line, is_set = cmd
        if took > self.SLOW_MS / 1000:
            self.statusMessage.emit("")   # clear "Waiting for the radio …"
        if code != 0:
            self._on_failure(kind, line, is_set, code)
        elif kind in ("freq", "mode") and not is_set and self._vfo_changed_since(seq):
            self._queue_once(kind, line)          # the other VFO's: ask again
        elif not is_set and not self.is_stale(kind, seq):
            self._apply(kind, reply)
            if kind == "freq":
                self._freq_known = True
            if took > SLOW_QUERY_S and kind.startswith(OPTIONAL_PREFIXES):
                self._drop(kind)
        elif is_set and kind.startswith("op:"):
            self._queue_once("freq", "+f")

    def _vfo_changed_since(self, seq: int) -> bool:
        kinds = {"vfo", *(k for k in self._last_set_seq if k.startswith("op:")),
                 *(c.kind for c in self._queue if c.is_set and c.kind.startswith("op:"))}
        return any(self.is_stale(k, seq) for k in kinds)

    def _on_failure(self, kind: str, line: str, is_set: bool, code: int) -> None:
        if is_set:
            self.errorOccurred.emit(f"The radio refused '{line.lstrip('+')}' (Hamlib error {code})")
            # read the real value back
            self._cycle = 0
            return
        if kind in TX_METER_KINDS and self._shared_tx_meter():
            if code == -1:                # EINVAL; anything else is a passing glitch
                self._try_other_tx_meter(kind)
        elif kind.startswith(OPTIONAL_PREFIXES) and code in UNSUPPORTED:
            self._drop(kind)
        elif code in UNSUPPORTED or kind.startswith("dump"):
            # core queries (frequency, mode …): only give up after repeated failures
            self._fails[kind] = self._fails.get(kind, 0) + 1
            if self._fails[kind] >= 3 and kind not in ("freq", "mode"):
                self._drop(kind)

    def _drop(self, kind: str) -> None:
        """Stop polling a query, and remember it for this radio model."""
        if kind in self._dropped or (kind in TX_METER_KINDS and self._shared_tx_meter()):
            return
        self._dropped.add(kind)
        if kind == "display_text":
            self.state.display_text = ""
        elif kind.startswith("func:"):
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
            if model in SHARED_TX_METER and self.known_bad.get(model, set()) & TX_METER_KINDS:
                # saved by versions before 0.0.17, which took "other meter" for "can't"
                self.known_bad[model] -= TX_METER_KINDS
                self.droppedChanged.emit(model, set(self.known_bad[model]))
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
            if s.ptt:
                if self._swr_new is not None:
                    s.swr = self._swr_new
            else:
                s.swr = None
            self._swr_new = None
            if s.ptt != was:
                self._swr_same = 0
                s.power_w = None
                s.alc = None
                s.strength = None
                if was and self.can_read_swr():
                    self._queue_next("swr", self._swr_line())     # what is left over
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
        elif kind == "display_text":
            s.display_text = display_text(_value(text, "Send raw answer") or "")
        elif kind == "swr":
            self._apply_swr(parse_swr(_value(text, "Send raw answer") or ""))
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
            elif name == "ALC":
                s.alc = val
            else:
                s.levels[name] = val
                if self._nudge and self._nudge[0] == name:
                    self._nudge_result(name, val)
        elif kind.startswith("func:"):
            v = _bare_value(reply)
            if v is not None and v.strip() in ("0", "1"):
                s.funcs[kind[5:]] = v.strip() == "1"
        self.stateChanged.emit(s)

    def on_slow(self, cmd: Command) -> None:
        self.statusMessage.emit(f"Waiting for the radio (rigctld still working on '{cmd.kind}') …")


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
