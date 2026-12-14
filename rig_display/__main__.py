"""``python3 -m rig_display`` runs the GUI."""

import sys

from . import __version__

if "--version" in sys.argv[1:]:
    print(f"mp-rig-display {__version__}")
    raise SystemExit(0)

from .app import main  # noqa: E402

raise SystemExit(main())
