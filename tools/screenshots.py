#!/usr/bin/env python3
"""Make the README screenshots (images/) in the Dark theme, offscreen: nothing opens on
the desktop. The window talks to a small demo rigctld in this script that answers like
Hamlib 4.5's Elecraft K3 backend, on a free port, so a real rigctld is left alone.

    python3 tools/screenshots.py [OUTDIR]       # default: images/  (also: make screenshots)
"""

import os
import socketserver
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="mp-shots-")   # not the real settings
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QEventLoop, QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from rig_display.app import APP_NAME, MainWindow  # noqa: E402
from rig_display.settings import Settings  # noqa: E402
from rig_display.theme import ThemeManager  # noqa: E402

LEVEL_NAMES = ("PREAMP(0..0/0) ATT(0..0/0) AF(0..0/0) RF(0..0/0) SQL(0..0/0) RFPOWER(0..0/0) "
               "MICGAIN(0..0/0) KEYSPD(8..50/1) NR(0..0/0) COMP(0..0/0) AGC(0..0/0)")
CAPS = f"""Caps dump for model:\t2029
Model name:\tK3
Mfg name:\tElecraft
Get functions: NB VOX APF LOCK RIT XIT DUAL_WATCH DIVERSITY SEND_MORSE
Set functions: NB VOX APF LOCK RIT XIT DUAL_WATCH DIVERSITY SEND_MORSE
Get level: {LEVEL_NAMES} STRENGTH(0..0/0) RFPOWER_METER_WATTS(0..0/0)
Set level: {LEVEL_NAMES}
Mode list: AM CW USB LSB RTTY FM CWR RTTYR PKTLSB PKTUSB
VFO list: VFOA VFOB
VFO Ops: UP DOWN
Preamp: 10dB
Attenuator: 10dB
Extra levels:
\tifctr
\t\tType: NUMERIC
\t\tLabel: IF freq
\trx_ant
\t\tType: CHECKBUTTON
\t\tLabel: RX ANT
Can get Ant:\tY
Can set Ant:\tY
TX ranges #1 for ITU1:
\t1800000 Hz - 54000000 Hz
\t\tAntenna list: ANT1 ANT2"""
STATE = ("1\n2029\n2\n500000.0 54000000.0 0 -1 -1 0x3 0x3\n0 0 0 0 0 0 0\n"
         "1800000.0 54000000.0 0 -1 -1 0x3 0x3\n0 0 0 0 0 0 0")
LEVELS = {"PREAMP": 10, "ATT": 0, "AF": 0.25, "RF": 1.0, "SQL": 0.0, "RFPOWER": 0.64, "MICGAIN": 0.33,
          "KEYSPD": 22, "NR": 0.43, "COMP": 0.40, "STRENGTH": -12, "rx_ant": 0}     # STRENGTH -12 = S7
FUNCS = {"VOX": 0, "LOCK": 0, "RIT": 0, "XIT": 0}
REPLIES = {
    "+f": "get_freq:\nFrequency: 14225000",
    "+m": "get_mode:\nMode: USB\nPassband: 2700",
    "+t": "get_ptt:\nPTT: 0",
    "+v": "get_vfo:\nVFO: VFOA",
    "+s": "get_split_vfo:\nSplit: 0\nTX VFO: VFOA",
    "+j": "get_rit:\nRIT: 0",
    "+z": "get_xit:\nXIT: 0",
    "+y 0": "get_ant: 0\nAntCurr: ANT1 \nOption: 0\nAntTx: ANT_UNKNOWN \nAntRx: ANT_UNKNOWN ",
    "+\\dump_caps": "dump_caps:\n" + CAPS,
    "+\\dump_state": "dump_state:\n" + STATE,
    "+\\send_raw ; SW;": "send_raw: ; SW;\nSend raw answer: SW012;",
    "+\\get_info": "get_info:\nInfo: None",
}


class DemoK3(socketserver.StreamRequestHandler):
    """Hamlib's extended protocol: every reply ends with RPRT; -11 = not available."""

    def handle(self):
        for raw in self.rfile:
            cmd = raw.decode().strip()
            name = cmd.split()[1] if len(cmd.split()) > 1 else ""
            if cmd in REPLIES:
                reply, code = REPLIES[cmd], 0
            elif cmd.startswith("+\\power2mW"):
                reply, code = "power2mW:\nPower mW: 100000", 0
            elif cmd.startswith("+l ") and name in LEVELS:
                reply, code = f"get_level: {name}\n{LEVELS[name]}", 0
            elif cmd.startswith("+u ") and name in FUNCS:
                reply, code = f"get_func: {name}\n{FUNCS[name]}", 0
            elif cmd.startswith(("+l ", "+u ")):
                reply, code = cmd[1:], -11
            else:
                reply, code = f"{cmd[1:]}:", 0
            self.wfile.write(f"{reply}\nRPRT {code}\n".encode())


def run(seconds: float) -> None:
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "images"
    out.mkdir(parents=True, exist_ok=True)
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), DemoK3)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        app = QApplication(sys.argv)
        app.setApplicationDisplayName(APP_NAME)
        theme = ThemeManager(app)
        theme.set_mode("dark")
        s = Settings(theme="dark", host="localhost", port=server.server_address[1])
        w = MainWindow(s, theme)
        w.show()
        w.resize(1000, 470)
        w.start()
        run(4)
        for layout, name in (("full", "full.png"), ("compact", "compact.png"), ("minimal", "minimal.png")):
            w.set_layout(layout)
            if layout == "full":
                w.resize(1000, 470)
            run(1.0)
            w.grab().save(str(out / name))
            print(f"{out / name}  {w.width()}x{w.height()}")
        w.rig.stop(0)
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
