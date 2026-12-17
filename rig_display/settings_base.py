# Vendored from mp-common 0.3.0 (sha256 01307c3a3e5626f1): edit it there, then run `make sync-common`.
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
"""

from __future__ import annotations

from dataclasses import fields

from PyQt6.QtCore import QSettings


class SettingsBase:
    APP = ""                         # set by the subclass: "mp-noun-noun"

    @classmethod
    def qsettings(cls) -> QSettings:
        if not cls.APP:
            raise TypeError(f"{cls.__name__}.APP is not set")
        return QSettings(cls.APP, cls.APP)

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
