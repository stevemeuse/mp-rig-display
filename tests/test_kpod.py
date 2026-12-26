"""Elecraft K-Pod: the protocol against a pretend one on a socket pair, and what the
main window does with its knob, rocker and buttons."""

import os
import socket
import struct
import sys
import tempfile
import time
import unittest
from collections import deque
from pathlib import Path

from PyQt6.QtCore import QSocketNotifier

from rig_display import kpod
from rig_display.app import MainWindow, kpod_actions
from rig_display.hamlib import Command, RigCaps
from rig_display.kpod import ROCKER_CENTER, ROCKER_LEFT, ROCKER_RIGHT, KPod, decode
from rig_display.settings import KPOD_HOLD, KPOD_TAP, Settings
from rig_display.setup_dialog import SetupDialog
from tests import APP


def wait_for(cond, seconds=3.0):
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        APP.processEvents()
        time.sleep(0.002)
    return cond()


def news(ticks=0, button=0, hold=False, rocker=ROCKER_LEFT) -> bytes:
    return struct.pack("<BhB4x", ord("u"), ticks, button | hold << 4 | rocker << 5)


class FakeKPod:
    """Answers each command with the next queued report, or all zeros if there's none."""

    def __init__(self):
        self.host, self.dev = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.host.setblocking(False)
        self.events: deque[bytes] = deque()
        self.commands: list[bytes] = []
        self.mute = False
        self.notifier = QSocketNotifier(self.dev.fileno(), QSocketNotifier.Type.Read)
        self.notifier.activated.connect(self._answer)

    def _answer(self):
        cmd = self.dev.recv(64)
        if cmd:
            self.commands.append(cmd)
            if not self.mute:
                self.dev.send(self.events.popleft() if self.events else bytes(8))

    def open(self, _path):
        return os.dup(self.host.fileno())

    def unplug(self):
        self.notifier.setEnabled(False)
        self.dev.close()
        self.host.close()


class DecodeTests(unittest.TestCase):
    def test_reports_captured_from_a_real_kpod(self):
        for raw, want in (("75 01 00 40 00 00 00 00", (True, 1, 0, False, ROCKER_LEFT)),
                          ("75 f0 ff 40 00 00 00 00", (True, -16, 0, False, ROCKER_LEFT)),
                          ("75 00 00 48 00 00 00 00", (True, 0, 8, False, ROCKER_LEFT)),
                          ("75 ff ff 20 00 00 00 00", (True, -1, 0, False, ROCKER_RIGHT)),
                          ("75 00 00 00 00 00 00 00", (True, 0, 0, False, ROCKER_CENTER))):
            self.assertEqual(decode(bytes.fromhex(raw)), want)
        self.assertFalse(decode(bytes(8)).news)

    def test_hold_bit(self):             # from the specification
        self.assertEqual(decode(bytes([0x75, 0, 0, 0x13, 0, 0, 0, 0])), (True, 0, 3, True, 0))

    def test_find_device(self):
        with tempfile.TemporaryDirectory() as d:
            for name, ids in (("hidraw2", "0003:00000FD9:00000060"), ("hidraw13", "0003:000004D8:0000F12D")):
                (Path(d) / name / "device").mkdir(parents=True)
                (Path(d) / name / "device" / "uevent").write_text(f"DRIVER=x\nHID_ID={ids}\n")
            self.assertEqual(kpod.find_device(d), "/dev/hidraw13")
        self.assertIsNone(kpod.find_device("/nonexistent"))


