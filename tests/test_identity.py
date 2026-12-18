"""The application's names: no display name, so window titles aren't doubled."""

import unittest

import tests  # noqa: F401  (offscreen Qt and a throwaway config folder first)
from PyQt6.QtWidgets import QApplication

from rig_display import app as app_mod

APP = QApplication.instance() or QApplication([])


class IdentityTests(unittest.TestCase):
    def test_no_display_name_to_double_the_title(self):
        """Qt appends the display name to window titles: "{APP_NAME} — context" would end
        up "{APP_NAME} — context — {APP_NAME}" (seen on X11 and Windows)."""
        saved = (APP.organizationName(), APP.applicationName(), APP.desktopFileName())
        self.addCleanup(lambda: (APP.setOrganizationName(saved[0]), APP.setApplicationName(saved[1]),
                                 APP.setDesktopFileName(saved[2])))
        app_mod.set_identity(APP)
        self.assertEqual(APP.applicationName(), "mp-rig-display")
        self.assertEqual(APP.desktopFileName(), "mp-rig-display")
        self.assertEqual(APP.applicationDisplayName(), "mp-rig-display")      # Qt's default: not set


if __name__ == "__main__":
    unittest.main()
