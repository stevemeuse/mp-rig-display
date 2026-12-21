# Vendored from mp-common 0.5.0 (sha256 9ef311aec30bc3b3): edit it there, then run `make sync-common`.
"""The part of a Hamlib daemon client (rigctld, rotctld, ampctld) that every MP program
needs: connecting and reconnecting, a command queue with one command in flight, and
reply framing.

Commands use Hamlib's extended response protocol (a ``+`` before the command), so every
reply ends with an ``RPRT n`` line and framing is trivial.

A subclass supplies what to ask and what the answers mean:

* ``on_link_up()``: queue what to read first (e.g. ``\\dump_caps``); polling starts after it
* ``queue_poll()``: called every ``poll_ms`` while connected; queue the regular reads
* ``on_reply(cmd, reply, code, seq, took)``: one finished command; ``reply`` is its lines,
  ending with the RPRT line, and ``code`` that line's number (0 = success)
* ``on_link_down()``: the connection went (before any reconnect)

and calls ``connect_to(host, port)`` and ``close_link()``. Queue commands with
``enqueue()`` / ``enqueue_set()`` and send with ``pump()``.

A set command (``is_set``) jumps ahead of the reads waiting in the queue and replaces an
unsent set of the same kind, so a spinning wheel or rapid clicks don't pile up. A read
answered after a newer set of the same kind was sent is *stale* (``is_stale``): the
subclass should ignore it, so the display doesn't flick back to the old value.

Timeouts: after ``SLOW_MS`` (0 = never) ``on_slow`` is called, the command still running;
after ``DEAD_MS`` the daemon is taken to be stuck, the connection is dropped and remade.
Hamlib 4.5's rigctld can wedge for good if a client disconnects mid-command, so a rig
client wants a long ``DEAD_MS`` and a ``SLOW_MS`` note instead.
"""

from __future__ import annotations

import time
from collections import deque
from typing import NamedTuple

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtNetwork import QAbstractSocket, QTcpSocket


class Command(NamedTuple):
    kind: str          # what it is, e.g. "freq" or "level:AF"; a set replaces an unsent one of its kind
    line: str          # the protocol line, without the newline: "+F 14074000"
    is_set: bool = False


