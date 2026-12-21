"""``python3 -m rig_display`` runs the GUI."""

import argparse

from . import __version__
from .settings_base import check_profile, set_profile


def port(text: str) -> int:
    n = int(text)
    if not 1 <= n <= 65535:
        raise ValueError(text)
    return n


ap = argparse.ArgumentParser(
    prog="mp-rig-display",
    description="Show and control a radio through Hamlib's rigctld. The rigctld address "
                "and poll rate are set in Main > Setup.",
    epilog="See mp-rig-display(1) for more.")
ap.add_argument("--host", help="connect to rigctld on HOST for this run (not saved)")
ap.add_argument("--port", type=port, metavar="PORT",
                help="connect to rigctld on PORT for this run (not saved)")
ap.add_argument("--profile", type=check_profile, metavar="NAME",
                help="use the settings of profile NAME, to run a second copy for another radio")
ap.add_argument("--version", action="version", version=f"mp-rig-display {__version__}")
opts, _qt_args = ap.parse_known_args()   # anything else (Qt's own -style, -platform ...) goes to Qt
set_profile(opts.profile)                # before anything loads the settings

from .app import main  # noqa: E402

raise SystemExit(main(host=opts.host, port=opts.port))
