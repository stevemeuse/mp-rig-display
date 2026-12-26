# MP Rig Display

Qt display and control panel for any Hamlib radio, through rigctld. Part of the MP
series: **follow `docs/MP-STYLE.md`** for look, menus, shortcuts, settings, tests,
packaging and release. This file only adds what is specific to this repo.

## Commands

- Run from source: `./mp-rig-display` or `make run` (`--host H --port P` for this run only)
- Try without a radio: `rigctld -m 1` (Hamlib's dummy rig) and connect to localhost:4532
- Tests: `make test`
- Packages: `make deb`, `make rpm` (output in `dist/`). Windows zip and Apple Silicon
  `.dmg`: CI only (PyInstaller, `packaging/bundle/`, unsigned trials). A release needs the
  `.deb` and `.rpm`; the zip and `.dmg` are optional, each attached only if its tests and
  bundle checks pass (`.github/workflows/bundles.yml`; GitHub's Apple Silicon runners are
  sometimes all busy, and an unclaimed job is cancelled). `backfill.yml` builds a missing
  one for the latest release each night, for 14 days; `.github/release-notes.sh` writes
  the notes for both
- README images: `make screenshots` (`tools/screenshots.py`: Dark theme, offscreen, fake or
  dummy hardware; re-run after a visible UI change)

## Layout

- `hamlib.py`: `RigClient`, a `HamlibClient` (from `hamlib_client.py`): reads
  `\dump_state` and `\dump_caps` on connect, then a fast poll set every cycle and a slow
  set every few. Sets jump the queue and replace an unsent set of the same kind; a poll
  answer older than a set is ignored. After a VFO change `freq_known` is False until the new
  VFO's frequency is read: relative tuning must check it. Queries a radio refuses are dropped (and remembered per model
  in the `refused` setting).
- `app.py`: MainWindow, Radio menu, layouts (Full / Compact / Minimal), `main()`
- `kpod.py`: Elecraft K-Pod over hidraw (Linux only). Its idle replies are all zeros, which
  would decode as "rocker in the centre": only a report whose first byte is 'u' counts.
  `app.py` maps it onto the on-screen buttons (`kpod_actions()`, `_kpod_*`)
- `widgets.py`: VFO, S-meter and other painted widgets
- `settings.py`, `setup_dialog.py`, `theme.py`, `style.py`

## Specific to this app

- `theme.py`, `style.py`, `settings_base.py`, `hamlib_client.py`, `helpmenu.py`,
  `ruff.toml`, `docs/MP-STYLE.md` and `tests/test_vendored.py` are vendored from
  `../mp-common`: never edit them here. Change mp-common, then `make sync-common`
  (`make check-common` shows whether a sync is due).
- Only poll what the backend says it can read; never hammer a shared rigctld (another
  program, such as a logger, may be using the same radio).
- Radio-specific workarounds are keyed by Hamlib model number (`ATU_TUNE_RAW`, the
  K3 level margin) and documented in the README's "Radio-specific features" section.
  Adding a radio means adding to that section too.
- `libhamlib-utils` is only a Recommends: rigctld may run on another machine.
- The About box has no Hamlib version line, on purpose: rigctld doesn't report one, and it
  may be running on another machine.
- App-specific keys: Ctrl+F enter frequency, plus the tune up/down keys in the Radio menu.

## Known gaps (older than the style guide)

None at present. When you find one, list it here.
