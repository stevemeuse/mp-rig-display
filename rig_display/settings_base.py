# Vendored from mp-common 0.5.1 (sha256 c3b4199aefbdb053): edit it there, then run `make sync-common`.
"""Load and save a settings dataclass with QSettings, in ~/.config/<APP>/<APP>.conf.

An app's settings are a dataclass whose every field has a default:

    @dataclass
    class Settings(SettingsBase):
        APP = "mp-noun-noun"          # no annotation, so it isn't a field
        host: str = "localhost"       # what it is, and the allowed values
        port: int = 4532

Each field is stored under its own name. On loading, a value takes the type of
the field's default; a bool also accepts 1 / true / yes; a value that can't be
converted leaves the default in place. Structured values are JSON strings.

Profiles (``--profile NAME``) let two copies of an app run side by side, each with its own
settings: ``set_profile("ft991")``, called once at start-up before anything is loaded,
moves them to ~/.config/<APP>/<APP>-ft991.conf. ``data_file("heard.json")`` names a
file kept next to the settings, per profile (heard-ft991.json), and ``with_profile()``
adds the name to a window title so the two windows can be told apart.
"""

from __future__ import annotations

import re
from dataclasses import fields
from pathlib import Path

from PyQt6.QtCore import QSettings, QStandardPaths

PROFILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,31}")
_profile = ""                        # "" = the ordinary settings


def check_profile(name: str) -> str:
    """``name`` if it can be a profile (letters, digits, - _ . ; up to 32), else ValueError.
    Usable as an argparse ``type``."""
    if not PROFILE_NAME.fullmatch(name):
        raise ValueError(f"not a profile name: {name!r} (letters, digits, - _ . only)")
    return name


def set_profile(name: str | None) -> None:
    """Use the settings of profile ``name`` from now on; "" or None for the ordinary ones."""
    global _profile
    _profile = check_profile(name) if name else ""


def profile() -> str:
    return _profile


def profile_suffix() -> str:
    """"-name" for a profile, "" without one: for names of files and folders."""
    return f"-{_profile}" if _profile else ""


def with_profile(title: str) -> str:
    """A window title with the profile's name added: "MP Rig Display — K3 [ft991]"."""
    return f"{title} [{_profile}]" if _profile else title


class SettingsBase:
    APP = ""                         # set by the subclass: "mp-noun-noun"

    @classmethod
    def qsettings(cls) -> QSettings:
        if not cls.APP:
            raise TypeError(f"{cls.__name__}.APP is not set")
        return QSettings(cls.APP, cls.APP + profile_suffix())

    @classmethod
    def data_file(cls, name: str) -> Path:
        """A file kept beside the settings, one per profile: ``heard.json`` is
        ~/.config/<APP>/heard.json, or heard-<profile>.json under a profile.

        On Windows the settings are in the registry and on macOS in a shared Preferences
        folder, so there the file goes in <config folder>/<APP>/ instead (created if need be)."""
        path = Path(name)
        file = path.stem + profile_suffix() + path.suffix
        settings = Path(cls.qsettings().fileName())
        if settings.suffix == ".conf":                   # Linux and the BSDs: an INI file
            return settings.with_name(file)
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericConfigLocation)
        folder = Path(base or Path.home()) / cls.APP
        folder.mkdir(parents=True, exist_ok=True)
        return folder / file

    @classmethod
    def load(cls):
        q = cls.qsettings()
        s = cls()
        for f in fields(cls):
            if q.contains(f.name):
                default = getattr(s, f.name)
                v = q.value(f.name)
                try:
                    if isinstance(default, bool):
                        v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes")
                    else:
                        v = type(default)(v)
                except (TypeError, ValueError):
                    continue
                setattr(s, f.name, v)
        return s

    def save(self) -> None:
        q = self.qsettings()
        for f in fields(self):
            q.setValue(f.name, getattr(self, f.name))
        q.sync()
