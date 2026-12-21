"""Persistent GUI settings (QSettings, in ~/.config/mp-rig-display/)."""

from __future__ import annotations

import json
from dataclasses import dataclass

from . import DEFAULT_RIGCTLD_PORT
from .settings_base import SettingsBase

POLL_RATES = [(250, "Fast (250 ms)"), (500, "Normal (500 ms)"), (1000, "Gentle (1 s)"),
              (2000, "Slow (2 s)")]


@dataclass
class Settings(SettingsBase):
    APP = "mp-rig-display"

    host: str = "localhost"
    port: int = DEFAULT_RIGCTLD_PORT
    poll_ms: int = 500
    layout: str = "full"                 # window layout: "full" | "compact"
    always_on_top: bool = False
    theme: str = "system"                # menus, dialogs, title bar: "system" | "light" | "dark"
    check_updates: bool = True           # look for a newer release on GitHub once a day
    window_geometry: str = ""            # base64 QMainWindow.saveGeometry()
    band_memory: str = "{}"              # JSON {band: [hz, mode]}: last spot used on each band
    refused: str = "{}"                  # JSON {hamlib model: [queries the radio refuses]}
    skipped_version: str = ""            # a release the user chose to skip ("" = none)
    last_update_check: int = 0           # when the last automatic update check ran (Unix time)

    def describe(self) -> str:
        return f"rigctld at {self.host}:{self.port}"

    # queries a radio model refuses (never asked again) ------------------------
    def refused_queries(self) -> dict[int, set[str]]:
        try:
            return {int(k): set(v) for k, v in json.loads(self.refused).items()}
        except (ValueError, TypeError, AttributeError):
            return {}

    def set_refused(self, model: int, kinds: set[str]) -> None:
        mem = self.refused_queries()
        mem[model] = set(kinds)
        self.refused = json.dumps({str(k): sorted(v) for k, v in mem.items()})

    # band memory ------------------------------------------------------------
    def band_spot(self, band: str) -> tuple[int, str] | None:
        try:
            v = json.loads(self.band_memory).get(band)
            return (int(v[0]), str(v[1])) if v else None
        except (ValueError, TypeError, IndexError, AttributeError):
            return None

    def remember_band(self, band: str, hz: int, mode: str) -> None:
        try:
            mem = json.loads(self.band_memory)
            if not isinstance(mem, dict):
                mem = {}
        except ValueError:
            mem = {}
        if mem.get(band) != [hz, mode]:
            mem[band] = [hz, mode]
            self.band_memory = json.dumps(mem)
