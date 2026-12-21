"""--profile: a second copy with its own settings, and its name in the window title."""

import os
import subprocess
import sys
import unittest

from rig_display import settings_base
from rig_display.app import ROOT, MainWindow
from rig_display.settings import Settings


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(settings_base.set_profile, "")

    def test_profile_settings_and_title(self):
        Settings(host="main-shack").save()
        settings_base.set_profile("ft991")
        # a .conf file, a registry key or a .plist, by platform
        self.assertIn("mp-rig-display-ft991", Settings.qsettings().fileName())
        s = Settings.load()
        self.assertEqual(s.host, "localhost")                  # its own, from the defaults
        w = MainWindow(s)
        self.addCleanup(w.close)
        self.addCleanup(w.rig.stop, 0)
        self.assertTrue(w.windowTitle().endswith("[ft991]"), w.windowTitle())
        settings_base.set_profile("")
        self.assertEqual(Settings.load().host, "main-shack")

    def test_bad_name_is_refused(self):
        r = subprocess.run([sys.executable, "-m", "rig_display", "--profile", "../x"], cwd=ROOT,
                           capture_output=True, text=True, timeout=30,
                           env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        self.assertEqual(r.returncode, 2)
        self.assertIn("--profile", r.stderr)


if __name__ == "__main__":
    unittest.main()
