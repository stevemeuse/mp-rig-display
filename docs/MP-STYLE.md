<!-- Vendored from mp-common 0.5.1 (sha256 07b7a6ca40fa2496): edit it there, then run `make sync-common`. -->
# MP series style guide

The house style for the MP ("Meat Proxy") amateur-radio programs by Steve Meuse, N1JFU:
MP Rotor Control, MP Power Meter, MP Rig Display and whatever comes next. Each program
is its own repo and release, but they should look, behave, build and read as one family.

**Canonical copy:** `mp-common/MP-STYLE.md`. Each app repo carries a copy at
`docs/MP-STYLE.md`, refreshed by `make sync-common`; edit the canonical one, never the copy.

Where an existing app doesn't match this guide yet, its `CLAUDE.md` lists the gap under
"Known gaps". When you touch that area, move it toward this guide; never copy an old
pattern into new code just because the file around it still uses it.

---

## 1. Platform and dependencies

- Python 3 (whatever Debian stable / Ubuntu LTS / current Fedora ship) and **PyQt6**.
  Nothing from PyPI that isn't packaged by both Debian and Fedora.
- Allowed runtime dependencies: PyQt6 (incl. QtNetwork, QtDBus), pyserial, numpy (only
  where really needed), Hamlib's command-line tools (`rigctld`, `rotctld`, ...),
  python3-keyring as a *Recommends*. Anything else needs a reason in the README.