@unittest.skipUnless(sys.platform.startswith("linux"), "the K-Pod is Linux only")
class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeKPod()
        self.present = True
        self.pod = KPod(find=lambda: "/dev/hidraw99" if self.present else None,
                        opener=lambda p: self.fake.open(p))
        self.pod._retry.setInterval(20)
        self.got = []
        self.pod.turned.connect(lambda t: self.got.append(("turn", t)))
        self.pod.pressed.connect(lambda n, hold: self.got.append(("press", n, hold)))
        self.pod.rockerMoved.connect(lambda p: self.got.append(("rocker", p)))
        self.status = []
        self.pod.statusChanged.connect(lambda ok, text: self.status.append((ok, text)))

    def tearDown(self):
        self.pod.stop()
        if self.fake.dev.fileno() >= 0:
            self.fake.unplug()

    def settle(self):
        self.pod.start()
        self.assertTrue(wait_for(lambda: self.pod.is_connected and not self.pod._settling))

    def play(self, *events):
        self.fake.events.extend(events)
        n = len(self.fake.commands) + len(events) + 1
        self.assertTrue(wait_for(lambda: len(self.fake.commands) > n))

    def test_events_in_order_and_quiet_when_idle(self):
        self.settle()
        self.play(news(3), news(-2), news(button=4), news(button=5, hold=True), news(rocker=ROCKER_RIGHT))
        self.assertEqual(self.got, [("turn", 3), ("turn", -2), ("press", 4, False), ("press", 5, True),
                                    ("rocker", ROCKER_RIGHT)])
        self.play()                        # all-zero replies aren't "rocker in the centre"
        self.assertEqual(len(self.got), 5)
        self.assertEqual(self.pod.rocker, ROCKER_RIGHT)
        self.assertEqual(set(self.fake.commands), {b"\0u" + bytes(7)})      # and nothing else sent

    def test_what_happened_before_connecting_is_dropped(self):
        self.fake.events.extend([news(500, rocker=ROCKER_RIGHT), news(button=1, rocker=ROCKER_RIGHT)])
        self.settle()
        self.assertEqual(self.got, [])
        self.assertEqual(self.pod.rocker, ROCKER_RIGHT)

    def test_first_report_only_tells_where_the_rocker_was(self):
        self.settle()
        self.play(news(1, rocker=ROCKER_CENTER))
        self.assertEqual(self.got, [("turn", 1)])

    def test_first_report_without_a_turn_is_a_move(self):
        self.settle()
        self.play(news(rocker=ROCKER_CENTER))
        self.assertEqual(self.got, [("rocker", ROCKER_CENTER)])

    def test_unplugged_and_back(self):
        self.settle()
        self.present = False
        self.fake.unplug()
        self.assertTrue(wait_for(lambda: not self.pod.is_connected))
        self.assertTrue(wait_for(lambda: self.status[-1] == (False, "No K-Pod found")))
        self.fake = FakeKPod()
        self.present = True
        self.assertTrue(wait_for(lambda: self.pod.is_connected and not self.pod._settling))
        self.play(news(7))
        self.assertEqual(self.got, [("turn", 7)])

    def test_silent_kpod_is_given_up(self):
        self.settle()
        self.present = False
        self.fake.mute = True
        self.assertTrue(wait_for(lambda: not self.pod.is_connected))

    def test_no_permission_and_in_use_are_explained(self):
        for error, words in ((PermissionError(13, "x"), "No permission"),
                             (BlockingIOError(11, "x"), "Another")):
            def opener(_p, error=error):
                raise error
            self.pod._open = opener
            self.pod.start()
            self.assertFalse(self.pod.is_connected)
            self.assertIn(words, self.status[-1][1])
            self.pod.stop()

    def test_only_one_program_at_a_time(self):
        with tempfile.NamedTemporaryFile() as f:
            fd = kpod.open_device(f.name)
            with self.assertRaises(BlockingIOError):
                kpod.open_device(f.name)
            os.close(fd)
            os.close(kpod.open_device(f.name))


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.w = w = MainWindow(Settings(layout="compact"))      # its function row is hidden
        w.rig._connected = True
        w._on_caps(RigCaps(model_number=2029, modes=["USB", "LSB", "CW", "PKTUSB"], vfos=["VFOA", "VFOB"],
                           get_funcs={"NB", "RIT", "XIT"}, set_funcs={"NB", "RIT", "XIT"}))
        w.rig.state.vfo = "VFOA"
        w.rig.state.mode = "USB"
        w.rig.set_freq(14_200_000)
        self.reset()

    def tearDown(self):
        self.w.rig._connected = False
        self.w.close()

    def reset(self):
        """As if the radio had taken everything sent so far."""
        self.w.rig._inflight = None
        self.w.rig._queue.clear()

    def sent(self):
        rig = self.w.rig
        first = [rig._inflight] if rig._inflight else []
        return [c.line for c in [*first, *rig._queue] if c.is_set]

    def rocker(self, position):
        self.w.kpod.rocker = position
        self.w._kpod_rocker(position)

    def test_knob_tunes_by_the_step_in_every_layout(self):
        self.w._kpod_turned(5)
        self.assertEqual(self.w.rig.state.freq, 14_200_050)
        self.w.set_layout("minimal")
        self.w.settings.kpod_step = 1
        self.w._kpod_turned(-50)
        self.assertEqual(self.w.rig.state.freq, 14_200_000)

    def test_fast_spin_leaves_one_unsent_frequency(self):
        for _ in range(20):
            self.w._kpod_turned(10)
        self.assertEqual(len(self.sent()), 2)            # the one in flight and the latest
        self.assertEqual(self.sent()[-1], "+F 14202000")

    def test_offline_does_nothing(self):
        self.w.rig._connected = False
        self.w._show_offline()
        self.w._kpod_turned(5)
        self.w._kpod_pressed(1, False)
        self.assertEqual(self.sent(), [])

    def test_rocker_passing_vfo_b_does_not_select_it(self):
        self.rocker(ROCKER_RIGHT)
        self.rocker(ROCKER_CENTER)
        self.rocker(ROCKER_LEFT)
        self.assertTrue(wait_for(lambda: not self.w._rocker_timer.isActive()))
        self.assertEqual(self.sent(), [])                # VFO A was selected already

    def test_no_tuning_from_the_other_vfos_frequency(self):
        rig = self.w.rig
        rig.enqueue("freq", "+f")                        # a poll already on its way: VFO A's
        rig.pump()
        old_read, old_seq = rig._inflight, rig._inflight_seq
        self.rocker(ROCKER_CENTER)
        self.assertTrue(wait_for(lambda: rig.state.vfo == "VFOB"))
        self.w._kpod_turned(5)
        self.assertEqual(self.sent(), ["+V VFOB"])
        rig._inflight = None
        rig.on_reply(old_read, ["get_freq:", "Frequency: 14200000", "RPRT 0"], 0, old_seq, 0.0)
        self.assertFalse(rig.freq_known)                 # still VFO A's, so not taken
        rig.pump()                                       # sends the VFO change
        rig.on_reply(Command("freq", "+f"), ["get_freq:", "Frequency: 7100000", "RPRT 0"], 0,
                     rig._seq + 1, 0.0)
        self.assertTrue(rig.freq_known)
        self.w._kpod_turned(5)
        self.assertEqual(rig.state.freq, 7_100_050)

    def test_rit_position(self):
        self.rocker(ROCKER_RIGHT)
        self.w._kpod_turned(3)
        self.assertEqual(self.sent(), [])                # less than one step yet
        self.w._kpod_turned(5)
        self.assertEqual((self.w.rig.state.rit, self.w.rig.state.funcs["RIT"]), (20, True))
        self.assertEqual(self.w.rig.state.freq, 14_200_000)
        self.w._kpod_turned(-100_000)
        self.assertEqual(self.w.rig.state.rit, -9990)

    def test_xit_when_only_that_is_on(self):
        self.w.rig.state.funcs.update(XIT=True, RIT=False)
        self.rocker(ROCKER_RIGHT)
        self.w._kpod_turned(8)
        self.assertEqual((self.w.rig.state.xit, self.w.rig.state.rit), (20, 0))

    def test_buttons(self):
        self.w._kpod_pressed(2, False)
        self.assertEqual(self.w.rig.state.freq, 7_200_000)       # 40 m
        self.w._kpod_pressed(3, True)
        self.assertEqual(self.w.rig.state.mode, "CW")
        self.w._kpod_pressed(5, True)                            # NB: a row Compact doesn't show
        self.assertTrue(self.w.rig.state.funcs["NB"])
        self.w._kpod_pressed(5, True)
        self.assertFalse(self.w.rig.state.funcs["NB"])

    def test_button_for_something_this_radio_lacks(self):
        self.w._kpod_pressed(6, True)                            # NR
        self.assertNotIn("NR", self.w.rig.state.funcs)
        self.assertIn("NR on / off isn't available", self.w.st_msg.text())

    def test_step_button_goes_round(self):
        self.w.settings.set_kpod_buttons(["step"] + [""] * 7, [""] * 8)
        self.w.settings.kpod_step = 50
        self.w._kpod_pressed(1, False)
        self.assertEqual(self.w.settings.kpod_step, 100)
        self.w._kpod_pressed(1, False)
        self.assertEqual(self.w.settings.kpod_step, 1)
        self.w._kpod_pressed(2, False)                           # "Nothing"
        self.assertEqual(self.sent(), [])


