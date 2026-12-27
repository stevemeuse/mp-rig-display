"""Full / Compact layouts: what's shown, and each layout keeping its own size."""

import unittest

from tests import APP  # noqa: F401  (sets up Qt and a throwaway config folder first)
from rig_display.app import MainWindow  # noqa: E402
from rig_display.settings import Settings  # noqa: E402


def settle(app):
    for _ in range(5):
        app.processEvents()


class LayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = APP

    def test_compact_hides_the_extras_and_keeps_the_vfo(self):
        w = MainWindow(Settings())
        w.show()
        settle(self.app)
        w.set_layout("compact")
        settle(self.app)
        for hidden in (w.smeter, w.levels_panel, w.func_panel, w.radio_box, w.txrx_box):
            self.assertFalse(hidden.isVisible())
        for shown in (w.freq, w.b_vfo_a, w.b_split, w.band_row):
            self.assertTrue(shown.isVisible())
        self.assertEqual(w.band_buttons["20"].text(), "20")
        self.assertTrue(w.band_buttons["20"].compact)
        self.assertTrue(w.freq.show_txrx)
        self.assertFalse(w.freq.read_only)
        self.assertEqual(w.height(), w.minimumSizeHint().height())
        compact_h = w.height()

        w.set_layout("full")
        settle(self.app)
        self.assertTrue(w.smeter.isVisible())
        self.assertTrue(w.levels_panel.isVisible())
        self.assertEqual(w.band_buttons["20"].text(), "20 m")
        self.assertFalse(w.freq.show_txrx)
        self.assertGreater(w.height(), compact_h)
        self.assertEqual(w.settings.layout, "full")
        w.close()

    def test_minimal_is_the_frequency_panel_alone_and_read_only(self):
        w = MainWindow(Settings())
        w.show()
        settle(self.app)
        w.set_layout("minimal")
        settle(self.app)
        self.assertTrue(w.freq.isVisible())
        for hidden in (w.top_row, w.mode_panel, w.band_panel, w.smeter, w.levels_panel,
                       w.func_panel, w.statusBar()):
            self.assertFalse(hidden.isVisible())
        self.assertTrue(w.freq.read_only)
        self.assertTrue(w.freq.show_txrx)
        self.assertEqual(w.height(), w.minimumSizeHint().height())
        # no tuning from the keyboard either
        sent = []
        w.rig.set_freq = sent.append
        w.rig._connected = True
        w.rig.state.freq = 14_074_000
        w._tune_by(100)
        self.assertEqual(sent, [])
        w.rig._connected = False
        w.set_layout("compact")
        settle(self.app)
        self.assertFalse(w.freq.read_only)
        self.assertTrue(w.top_row.isVisible())
        self.assertTrue(w.statusBar().isVisible())
        w.close()

    def test_each_layout_remembers_its_width(self):
        w = MainWindow(Settings())
        w.show()
        settle(self.app)
        w.set_layout("compact")
        settle(self.app)
        w.resize(700, w.height())
        settle(self.app)
        narrow = w.width()   # 700, or the layout's minimum if that's more (Windows' wider fonts)
        w.set_layout("full")
        settle(self.app)
        w.resize(1100, 520)
        settle(self.app)
        full = (w.width(), w.height())
        self.assertGreater(full[0], narrow)
        w.set_layout("compact")
        settle(self.app)
        self.assertEqual(w.width(), narrow)
        w.set_layout("full")
        settle(self.app)
        self.assertEqual((w.width(), w.height()), full)
        w.close()

    def test_antenna_button(self):
        from rig_display.hamlib import RigCaps
        w = MainWindow(Settings())
        w.show()
        settle(self.app)
        w._on_caps(RigCaps(model_number=2029, can_set_ant=False))
        settle(self.app)
        self.assertFalse(w.b_ant.isVisible())
        self.assertFalse(w.b_rx_ant.isVisible())
        w._on_caps(RigCaps(model_number=2029, can_get_ant=True, can_set_ant=True, antennas=[1, 2],
                           ext_levels={"rx_ant"}))
        settle(self.app)
        self.assertTrue(w.b_ant.isVisible())
        self.assertTrue(w.b_rx_ant.isVisible())
        lay = w.top_row.layout()
        order = [lay.indexOf(b) for b in (w.b_split, w.b_ant, w.b_rx_ant, w.b_atu)]
        self.assertEqual(order, sorted(order))
        sent = []
        w.rig.set_ant = sent.append
        w.rig._connected = True
        w.rig.state.ant = 1
        w._on_state(w.rig.state)
        self.assertEqual(w.b_ant.text(), "ANT 1")
        self.assertTrue(w.b_ant.isEnabled())
        w.next_antenna()
        w.rig.state.ant = 2
        w.next_antenna()
        self.assertEqual(sent, [2, 1])      # cycles back round
        w.rig.state.levels["rx_ant"] = 1
        w._on_state(w.rig.state)
        self.assertTrue(w.b_rx_ant.isChecked())
        w.rig.state.ptt = True              # never while transmitting
        w._on_state(w.rig.state)
        self.assertFalse(w.b_ant.isEnabled())
        w.next_antenna()
        self.assertEqual(sent, [2, 1])
        w.rig._connected = False
        w.close()

    def test_swr_read_out(self):
        from rig_display.style import BAD_COLOR, TEXT_COLOR, WARN_COLOR
        w = MainWindow(Settings())
        w.show()
        settle(self.app)
        w.rig._connected = True
        s = w.rig.state
        w._on_state(s)
        self.assertFalse(w.swr_box.isVisible())       # not a K3
        w.rig.caps.model_number = 2029
        s.freq, s.ant, s.ptt = 50_313_000, 2, True
        w._on_state(s)
        self.assertTrue(w.swr_box.isVisible())
        for swr, color in ((2.0, TEXT_COLOR), (2.1, WARN_COLOR), (2.5, WARN_COLOR),
                           (2.6, BAD_COLOR), (20.9, BAD_COLOR)):
            s.swr = swr
            w._on_state(s)
            self.assertEqual((w.swr_box.value, w.swr_box.color), (str(swr), color))
        s.ptt = False
        w._on_state(s)
        self.assertEqual(w.swr_box.value, "—")        # never while receiving
        w.rig._connected = False
        w.close()

    def test_vfo_b_display_text_in_the_vfo_panel(self):
        w = MainWindow(Settings())
        w.show()
        settle(self.app)
        w.rig._connected = True
        s = w.rig.state
        s.freq, s.mode, s.display_text = 50_313_000, "PKTUSB", "PA 34C"
        w._on_state(s)
        self.assertEqual(w.freq.aux_text, "PA 34C")
        self.assertIsNone(w._display_menu(None))      # model not known yet: no menu
        w.rig.caps.model_number = 2029
        sub = w._display_menu(None)
        self.assertIn("PA temperature", [a.text() for a in sub.actions()])
        # the mode's size, not bold
        self.assertFalse(w.freq._aux().bold())
        self.assertEqual(w.freq._aux().pointSizeF(), w.freq._sub().pointSizeF())
        s.split, s.split_freq = True, 50_314_000          # both fit on the row
        w._on_state(s)
        w.freq.grab()
        w.rig._connected = False
        w._show_offline()
        self.assertEqual(w.freq.aux_text, "")
        w.close()

    def test_gain_sliders(self):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest
        from rig_display.hamlib import RigCaps
        left = Qt.MouseButton.LeftButton
        w = MainWindow(Settings())
        w.show()
        settle(self.app)
        af, rf = w.sliders["AF"], w.sliders["RF"]
        self.assertFalse(af.isEnabled())                  # offline
        w.caps = w.rig.caps = RigCaps(get_levels={"AF", "RF"}, set_levels={"AF"})
        w._on_caps(w.caps)
        w.rig._connected = True
        s = w.rig.state
        s.levels.update(AF=0.25, RF=1.0)
        w._on_state(s)
        settle(self.app)
        self.assertTrue(af.isVisible())
        self.assertFalse(rf.isVisible())                  # can't be set on this radio
        self.assertGreater(af.mapTo(w, QPoint(0, 0)).x(),
                           w.band_buttons["6"].mapTo(w, QPoint(0, 0)).x())
        sent = []
        w.rig._set = lambda kind, line: sent.append(line)
        # a click changes nothing, wherever it lands
        QTest.mouseClick(af, left, pos=QPoint(10, 30))
        self.assertEqual(sent, [])
        # half the track's height up is +50 %
        y = af.height() - 20
        QTest.mousePress(af, left, pos=QPoint(10, y))
        QTest.mouseMove(af, QPoint(10, y - round(af._track().height() / 2)))
        self.assertAlmostEqual(s.levels["AF"], 0.75, delta=0.011)
        self.assertEqual(len(sent), 1)
        self.assertTrue(sent[0].startswith("+L AF 0.7"))
        self.assertEqual(w.level_boxes["AF"].value, f"{s.levels['AF'] * 100:.0f} %")
        # the radio's answers don't move it under the pointer, only after letting go
        held = af.value
        s.levels["AF"] = 0.7
        w._on_state(s)
        self.assertEqual(af.value, held)
        QTest.mouseMove(af, QPoint(10, -500))             # stops at the top
        self.assertEqual(af.value, 1.0)
        QTest.mouseRelease(af, left, pos=QPoint(10, 0))
        s.levels["AF"] = 0.7
        w._on_state(s)
        self.assertEqual(af.value, 0.7)
        for layout in ("compact", "minimal"):
            w.set_layout(layout)
            self.assertFalse(w.slider_panel.isVisible())
        w.rig._connected = False
        w._show_offline()
        self.assertIsNone(af.value)
        w.close()

    def test_slider_forgets_the_wheel_position(self):
        w = MainWindow(Settings())
        rig = w.rig
        rig._set = lambda *a: None
        rig._queue_next = lambda *a: None
        rig.state.levels["AF"] = 0.2
        rig.nudge_level("AF", 1)                          # its read-back is still to come
        rig.slide_level("AF", 0.5)
        rig._apply("level:AF", ["get_level: AF", "0.5"])
        rig.nudge_level("AF", 1)
        self.assertAlmostEqual(rig.state.levels["AF"], 0.51)
        w.close()


if __name__ == "__main__":
    unittest.main()
