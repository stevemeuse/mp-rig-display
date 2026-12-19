"""RigClient against a fake rigctld that behaves like the Hamlib 4.5 K3 backend:
APF takes 6 s and fails with ETIMEOUT, NB and AGC fail with EPROTO.
The client must never disconnect mid-command, and must stop asking."""

import socketserver
import threading
import time
import unittest

from PyQt6.QtCore import QEventLoop, QTimer

from rig_display.hamlib import RigClient
from tests import APP

CAPS = """Caps dump for model: 2029
Model name:\tK3
Mfg name:\tElecraft
Get functions: NB VOX APF LOCK RIT XIT
Set functions: NB VOX APF LOCK RIT XIT
Get level: AF(0..0/0) AGC(0..0/0) SQL(0..0/0) MICGAIN(0..0/0) STRENGTH(0..0/0)
Set level: AF(0..0/0) AGC(0..0/0) SQL(0..0/0) MICGAIN(0..0/0)
Mode list: USB LSB CW PKTUSB
VFO list: VFOA VFOB
Extra levels:
\trx_ant
\t\tType: CHECKBUTTON
\t\tLabel: RX ANT
Can get Ant:\tY
Can set Ant:\tY
\t\tAntenna list: ANT1 ANT2
"""
STATE = "1\n2029\n0\n500000.0 30000000.0 0 -1 -1 0x3 0x3\n0 0 0 0 0 0 0\n0 0 0 0 0 0 0\n"


class FakeRigctld(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, apf_delay: float):
        self.apf_delay = apf_delay
        self.log: list[str] = []
        self.connections = 0
        # levels kept in the radio's own steps, truncated like Hamlib 4.5's K3 backend
        self.steps = {"SQL": 29, "MICGAIN": 60, "rx_ant": 1}
        self.units = {"SQL": 0, "MICGAIN": 20, "rx_ant": 0}
        self.dropped_mid_command = 0
        self.ant = 1
        self.vfo_b_text = "PA  34C"        # what the K3's VFO B display shows
        super().__init__(("127.0.0.1", 0), Handler)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        srv: FakeRigctld = self.server
        srv.connections += 1
        for raw in self.rfile:
            cmd = raw.decode().strip()
            srv.log.append(cmd)
            if cmd == "+u APF":
                time.sleep(srv.apf_delay)
                reply = "get_func: APF\nRPRT -5\n"
            elif cmd in ("+u NB", "+l AGC"):
                reply = f"{cmd[1:]}\nRPRT -8\n"
            elif cmd == "+y 0":
                reply = (f"get_ant: 0\nAntCurr: ANT{srv.ant} \nOption: 0\n"
                         "AntTx: ANT_UNKNOWN \nAntRx: ANT_UNKNOWN \nRPRT 0\n")
            elif cmd.startswith("+Y "):
                srv.ant = int(cmd.split()[1])
                reply = f"set_ant: {srv.ant} 0\nRPRT 0\n"
            elif cmd == "+\\send_raw ; DB;":
                reply = f"send_raw: ; DB;\nSend raw answer: DB{srv.vfo_b_text};\nRPRT 0\n"
            elif cmd.startswith("+\\send_raw 0 DB") and cmd.endswith(";"):
                srv.vfo_b_text = {"04": "13.4 V  ", "06": "PA  34C"}.get(cmd[-3:-1], "?")
                reply = f"send_raw: 0 {cmd.split()[-1]}\nSend raw answer:\nRPRT 0\n"
            elif cmd == "+f":
                reply = "get_freq:\nFrequency: 50323000\nRPRT 0\n"
            elif cmd == "+m":
                reply = "get_mode:\nMode: PKTUSB\nPassband: 4000\nRPRT 0\n"
            elif cmd == "+\\dump_caps":
                reply = "dump_caps:\n" + CAPS + "RPRT 0\n"
            elif cmd == "+\\dump_state":
                reply = "dump_state:\n" + STATE + "RPRT 0\n"
            elif cmd.startswith("+L ") and cmd.split()[1] in srv.steps:
                _, name, value = cmd.split()
                srv.units[name] = int(float(value) * srv.steps[name])      # truncates
                reply = f"set_level: {name} {value}\nRPRT 0\n"
            elif cmd.startswith("+l ") and cmd.split()[1] in srv.steps:
                name = cmd.split()[1]
                reply = f"get_level: {name}\n{srv.units[name] / srv.steps[name]:.6f}\nRPRT 0\n"
            elif cmd.startswith(("+l ", "+u ")):
                reply = f"{cmd[1:]}\n0\nRPRT 0\n"
            else:
                reply = f"{cmd[1:]}:\nRPRT 0\n"
            try:
                self.wfile.write(reply.encode())
            except OSError:
                srv.dropped_mid_command += 1
                return


def run_for(seconds: float) -> None:
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


class ClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = APP

    def _serve(self, apf_delay):
        srv = FakeRigctld(apf_delay)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv

    def test_slow_failing_queries_are_dropped_without_disconnecting(self):
        srv = self._serve(apf_delay=6.0)        # longer than the old 5 s command timeout
        rig = RigClient()
        rig.builtin_refused = {}                # learn them the hard way
        rig.SLOW_EVERY = 1
        remembered = {}
        rig.droppedChanged.connect(lambda m, k: remembered.update({m: set(k)}))
        rig.start("127.0.0.1", srv.server_address[1], poll_ms=100)
        run_for(9)
        self.assertEqual(srv.connections, 1, "client reconnected")
        self.assertEqual(rig.state.freq, 50_323_000)
        self.assertEqual(srv.log.count("+u APF"), 1)
        self.assertEqual(srv.log.count("+u NB"), 1)
        self.assertEqual(srv.log.count("+l AGC"), 1)
        self.assertEqual(remembered[2029], {"func:APF", "func:NB", "level:AGC"})
        rig.stop()

    def test_remembered_refusals_are_never_asked(self):
        srv = self._serve(apf_delay=6.0)
        rig = RigClient()
        rig.SLOW_EVERY = 1
        rig.known_bad = {2029: {"func:APF", "func:NB", "level:AGC"}}
        rig.start("127.0.0.1", srv.server_address[1], poll_ms=100)
        run_for(2)
        self.assertNotIn("+u APF", srv.log)
        self.assertNotIn("+u NB", srv.log)
        self.assertIn("+u VOX", srv.log)
        rig.stop()

    def test_a_fresh_k3_client_never_asks_what_the_k3_refuses(self):
        # a second computer with no saved settings: asking APF there froze rigctld
        srv = self._serve(apf_delay=6.0)
        rig = RigClient()
        rig.SLOW_EVERY = 1
        rig.start("127.0.0.1", srv.server_address[1], poll_ms=100)
        run_for(2)
        for q in ("+u APF", "+u NB", "+l AGC"):
            self.assertNotIn(q, srv.log)
        self.assertIn("+u VOX", srv.log)
        rig.stop()

    def test_wheel_moves_coarse_levels_and_lands_exactly(self):
        srv = self._serve(apf_delay=0.0)
        rig = RigClient()
        rig.known_bad = {2029: {"func:APF", "func:NB", "level:AGC"}}
        rig.SLOW_EVERY = 1
        rig.start("127.0.0.1", srv.server_address[1], poll_ms=100)
        run_for(1.5)
        self.assertEqual(rig.state.levels["SQL"], 0.0)
        rig.nudge_level("SQL", +1)          # 1 % rounds back to 0: must retry bigger
        run_for(1.0)
        self.assertEqual(srv.units["SQL"], 1)
        self.assertGreater(rig._level_step["SQL"], 0.01)
        sets = sum(1 for c in srv.log if c.startswith("+L SQL"))
        rig.nudge_level("SQL", +1)          # learned step: one set does it
        run_for(1.0)
        self.assertEqual(srv.units["SQL"], 2)
        self.assertEqual(sum(1 for c in srv.log if c.startswith("+L SQL")) - sets, 1)
        rig.nudge_level("SQL", -1)
        run_for(1.0)
        self.assertEqual(srv.units["SQL"], 1)
        # setting 20/60 exactly must not truncate to 19/60
        rig.set_level("MICGAIN", 20 / 60)
        run_for(0.5)
        self.assertEqual(srv.units["MICGAIN"], 20)
        rig.stop()

    def test_antenna_is_read_and_switched(self):
        srv = self._serve(apf_delay=0.0)
        rig = RigClient()
        rig.SLOW_EVERY = 1
        rig.start("127.0.0.1", srv.server_address[1], poll_ms=100)
        run_for(1.0)
        self.assertEqual(rig.caps.antennas, [1, 2])
        self.assertEqual(rig.state.ant, 1)
        rig.set_ant(2)
        run_for(0.5)
        self.assertEqual(srv.ant, 2)
        self.assertIn("+Y 2 0", srv.log)
        self.assertEqual(rig.state.ant, 2)
        self.assertEqual(rig.state.levels["rx_ant"], 0)
        rig.set_level("rx_ant", 1)
        run_for(0.5)
        self.assertIn("+L rx_ant 1", srv.log)
        self.assertEqual(srv.units["rx_ant"], 1)
        rig.stop()

    def test_k3_vfo_b_display_text_is_read(self):
        srv = self._serve(apf_delay=0.0)
        rig = RigClient()
        rig.SLOW_EVERY = 1
        rig.start("127.0.0.1", srv.server_address[1], poll_ms=100)
        run_for(1.0)
        self.assertEqual(rig.state.display_text, "PA 34C")
        srv.vfo_b_text = "50.313.00"
        run_for(0.5)
        self.assertEqual(rig.state.display_text, "50.313.00")
        self.assertEqual(dict(rig.display_modes())[6], "PA temperature")
        rig.set_display_mode(4)              # supply voltage: read back straight away
        run_for(0.3)
        self.assertIn("+\\send_raw 0 DB04;", srv.log)
        self.assertEqual(rig.state.display_text, "13.4 V")
        rig.set_display_mode(99)             # not a K3 mode: nothing sent
        run_for(0.3)
        self.assertNotIn("+\\send_raw 0 DB99;", srv.log)
        rig.stop()

    def test_stop_waits_for_the_command_in_flight(self):
        srv = self._serve(apf_delay=1.5)
        rig = RigClient()
        rig.builtin_refused = {}                # it needs the slow APF read sent
        rig.SLOW_EVERY = 1
        rig.start("127.0.0.1", srv.server_address[1], poll_ms=100)
        deadline = time.monotonic() + 5
        while (not rig._inflight or rig._inflight[0] != "func:APF") and time.monotonic() < deadline:
            run_for(0.02)
        self.assertEqual(rig._inflight[0], "func:APF")
        rig.stop()
        time.sleep(0.3)
        self.assertEqual(srv.dropped_mid_command, 0)
        self.assertIsNone(rig._inflight)


if __name__ == "__main__":
    unittest.main()