class HamlibClient(QObject):
    connectedChanged = pyqtSignal(bool)
    statusMessage = pyqtSignal(str)        # notes for the status bar; "" clears them
    errorOccurred = pyqtSignal(str)

    DAEMON = "rigctld"           # named in messages
    RECONNECT_MS = 3000
    SLOW_MS = 0                  # 0: no "still waiting" note
    DEAD_MS = 6000
    DEAD_HINT = ""               # a sentence added to the "hasn't answered" message

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sock = QTcpSocket(self)
        self._sock.connected.connect(self._on_connected)
        self._sock.disconnected.connect(self._on_disconnected)
        self._sock.readyRead.connect(self._on_ready_read)
        self._sock.errorOccurred.connect(self._on_socket_error)
        self._host, self._port = "localhost", 0
        self._want = False
        self._connected = False
        self._queue: deque[Command] = deque()
        self._inflight: Command | None = None
        self._inflight_seq = 0
        self._seq = 0
        self._last_set_seq: dict[str, int] = {}
        self._buf = b""
        self._reply: list[str] = []
        self._sent_at = 0.0
        self.poll_ms = 1000
        self._poll = QTimer(self, timeout=self.queue_poll)
        self._cmd_timer = QTimer(self, singleShot=True, timeout=self._on_cmd_slow)
        self._dead_timer = QTimer(self, singleShot=True, timeout=self._on_cmd_dead)
        self._reconnect = QTimer(self, singleShot=True, timeout=self._try_connect)

    # ---- for the subclass to override -------------------------------------------------
    def on_connecting(self) -> None:
        """About to try to connect (and again on every retry)."""

    def on_link_up(self) -> None:
        """Connected (connectedChanged comes next): reset per-connection state and queue
        the first reads. Polling starts straight after."""

    def on_link_down(self) -> None:
        """The connection went: timers are stopped and nothing is in flight."""

    def queue_poll(self) -> None:
        """Every poll_ms while connected: queue the regular reads, then pump()."""
        self.pump()

    def on_reply(self, cmd: Command, reply: list[str], code: int, seq: int, took: float) -> None:
        """A command finished. ``took`` is in seconds."""

    def on_slow(self, cmd: Command) -> None:
        """SLOW_MS passed without an answer; it may still come."""

    # ---- state ------------------------------------------------------------------------
    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def address(self) -> str:
        return f"{self._host}:{self._port}"

    # ---- connecting -------------------------------------------------------------------
    def connect_to(self, host: str, port: int, delay_ms: int = 0) -> None:
        """Connect, and keep reconnecting until close_link(). ``delay_ms`` gives a daemon
        that was just started time to open its port."""
        self._host, self._port = host, port
        self._want = True
        if delay_ms:
            self._reconnect.start(delay_ms)
        else:
            self._try_connect()

    def close_link(self, wait_ms: int = 0) -> None:
        """Stop, and drop the connection. With ``wait_ms``, first let a command already
        sent finish (up to that long) rather than cut the daemon off mid-command."""
        self._want = False
        self._poll.stop()
        self._reconnect.stop()
        self._queue.clear()
        connected = QAbstractSocket.SocketState.ConnectedState
        if wait_ms and self._inflight and self._sock.state() == connected:
            deadline = time.monotonic() + wait_ms / 1000
            while self._inflight and time.monotonic() < deadline:
                if self._sock.waitForReadyRead(200):
                    self._on_ready_read()
        self._cmd_timer.stop()
        self._dead_timer.stop()
        self._inflight = None
        if self._sock.state() == connected:
            self._sock.disconnectFromHost()
            if self._sock.state() != QAbstractSocket.SocketState.UnconnectedState:
                self._sock.waitForDisconnected(500)
        if self._sock.state() != QAbstractSocket.SocketState.UnconnectedState:
            self._sock.abort()
        self._set_connected(False)

    def _try_connect(self) -> None:
        if not self._want or self._sock.state() != QAbstractSocket.SocketState.UnconnectedState:
            return
        self.on_connecting()
        self._sock.connectToHost(self._host, self._port)

    def _set_connected(self, value: bool) -> None:
        if value != self._connected:
            self._connected = value
            self.connectedChanged.emit(value)

    def _on_connected(self) -> None:
        self._buf, self._reply, self._inflight = b"", [], None
        self._last_set_seq.clear()
        self.on_link_up()                  # first, so connectedChanged sees fresh state
        self._set_connected(True)
        self.queue_poll()
        self._poll.start(self.poll_ms)

    def _on_disconnected(self) -> None:
        self._poll.stop()
        self._cmd_timer.stop()
        self._dead_timer.stop()
        self._inflight = None
        self._set_connected(False)
        self.on_link_down()
        if self._want:
            self.statusMessage.emit(f"Lost connection to {self.DAEMON}; retrying …")
            self._reconnect.start(self.RECONNECT_MS)

    def _on_socket_error(self, _err) -> None:
        if self._want and not self._connected:
            self.statusMessage.emit(f"{self.DAEMON} not reachable at {self.address} "
                                    f"({self._sock.errorString()}); retrying …")
            self._sock.abort()
            self._reconnect.start(self.RECONNECT_MS)

    # ---- the queue --------------------------------------------------------------------
    def enqueue(self, kind: str, line: str) -> None:
        """A read at the back of the queue, unless one of its kind is already waiting
        or in flight."""
        if any(c.kind == kind and not c.is_set for c in self._queue):
            return
        if self._inflight and self._inflight.kind == kind and not self._inflight.is_set:
            return
        self._queue.append(Command(kind, line))

    def enqueue_set(self, kind: str, line: str, first: bool = False) -> None:
        """A set ahead of the waiting reads (after other sets; before them with ``first``),
        replacing an unsent set of the same kind. Call pump() to send."""
        self._queue = deque(c for c in self._queue if not (c.is_set and c.kind == kind))
        at = 0 if first else sum(1 for c in self._queue if c.is_set)
        self._queue.insert(at, Command(kind, line, True))

    def cancel(self, kind: str) -> None:
        """Take every unsent command of this kind out of the queue."""
        self._queue = deque(c for c in self._queue if c.kind != kind)

    def is_stale(self, kind: str, seq: int) -> bool:
        """A read answer that a newer (or still queued) set of the same kind has overtaken."""
        if any(c.is_set and c.kind == kind for c in self._queue):
            return True
        return self._last_set_seq.get(kind, 0) > seq

    def pump(self) -> None:
        """Send the next command, if connected and nothing is in flight."""
        if not self._connected or self._inflight or not self._queue:
            return
        self._inflight = self._queue.popleft()
        self._seq += 1
        self._inflight_seq = self._seq
        if self._inflight.is_set:
            self._last_set_seq[self._inflight.kind] = self._seq
        self._reply = []
        self._sent_at = time.monotonic()
        self._sock.write((self._inflight.line + "\n").encode())
        if self.SLOW_MS:
            self._cmd_timer.start(self.SLOW_MS)
        self._dead_timer.start(self.DEAD_MS)

    # ---- replies ----------------------------------------------------------------------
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

    def _finish_reply(self) -> None:
        self._cmd_timer.stop()
        self._dead_timer.stop()
        took = time.monotonic() - self._sent_at
        cmd, seq = self._inflight, self._inflight_seq
        reply, self._reply, self._inflight = self._reply, [], None
        if cmd is not None:
            try:
                code = int(reply[-1].split()[1])
            except (IndexError, ValueError):
                code = 0
            self.on_reply(cmd, reply, code, seq, took)
        self.pump()

    def _on_cmd_slow(self) -> None:
        if self._inflight:
            self.on_slow(self._inflight)

    def _on_cmd_dead(self) -> None:
        kind = self._inflight.kind if self._inflight else "?"
        hint = f" {self.DEAD_HINT}" if self.DEAD_HINT else ""
        self.errorOccurred.emit(f"{self.DAEMON} hasn't answered '{kind}' in "
                                f"{self.DEAD_MS / 1000:g} s.{hint} Reconnecting …")
        self._cmd_timer.stop()
        self._inflight = None
        self._sock.abort()
        self._on_disconnected()
