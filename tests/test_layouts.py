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
        self.assertEqual(w.height(), w.minimumSizeHint().height())
        compact_h = w.height()

        w.set_layout("full")
        settle(self.app)
        self.assertTrue(w.smeter.isVisible())
        self.assertTrue(w.levels_panel.isVisible())
        self.assertEqual(w.band_buttons["20"].text(), "20 m")
        self.assertGreater(w.height(), compact_h)
        self.assertEqual(w.settings.layout, "full")
        w.close()

    def test_each_layout_remembers_its_width(self):
        w = MainWindow(Settings())
        w.show()
        settle(self.app)
        w.set_layout("compact")
        settle(self.app)
        w.resize(700, w.height())
        settle(self.app)
        w.set_layout("full")
        settle(self.app)
        w.resize(1100, 520)
        settle(self.app)
        w.set_layout("compact")
        settle(self.app)
        self.assertEqual(w.width(), 700)
        w.set_layout("full")
        settle(self.app)
        self.assertEqual((w.width(), w.height()), (1100, 520))
        w.close()


if __name__ == "__main__":
    unittest.main()
