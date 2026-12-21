"""The update check is wired in: Help menu item, Setup checkbox, on by default."""

import unittest

from rig_display.app import MainWindow
from rig_display.settings import Settings
from rig_display.setup_dialog import SetupDialog


class UpdateWiringTests(unittest.TestCase):
    def setUp(self):
        self.w = MainWindow(Settings())

    def tearDown(self):
        self.w.rig.stop(0)
        self.w.close()

    def test_on_by_default(self):
        self.assertTrue(Settings().check_updates)

    def test_help_menu_item(self):
        help_items = [a.text() for a in self.w.menuBar().actions()[-1].menu().actions()]
        self.assertIn("Check for &updates…", help_items)
        self.assertLess(help_items.index("Check for &updates…"), len(help_items) - 1)  # before About

    def test_updates_follow_the_current_settings(self):
        self.w.settings = Settings(check_updates=False)            # as Setup does
        self.assertFalse(self.w.updates.due())

    def test_setup_checkbox(self):
        d = SetupDialog(Settings())
        self.assertTrue(d.check_updates.isChecked())
        d.check_updates.setChecked(False)
        self.assertFalse(d.result_settings().check_updates)


if __name__ == "__main__":
    unittest.main()
