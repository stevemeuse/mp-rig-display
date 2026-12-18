# Windows and macOS builds (trial)

MP Rig Display is a Linux app first (see `docs/MP-STYLE.md`). This folder bundles it with
PyInstaller for Windows and for Apple Silicon Macs, in CI only (the `windows` and `macos`
jobs in `.github/workflows/bundles.yml`, each running the tests first): nothing here is
used by the Linux packages.

- `mp-rig-display.py`: the bundles' entry point (`python -m rig_display`).
- `make_icon.py`: renders `data/mp-rig-display.svg` to the `.exe` icon (`.ico`) or the `.app`
  icon (a `.png` that PyInstaller turns into `.icns`).

A release attaches each one only if its tests and its bundle both passed (they are
optional: a failure, or GitHub having no Mac free, leaves it out instead of stopping the
release). `backfill.yml` then tries again each night for 14 days, and attaches it to the
release when it builds:

- `mp-rig-display-<version>-windows.zip`: unzip it anywhere and run `mp-rig-display.exe`. Settings go in
  the registry (`HKCU\Software\mp-rig-display`), the password (if any) in the Credential Manager.
- `mp-rig-display-<version>-macos-arm64.dmg`: `MP Rig Display.app`, ad-hoc signed (Apple Silicon runs
  nothing unsigned) but not signed with a Developer ID or notarized, so Gatekeeper blocks
  the first start (see README). Settings go in `~/Library/Preferences`.

The bundles are the display only: Hamlib's `rigctld` still runs separately, on this
computer or another one on the network.

Known gaps on both: no desktop notifications (they use D-Bus). On macOS, Qt moves menu
items it recognises (About, Quit, and likely Setup) into the app menu.
