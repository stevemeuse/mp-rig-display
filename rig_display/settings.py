"""Persistent GUI settings (QSettings, in ~/.config/mp-rig-display/)."""

from __future__ import annotations

import json
from dataclasses import dataclass

from . import DEFAULT_RIGCTLD_PORT
from .settings_base import SettingsBase

# K-Pod: Hz for each tick of the knob, which has 200 to a turn
KPOD_STEPS = (1, 2, 5, 10, 20, 50, 100)
# What the K-Pod's buttons 1-8 do until changed in Setup: the actions are in app.kpod_actions()
KPOD_TAP = ("band:80", "band:40", "band:30", "band:20", "band:17", "band:15", "band:12", "band:10")
KPOD_HOLD = ("mode:LSB", "mode:USB", "mode:CW", "mode:PKTUSB", "func:NB", "func:NR", "func:PRE", "func:ATT")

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
    kpod: bool = False                   # use an Elecraft K-Pod plugged into this computer
    kpod_step: int = 10                  # Hz per tick of its knob: one of KPOD_STEPS
    kpod_buttons_json: str = "{}"        # JSON {"tap": [8 actions], "hold": [8 actions]}; "" = nothing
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

    # K-Pod buttons ------------------------------------------------------------
    def kpod_buttons(self) -> dict[str, list[str]]:
        """{"tap": [...], "hold": [...]}: the action of each button, 1 to 8."""
        try:
            saved = json.loads(self.kpod_buttons_json)
        except ValueError:
            saved = {}
        out = {}
        for press, default in (("tap", KPOD_TAP), ("hold", KPOD_HOLD)):
            v = saved.get(press) if isinstance(saved, dict) else None
            ok = isinstance(v, list) and len(v) == len(default) and all(isinstance(a, str) for a in v)
            out[press] = list(v) if ok else list(default)
        return out

    def set_kpod_buttons(self, tap: list[str], hold: list[str]) -> None:
        self.kpod_buttons_json = json.dumps({"tap": tap, "hold": hold})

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
