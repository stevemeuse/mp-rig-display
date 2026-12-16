"""System / Light / Dark theme: reading the desktop's preference and switching."""

import unittest

from tests import APP  # noqa: F401  (sets up Qt and a throwaway config folder first)
from rig_display.app import MainWindow  # noqa: E402
from rig_display.settings import Settings  # noqa: E402
from rig_display.setup_dialog import SetupDialog  # noqa: E402
from rig_display.theme import ThemeManager, is_dark, scheme_from_settings  # noqa: E402


class DesktopScheme(unittest.TestCase):
    def test_portal_appearance_wins(self):
        self.assertEqual(scheme_from_settings(1, "prefer-light", "Adwaita"), "dark")
        self.assertEqual(scheme_from_settings(2, "prefer-dark", "Mint-Y-Dark"), "light")

    def test_gnome_color_scheme(self):
        self.assertEqual(scheme_from_settings(0, "prefer-dark", "Adwaita"), "dark")
        self.assertEqual(scheme_from_settings(None, "prefer-light", None), "light")

    def test_gtk_theme_name(self):
        self.assertEqual(scheme_from_settings(0, "default", "Mint-Y-Dark-Aqua"), "dark")
        self.assertEqual(scheme_from_settings(0, "default", "Mint-Y-Aqua"), "light")

    def test_unknown(self):
        self.assertIsNone(scheme_from_settings(None, None, None))


class ThemeSwitch(unittest.TestCase):
    def setUp(self):
        self.theme = ThemeManager(APP)
        self.theme.set_mode("light")
        self.w = MainWindow(Settings(), self.theme)

    def tearDown(self):
        self.theme.set_mode("light")
        self.w.close()
        self.w.deleteLater()
        for _ in range(5):
            APP.processEvents()

    def test_dark_and_light(self):
        self.w.set_theme("dark")
        self.assertTrue(is_dark(APP.palette()))
        self.assertEqual(self.w.settings.theme, "dark")
        self.assertTrue(self.w.theme_actions["dark"].isChecked())
        self.w.set_theme("light")
        self.assertFalse(is_dark(APP.palette()))

    def test_bad_value_means_system(self):
        self.w.set_theme("purple")
        self.assertEqual(self.w.settings.theme, "system")
        self.assertEqual(self.theme.mode, "system")

    def test_setup_dialog_round_trip(self):
        s = Settings(theme="dark")
        d = SetupDialog(s)
        self.assertEqual(d.theme.currentData(), "dark")
        d.theme.setCurrentIndex(d.theme.findData("light"))
        self.assertEqual(d.result_settings().theme, "light")
        self.assertEqual(s.theme, "dark")        # the dialog works on a copy


if __name__ == "__main__":
    unittest.main()