class SetupTests(unittest.TestCase):
    def test_defaults_are_real_actions_and_none_transmits(self):
        known = {a for a, _ in kpod_actions()}
        self.assertLessEqual({*KPOD_TAP, *KPOD_HOLD}, known)
        self.assertNotIn("atu", (*KPOD_TAP, *KPOD_HOLD))
        self.assertFalse(Settings().kpod)

    def test_dialog_round_trip(self):
        d = SetupDialog(Settings(), None, kpod_actions())
        d.kpod.setChecked(True)
        d.kpod_step.setCurrentIndex(d.kpod_step.findData(20))
        box = d.kpod_buttons["hold"][7]
        box.setCurrentIndex(box.findData("atu"))
        s = d.result_settings()
        self.assertEqual((s.kpod, s.kpod_step), (True, 20))
        self.assertEqual(s.kpod_buttons(), {"tap": list(KPOD_TAP), "hold": [*KPOD_HOLD[:7], "atu"]})

    def test_bad_saved_buttons_fall_back(self):
        for bad in ("nonsense", "[]", '{"tap": ["split"]}', '{"tap": 3}'):
            self.assertEqual(Settings(kpod_buttons_json=bad).kpod_buttons()["tap"], list(KPOD_TAP))


if __name__ == "__main__":
    unittest.main()