- No build step, no compiled code, no `pip install`. The app runs straight from the
  source tree and installs with `make install`. (The trial Windows and macOS bundles are
  the one exception, and only in CI: see [Windows and macOS](#windows-and-macos-trial-bundles).)
- Linux desktop first: X11 and Wayland, GNOME / Cinnamon / KDE / XFCE. Raspberry Pi OS
  counts as a target, so don't be wasteful with CPU.

## 2. Naming

| Thing | Rule | Example |
|---|---|---|
| Display name | `MP <Noun> <Noun>` | MP Rig Display |
| Repo, package, binary, desktop file, icon, QSettings org/app | `mp-noun-noun` | `mp-rig-display` |
| Python package | `noun_noun` | `rig_display` |
| Daemon | `<name>d` | `mp-power-meterd` |
| Command-line tool | `<name>-cli` | `mp-power-meter-cli` |
| Settings folder | `~/.config/<name>/` (QSettings) | `~/.config/mp-rig-display/` |
| Window title | `MP App — <device or context>` (em dash), `[profile]` last if any | `MP Rig Display — Elecraft K3` |

The window title is set in full, app name first. Don't call
`QApplication.setApplicationDisplayName()`: Qt then appends the display name to every
window title that doesn't already end with it (on X11, Wayland and Windows), so
"MP Rig Display — Elecraft K3" comes out "MP Rig Display — Elecraft K3 — MP Rig Display".
Every `setWindowTitle` of the main window goes through `settings_base.with_profile()`,
which adds ` [NAME]` under `--profile NAME`, so two copies' windows can be told apart.

### TCP ports

Daemons in the series sit next to Hamlib's: ampctld 4531, rigctld 4532, rotctld 4533.

| Port | Used by |
|---|---|
| 4534 | mp-power-meterd |
| 4535+ | next MP daemon: take the next free number and add it here |

## 3. Repository layout

```
mp-noun-noun/
  noun_noun/            the Python package
    __init__.py         __version__, __author__, __url__, DEFAULT_*_PORT constants
    __main__.py         --version / --help, then app.main()
    app.py              MainWindow and main()
    settings.py         Settings dataclass (QSettings, via settings_base.py)
    setup_dialog.py     the Setup… dialog
    theme.py            System / Light / Dark (vendored, see §9)
    style.py            palette and panel widgets (vendored, see §9)
    settings_base.py    settings load / save (vendored, see §9)
    widgets.py          app-specific painted widgets
    <device>.py         protocol / client code, no widgets
  tests/
    __init__.py         offscreen Qt + throwaway XDG_CONFIG_HOME (see §8)
    test_*.py
  data/
    launcher.in  mp-noun-noun.{desktop,metainfo.xml,svg,1}
  docs/
    USER_GUIDE.md       shown by Help ▸ User guide
    MP-STYLE.md         copy of this file
  debian/  mp-noun-noun.spec  Makefile  .github/workflows/build.yml
  images/               README screenshots
  mp-noun-noun          run-from-source launcher (executable)
  README.md  LICENSE  CLAUDE.md  .gitignore
```

- `__init__.py` holds:
  ```python
  """MP Noun Noun: one-line description."""

  __version__ = "0.1.0"
  __author__ = "Steve Meuse, N1JFU"
  __url__ = "https://github.com/stevemeuse/mp-noun-noun"
  ```
- Protocol / device code doesn't import QtWidgets, so it can be tested without a window.

## 4. Look

The canvas is **always dark**. The Theme setting (§5) only changes the chrome: the
menu bar, menus, dialogs and title bar.

### Palette (names from `style.py`)

| Name | Value | Meaning |
|---|---|---|
| `BG_COLOR` | `#10161c` | canvas, status bar |
| `SPACE_COLOR` | `#1a232c` | window background around the canvas |
| `TEXT_COLOR` | `#e8eef2` | normal text |
| `DIM_TEXT` | `rgb(200,210,220)` | labels, status-bar text |
| `FORWARD_COLOR` | `#ff9f1c` (orange) | the **main reading** (rotor heading, forward power, VFO) |
| `REFLECTED_COLOR` | `#3ad6ff` (cyan) | the **second reading** / target / active border |
| `GOOD_COLOR` | `#3ddc84` | connected, OK, auto mode |
| `WARN_COLOR` | `#ffd60a` | caution (SWR 1.5–2, long path) |
| `BAD_COLOR` | `#ff5d5d` | error, disconnected, TX |
| `REC_COLOR` | `#e63946` | recording, own station |
| `PANEL_BG` / `PANEL_BORDER` / `PANEL_HOVER` | translucent | panels and pill buttons |

Rules:
- Never write a colour literal in app code (`"color: #ff5d5d;"`). Use the constant, or
  add one to `style.py` with a comment saying what it means.
- Name new colours by **meaning**, not by the app that introduced them.
- Status-bar colours: `OK_COLOR = GOOD_COLOR.name()`, `ERR_COLOR = BAD_COLOR.name()`.

### Shapes and type

- Panels: translucent, rounded (radius 6), 1 px light border: `paint_panel()`.
- Read-outs (`ReadoutBox`): small grey UPPER-CASE label, big bold value (`big_font()`,
  ×1.45). An empty value shows `—`.
- Buttons are pill buttons (`PillButton`); the active one gets a cyan border; a state
  tint uses `set_highlight(color)`; small layouts use `set_compact(True)`.
- Use the desktop's font family; scale from it rather than setting point sizes.
- Painted widgets give honest `sizeHint()`s so every layout can shrink to fit.

## 5. Window behaviour

### Menus

Labels, accelerators and order are fixed. Domain menus go between Main and View.

```
Main                    [Domain, e.g. Radio]      View                         Help
  Setup…      Ctrl+,      ...                        Full          Ctrl+Shift+1   User guide        F1
  Reconnect   Ctrl+Shift+R                           <layout 2>    Ctrl+Shift+2   <library> documentation (web)
  [app items]                                        <layout n>    Ctrl+Shift+n   ───
  ───                                                ───                          Check for updates…
                                                                                  About MP Noun Noun
  Quit        Ctrl+Q                                 [app modes]   Ctrl+1…n
                                                     ───
                                                     Always on top
                                                     ───
                                                     Theme ▸ System / Light / Dark
```

- Quit uses `QKeySequence.StandardKey.Quit` (Ctrl+Q). Never "Exit".
- The theme submenu is `T&heme`, items in the order **System, Light, Dark**
  (`theme.THEMES`). The setting is `theme`.
- Right-clicking the canvas gives a context menu: any app-specific quick action, then
  the layouts, Always on top, Setup….

### Reserved shortcuts

Use these for the same thing in every app, and nothing else:

| Key | Meaning |
|---|---|
| Ctrl+, | Setup… |
| Ctrl+Q | Quit |
| Ctrl+Shift+R | Reconnect |
| Ctrl+Shift+1…9 | layouts |
| Ctrl+1…9 | the app's main display modes / views |
| Ctrl+R | start/stop recording or logging |
| Esc | stop the hardware (rotor stop, TX off…) |
| F1 | User guide |
| Ctrl+= / Ctrl+- / Ctrl+0 | zoom in / out / reset, where there's zoom |

Other keys are free per app; list them in the app's README.

### Layouts and geometry

- Every app has at least **Full** and a smaller layout for a corner of the screen.
- Each layout remembers its own size. The window geometry is saved as base64
  `saveGeometry()` in `window_geometry` on close and restored at start-up.
- Always on top is a setting (`always_on_top`) and survives restarts.

### Status bar

`BG_COLOR` background, `DIM_TEXT` text, no item borders. A stretching message label on
the left; permanent labels on the right, ending with the **connection label**: green
`OK_COLOR` when connected, red `ERR_COLOR` when not, with the address in the tooltip.

### Setup dialog

- Title `Setup`; `QGroupBox`es with `QFormLayout`s; OK / Cancel (`QDialogButtonBox`).
- First group is the connection: "Connect to <thing>". More than three groups → tabs.
- The Theme combo also appears here (Appearance group), in step with the menu.
- The "Check GitHub for a newer version once a day" checkbox (`check_updates`, see
  [Updates](#updates)) goes in the last group.
- OK applies and reconnects only if a connection setting changed.

### About box

`helpmenu.show_about(self, APP_NAME, __version__, description, __author__, __url__, ...)`
(vendored, §9) lays it out as below. `extra=[f"Hamlib: {v}"]` adds the Hamlib paragraph;
`credits=[...]` adds data credits after the licence.

```html
<h3>MP Noun Noun {__version__}</h3>
<p><i>MP stands for Meat Proxy.</i></p>
<p>One-sentence description.</p>
<p>By {__author__}</p>
<p><a href="{__url__}">{__url__}</a><br>
Report problems: <a href="{__url__}/issues">GitHub issues</a></p>
<p>Hamlib: {version}</p>                       <!-- only apps that use Hamlib -->
<p>License: GNU GPL v3 or later.<br>Data credits...</p>
```

### Updates

Every app looks for a newer release of itself on GitHub with the vendored `updates.py`
(§9): at most once a day, a few seconds after start-up and then daily while it runs, and
whenever the user picks Help ▸ Check for updates…. A newer release opens a window
(not modal, so the hardware keeps running) with its notes and **Download** /
**Skip this version** / **Later**. Download opens the release's file for this install in
the browser (`.deb`, `.rpm`, Windows zip or Apple Silicon `.dmg`; the release page when
run from source); nothing is installed by the app. A failed automatic check says nothing;
the menu item always answers.

```python
self.updates = Updates(self, lambda: self.settings, APP_NAME, __version__, __url__)
w.updates.start()            # in main(), after w.start(): not on every reconnect
help_.addAction("Check for &updates…", self.updates.check_now)
```

Settings: `check_updates: bool = True` (a checkbox in Setup, "Check GitHub for a newer
version once a day"), and under session state `skipped_version: str = ""` and
`last_update_check: int = 0`. The release notes the window shows are the ones CI writes,
so keep the changelog bullets readable on their own.

### User guide

Help ▸ User guide (F1) opens `docs/USER_GUIDE.md` with
`helpmenu.show_user_guide(self, ROOT / "docs" / "USER_GUIDE.md", f"{APP_NAME} — User Guide")`.
A second F1 brings the open window forward. The Makefile installs the guide to
`share/<name>/docs/`, so `ROOT / "docs"` works installed and from the source tree.

### Window icon

Prefer the installed theme icon; fall back to the SVG in the source tree so running
from source still has an icon:

```python
icon = QIcon.fromTheme("mp-noun-noun")
if icon.isNull():
    icon = QIcon(str(ROOT / "data" / "mp-noun-noun.svg"))
app.setWindowIcon(icon)
```

### Start-up (`main()`)

```python
app = QApplication(sys.argv)
app.setOrganizationName("mp-noun-noun")
app.setApplicationName("mp-noun-noun")
app.setDesktopFileName("mp-noun-noun")   # no setApplicationDisplayName: see Window title
# icon as above
settings = Settings.load()
theme = ThemeManager(app); theme.set_mode(settings.theme)
w = MainWindow(settings, theme)
w.restore_session(); w.show(); w.start()
w.updates.start()                        # the daily update check (see Updates)
return app.exec()
```

Connect automatically at start-up; never block the GUI while connecting.

## 6. Command line

- Every program accepts `--version` (prints `mp-noun-noun X.Y.Z`) and `--help`.
- Use `argparse` (`prog="mp-noun-noun"`) for anything beyond `--version`.
- Connection overrides are `--host H` and `--port P` and apply to that run only; they
  are not saved.
- Every GUI accepts `--profile NAME`, to run a second copy with its own settings (a second
  radio, another callsign). `__main__.py` checks the name with
  `settings_base.check_profile` (argparse `type=`) and calls
  `settings_base.set_profile(name)` before importing the app, so everything loads from
  `~/.config/mp-noun-noun/mp-noun-noun-NAME.conf`. Without `--profile` nothing changes.
- A combined package can dispatch from `__main__.py` (`--cli`, `--daemon`), but each
  tool also gets its own installed binary.

## 7. Code

### Settings

- One `@dataclass Settings` per app, every field with a default and a trailing comment
  giving its meaning and allowed values (`"full" | "compact"`).
- The class subclasses `SettingsBase` and sets `APP = "mp-noun-noun"` (no annotation, so
  it isn't a field); `load()` / `save()` come from there (type follows the default; bools
  accept `1/true/yes`; a bad value keeps the default).
- Structured values are JSON strings in a `*_json` field (or a named field such as
  `band_memory`), with a typed accessor method.
- Session state (geometry, last target, recording) goes after a
  `# --- session state` comment.
- Renaming a setting needs a migration in `load()`, never a silent reset.
- Reach the settings through `Settings.qsettings()`, never `QSettings("mp-noun-noun", ...)`
  directly, so a profile gets its own. A file kept beside them (history, heard list) is
  `Settings.data_file("heard.json")`, which adds the profile to the name; a data folder
  the app writes to adds `settings_base.profile_suffix()`. Read-only shared data (maps,
  `cty.dat`) and keyring entries stay shared.
- Passwords go in the system keyring (python3-keyring), never in QSettings: one
  `Credentials("mp-noun-noun")` (vendored `credentials.py`) per app, entries under
  `<app>/<service>`. Tests set `credentials.keyring = None`.

### I/O and threads

- Network clients are **event-driven `QTcpSocket`** on the GUI thread: a command queue,
  one command in flight, a timeout per command, automatic reconnect with a retry timer.
  For a Hamlib daemon, subclass `HamlibClient` (vendored `hamlib_client.py`):
  `RotorClient` and `RigClient` are the examples.
- Hamlib daemons are spoken to in the extended protocol (`+` prefix, replies end with
  `RPRT n`).
- Blocking serial I/O goes in a `QThread` worker that sends results back by signal. The
  worker never touches widgets.
- A daemon that shares a serial device must cope with "port busy" and say which
  process holds it (`port_users()`).
- Never block the GUI thread for more than a few milliseconds. Downloads use
  `QNetworkAccessManager` or a worker.

### Style

- `from __future__ import annotations`; type hints on public functions and methods.
- Line length **110**. Imports: stdlib, PyQt6, local; one `from PyQt6.X import (...)`
  per module.
- Docstrings and comments in plain English, saying *why* and what the user sees, not
  restating the code. British spelling in prose ("colour"), Qt's spelling in code.
- Module docstring at the top of every module saying what it's for.
- Section breaks in long classes: `# ---- name -----...`.
- No `print()` in GUI code. Daemons and CLIs use `logging` (`journald` picks up stderr
  under systemd); the CLI may print its own output.
- Constants in `UPPER_CASE` at module top, with a comment if the value isn't obvious
  (especially workarounds for a specific radio or Hamlib version).
- Radio- or device-specific workarounds are keyed by Hamlib model number and noted
  in the README's "Radio-specific features" section.

## 8. Tests

- `unittest`, run by `make test` (`QT_QPA_PLATFORM=offscreen`).
- `tests/__init__.py` must, before anything imports QSettings:
  ```python
  os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
  os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="mp-noun-noun-test-")
  ```
  and create the one `QApplication`. Tests must never read or write the user's real
  settings.
- Protocol parsing gets pure tests with captured real replies (`tests/data/`).
- Hardware is faked rather than mocked method by method: a pretend device on a
  pseudo-terminal (`tests/fake_meter.py`) or a local TCP server speaking the daemon's protocol.
- Every layout gets a test that it builds and shows the right parts.
- A bug fix comes with the test that would have caught it.

## 9. Shared code (vendored)

These files are the same in every app that uses them. `mp-common` (checked out next to
the apps) holds the canonical copy; `make sync-common` copies them in, each with a header:

```python
# Vendored from mp-common 0.1.0 (sha256 1a2b3c4d5e6f7a8b): edit it there, then run `make sync-common`.
```

| File | Contents |
|---|---|
| `theme.py` | `ThemeManager`, `THEMES`, `dark_palette()`, portal / GNOME / Qt scheme detection, X11 title bar |
| `style.py` | palette, `swr_color`, `paint_panel`, `big_font`, `ReadoutBox`, `PillButton`, `Hud` |
| `serialports.py` | serial-port listing |
| `settings_base.py` | `SettingsBase`: the dataclass `load()` / `save()` loop (`APP = "mp-noun-noun"`) |
| `hamlib_client.py` | `HamlibClient`: connect / reconnect, command queue, RPRT framing, timeouts |
| `helpmenu.py` | `show_user_guide()` and `show_about()` for the Help menu |
| `credentials.py` | `Credentials`: passwords in the system keyring, or for the session without one |

`ruff.toml` (the lint rules) is vendored the same way, at the top of each repo.

- Never edit a vendored copy. `tests/test_vendored.py` (itself vendored) checks each
  header's hash, so an edit in place fails `make test` and CI.
- When an app needs a new feature in a shared file (a new `PillButton` mode, say), add it
  to mp-common with a test, bump mp-common's `VERSION`, then `make sync-common` in every
  app that uses the file.
- `make check-common` lists copies that are behind mp-common.
- App-specific widgets go in the app's `widgets.py`, not in `style.py`.

## 10. Packaging and release

- One `Makefile` install recipe used by both `debian/rules` and the RPM spec.
  Targets: `install uninstall test lint run dist deb rpm clean bump sync-common check-common`.
  All build output lands in `./dist/`.
- `.gitignore` covers `__pycache__/`, `*.pyc`, `dist/` and every debhelper output
  (`debian/<name>/`, `debian/.debhelper/`, `debian/*.debhelper`, `debian/*.debhelper.log`,
  `debian/*.substvars`, `debian/files`, `debian/debhelper-build-stamp`).
- `make lint` runs ruff with the vendored `ruff.toml`; CI's first job does the same and
  must pass.
- CI (`.github/workflows/build.yml`) builds and installs both packages. The Fedora job runs
  in `quay.io/fedora/fedora:latest`, not Docker Hub's `fedora:latest`: Docker Hub refuses
  GitHub's shared runners when they hit its pull limit, and the job then fails before it starts.
- Raspberry Pi: the `_all.deb` is the Pi package too; there is no separate arm64 build. CI's
  `pi` job proves it: on GitHub's arm64 runner (`ubuntu-24.04-arm`), in Debian 12 and 13
  containers (what Raspberry Pi OS is based on; from `public.ecr.aws`, again not Docker
  Hub), it installs the .deb the `deb` job built, runs the tests and loads the app. A
  release needs it to pass. The README's install line names Raspberry Pi OS.
- The version lives in **five places**, and CI fails if they disagree:
  1. `noun_noun/__init__.py` `__version__`
  2. `mp-noun-noun.spec` `Version:` and a new `%changelog` entry
  3. `debian/changelog` (new top entry)
  4. `data/mp-noun-noun.metainfo.xml` (new `<release>` first)
  5. `data/mp-noun-noun.1` `.TH` line (and any other man pages)
- Maintainer line: `Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com>`.
- Changelog bullets are written for users: what changed and where to find it
  ("New theme option (View > Theme, or Setup): ..."). The same text goes in all three
  changelogs. The release notes are generated from the newest spec `%changelog` entry.
- `make bump V=X.Y.Z NOTES=notes.txt` (one change a line) writes all five and the three
  changelog entries, using mp-common's `bump.py`.
- Release: on a branch, `make bump`, `make test`, commit `MP Noun Noun X.Y.Z: <summary>`,
  open a pull request and merge it once CI passes (see [Branches](#branches)). Then tag the
  merged commit on `main` `vX.Y.Z` and push the tag. CI builds and checks both packages and
  publishes the GitHub Release.
- Versions: `0.0.x` while experimental, `0.x` once used for real, `1.x` when it's
  feature-complete for its original purpose. A new user-visible feature bumps minor
  (or patch below 1.0); fixes bump patch.

### Windows and macOS (trial bundles)

Every app also builds, in CI only, a Windows zip and an Apple Silicon `.dmg` with
PyInstaller. Linux stays the platform the apps are made for; these are trials.

- `packaging/bundle/`: `mp-noun-noun.py` (the entry point, `import noun_noun.__main__`),
  `make_icon.py` (the SVG icon to `.ico` or a `.png` for `.icns`) and a README.
- `.github/workflows/bundles.yml` (a reusable workflow) has one `windows` and one
  `macos` job (`macos-latest`, Apple Silicon): each runs the tests (with
  `-X faulthandler`), then pip-installs PyInstaller, bundles, checks that Qt's platform
  and SVG plugins and the app's own files are inside, starts the app and waits for its
  window (on Windows, a title that starts with the app name, once), uploads a screenshot,
  and last uploads `mp-noun-noun-X.Y.Z-windows.zip` / `mp-noun-noun-X.Y.Z-macos-arm64.dmg`.
  Tests and bundle share a job so there's one Mac to find, not two, and the file exists
  only if everything passed. The `.app` is ad-hoc signed (Apple Silicon runs nothing
  unsigned) but has no Developer ID and isn't notarized.
- **Optional for releases:** `build.yml` calls `bundles.yml`; the release job waits for it
  but needs only the version check, `deb` and `rpm`, and attaches the zip and `.dmg` if
  they were built. GitHub's Apple Silicon runners are sometimes all busy, and a job nobody
  picks up is cancelled after 15 minutes.
- **Nightly backfill:** `backfill.yml` runs at 08:00 UTC (and from *Run workflow*). If the
  latest release lacks the zip or the `.dmg`, it builds it from the release's tag with
  `bundles.yml`, attaches it and rewrites the notes. It stops trying after 14 days and
  skips releases older than the bundles.
- The release notes come from `.github/release-notes.sh SPEC HAS_WINDOWS HAS_MACOS`
  (the newest `%changelog` bullets, then install steps for each file the release has),
  used by both.
- PyInstaller's spec goes in `build/` (`--specpath build`), away from the RPM's
  `mp-noun-noun.spec`. Data files are added with absolute paths for the same reason.
- The README's install section explains the unsigned starts: SmartScreen's *More info* ▸
  *Run anyway*, and on macOS *Privacy & Security* ▸ *Open Anyway*, again after each update.
- MP Chat's workflows are the reference.

### Branches

- Work goes on a short-lived branch named for the change (`qrz-default-photo`,
  `fix-park-heading`), pushed and merged through a **pull request** once CI passes:
  `build.yml` runs on pull requests, so lint, tests and both packages are checked before
  anything reaches `main`. Prefer squash or rebase merges, so `main` stays a line of
  `<Area>: <summary>` commits.
- Straight to `main` only for changes that can't break a build: typos, README text and
  screenshots, comments.
- Never push a tag from a branch: releases are tagged on `main` after the merge.
- Delete the branch once it's merged.
- Every repo has two GitHub rulesets (*Settings ▸ Rules ▸ Rulesets*), active, with no
  bypass list:
  - **Protect main**: target the default branch; rules *Restrict deletions* and *Block
    force pushes*. Ordinary pushes and merges still work.
  - **Lock release tags**: target `refs/tags/v*`; rules *Restrict deletions*, *Restrict
    updates* and *Block force pushes*. New tags can be pushed and releases edited, but a
    published tag can't be moved. If one really must move, turn the ruleset off, fix
    the tag, and turn it back on.

  Pull requests and status checks are not required: the typo exception above needs
  direct pushes, and a required Windows or macOS check would block merges whenever
  GitHub has no Mac free. For a new repo:

  ```sh
  gh api -X POST repos/OWNER/REPO/rulesets --input - <<'EOF'
  {"name": "Protect main", "target": "branch", "enforcement": "active",
   "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
   "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}]}
  EOF
  gh api -X POST repos/OWNER/REPO/rulesets --input - <<'EOF'
  {"name": "Lock release tags", "target": "tag", "enforcement": "active",
   "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
   "rules": [{"type": "deletion"}, {"type": "update"}, {"type": "non_fast_forward"}]}
  EOF
  ```

### Commits

- Release commits: `MP Noun Noun X.Y.Z: <summary>`.
- Other commits: `<Area>: <summary>` (`Packaging: ...`, `README: ...`, `Theme: ...`).

## 11. Documentation

README sections, in this order (leave out ones that don't apply):

1. `# MP Noun Noun`: one paragraph on what it does, then the line
   *Part of the MP series: [MP Rotor Control](...), [MP Power Meter](...),
   [MP Rig Display](...).*, then screenshots
2. `## Features`
3. `## Install` (packages from GitHub Releases, then `### From source`)
4. `## Using it` (layouts, keys, menus)
5. App-specific sections (protocol, radio-specific features, data sources)
6. `## Building`
7. `## Test`
8. `## To do`
9. `## Problems` (link to issues)
10. `## License`

- `docs/USER_GUIDE.md` is the in-app help (Help ▸ User guide, F1), installed under
  `share/<name>/docs/`.
- GitHub: description in the same style as the README's first line; topics include
  `amateur-radio`, `ham-radio`, `linux`, `pyqt6` and `mp-series`; wiki off.
- Screenshots in `images/`, taken with the Dark theme, one per layout.
