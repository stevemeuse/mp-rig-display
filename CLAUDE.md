# MP Rig Display

Qt display and control panel for any Hamlib radio, through rigctld. Part of the MP
series: **follow `docs/MP-STYLE.md`** for look, menus, shortcuts, settings, tests,
packaging and release. This file only adds what is specific to this repo.

## Commands

- Run from source: `./mp-rig-display` or `make run` (`--host H --port P` for this run only)
- Try without a radio: `rigctld -m 1` (Hamlib's dummy rig) and connect to localhost:4532
- Tests: `make test`
- Packages: `make deb`, `make rpm` (output in `dist/`)

## Layout

- `hamlib.py`: `RigClient` (QTcpSocket, extended protocol): reads `\dump_state` and
  `\dump_caps` on connect, then a fast poll set every cycle and a slow set every few.
  Sets jump the queue and replace an unsent set of the same kind; a poll answer older
  than a set is ignored. Queries a radio refuses are dropped (and remembered per model
  in the `refused` setting).
- `app.py`: MainWindow, Radio menu, layouts (Full / Compact / Minimal), `main()`
- `widgets.py`: VFO, S-meter and other painted widgets
- `settings.py`, `setup_dialog.py`, `theme.py`, `style.py`

## Specific to this app

- Only poll what the backend says it can read; never hammer a shared rigctld (another
  program, such as a logger, may be using the same radio).
- Radio-specific workarounds are keyed by Hamlib model number (`ATU_TUNE_RAW`, the
  K3 level margin) and documented in the README's "Radio-specific features" section.
  Adding a radio means adding to that section too.
- `libhamlib-utils` is only a Recommends: rigctld may run on another machine.
- App-specific keys: Ctrl+F enter frequency, plus the tune up/down keys in the Radio menu.

## Known gaps (older than the style guide)

When working in these areas, move them to the style guide's pattern; don't copy them.

1. **About box** lacks the "Meat Proxy" line and the Hamlib version (the backend name /
   version from rigctld, when known). `__init__.py` needs `__author__` and `__url__`.
2. **Help menu** has only About: add a User guide (F1) backed by `docs/USER_GUIDE.md`.
3. **Window icon** uses only `QIcon.fromTheme()`; add the source-tree SVG fallback.
4. **Command line:** `--host` / `--port` are parsed by hand in `main()`; move to
   `argparse` and add `--help`.
5. **Git:** `debian/mp-rig-display.postinst.debhelper` and `.prerm.debhelper` are build
   output but committed; remove them from git and add `debian/*.debhelper` to `.gitignore`.
6. **`style.py` has drifted** from mp-power-meter's copy: this one has
   `PillButton.set_compact`; power-meter's has `set_highlight` and the `Hud` alarm dot.
   Merge them in mp-common, not here.
