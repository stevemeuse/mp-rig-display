#!/bin/bash
# Release notes for MP Rig Display, to stdout: release-notes.sh SPEC HAS_WINDOWS HAS_MACOS
# (true/false). The bullets of the newest %changelog entry in SPEC, then how to install
# each file the release has. Used by the release job in build.yml and by backfill.yml.
set -eu
WIN_OK=$2
MAC_OK=$3
# Bullets of the newest RPM %changelog entry.
awk '/^%changelog/{c=1;next} c&&/^\*/{n++} n==1&&/^- /{print} n>1{exit}' \
  "$1"
cat <<'EOF'

### Install
* **Debian, Ubuntu, Mint, Raspberry Pi OS:** download the `.deb`, then
  `sudo apt install ./mp-rig-display_*_all.deb`
* **Fedora and other RPM distributions:** download the `.rpm`, then
  `sudo dnf install ./mp-rig-display-*.noarch.rpm`
EOF
if [ "$WIN_OK" = true ]; then
  cat <<'EOF'
* **Windows (trial):** download the `-windows.zip`, unzip it anywhere and run
  `mp-rig-display.exe`. It isn't signed: at the SmartScreen warning choose
  *More info*, then *Run anyway*.
EOF
fi
if [ "$MAC_OK" = true ]; then
  cat <<'EOF'
* **macOS, Apple Silicon (trial):** open the `-macos-arm64.dmg` and drag
  *MP Rig Display* to Applications. It isn't signed by Apple, so the first start is
  blocked: click *Done*, then in *System Settings > Privacy & Security* click
  *Open Anyway* and confirm with your password. Repeat after each update.
EOF
fi
if [ "$WIN_OK" != true ] || [ "$MAC_OK" != true ]; then
  if [ "$WIN_OK" != true ] && [ "$MAC_OK" != true ]; then missing="Windows or macOS builds"
  elif [ "$WIN_OK" != true ]; then missing="Windows build"; else missing="macOS build"; fi
  printf '\n*No %s in this release yet.*\n' "$missing"
fi
