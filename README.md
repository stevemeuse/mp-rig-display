# MP Rig Display

A desktop client for Hamlib's `rigctld`: shows what the radio is doing (frequency,
mode, filter width, VFO, split, S-meter / power, gains, keyer speed, RIT/XIT, model)
and puts the common controls on buttons.

*Part of the MP series: [MP Rotor Control](https://github.com/stevemeuse/mp-rotor-control), [MP Power Meter](https://github.com/stevemeuse/mp-power-meter),
[MP Rig Display](https://github.com/stevemeuse/mp-rig-display). Shared code and style: [mp-common](https://github.com/stevemeuse/mp-common).*

**[User guide](docs/USER_GUIDE.md)**: connecting, tuning, buttons, layouts, the Elecraft
K-Pod, setup and keyboard shortcuts. It's also in the app: Help ▸ User guide (F1).

Early prototype: version 0.0.20.

![Full layout](images/full.png)

| Compact | Minimal |
|---|---|
| ![Compact layout](images/compact.png) | ![Minimal layout](images/minimal.png) |

## Install

Download the package for your system from the
[latest release](https://github.com/stevemeuse/mp-rig-display/releases/latest):

* **Debian, Ubuntu, Mint, Raspberry Pi OS:** `sudo apt install ./mp-rig-display_*_all.deb`
* **Fedora and other RPM distributions:** `sudo dnf install ./mp-rig-display-*.noarch.rpm`

You also need Hamlib's `rigctld` running for your radio, on this computer or another one
on the network, for example:

    rigctld -m 2029 -r /dev/ttyUSB0 -s 38400      # Elecraft K3 (see rigctl -l for model numbers)


**Windows (trial):** the [Releases](https://github.com/stevemeuse/mp-rig-display/releases) page has
`mp-rig-display-<version>-windows.zip` once the Windows
build has passed. Unzip it anywhere and run
`mp-rig-display.exe`. It isn't signed, so at the SmartScreen warning choose *More info*, then
*Run anyway*.

**macOS, Apple Silicon (trial):** the same page has `mp-rig-display-<version>-macos-arm64.dmg`
once the Mac build has passed, for M-series Macs (not Intel). MP Rig Display isn't signed or
notarized by Apple, so macOS blocks the first start, and since macOS 15 Control-click ▸
Open no longer gets past that:

1. Open the `.dmg` and drag **MP Rig Display** into **Applications**.
2. Open MP Rig Display. macOS says it couldn't verify the app is free of malware: click
   **Done** (not *Move to Trash*).
3. Open **System Settings ▸ Privacy & Security**, scroll down to **Security**, and click
   **Open Anyway** beside the line about MP Rig Display. The button is only there for about an
   hour after the blocked start; if it's missing, try opening MP Rig Display again first.
4. Confirm with your password or Touch ID, then click **Open**.

After that it opens normally, until the next version: each update needs steps 2–4 again.
On both, Hamlib's `rigctld` still runs separately: on this computer (Hamlib for Windows,
or `brew install hamlib` on a Mac) or on another one on the network (Main ▸ Setup).

### From source

    sudo apt install python3-pyqt6               # Fedora: sudo dnf install python3-pyqt6
    ./mp-rig-display                             # or: make run

Build the packages yourself with `make deb` or `make rpm`; they are written to `dist/`.

## Run

    mp-rig-display [--host H] [--port P] [--profile NAME]

Connects to `localhost:4532` by default (Main ▸ Setup to change it). `--profile NAME`
runs a second copy with its own settings, for another radio.

## Using it

* **Layouts** (View menu, or right-click):
  * **Full** (Ctrl+Shift+1): everything.
  * **Compact** (Ctrl+Shift+2): the VFO buttons, the frequency panel with an
    RX / TX / OFFLINE indicator, and small mode and band buttons.
  * **Minimal** (Ctrl+Shift+3): the frequency panel alone (frequency, mode, filter width
    and the RX / TX / OFFLINE indicator), for information only: it doesn't tune, and the
    window is always just big enough for what it shows.

  Full and Compact remember their own window sizes.
* **Theme**: View ▸ Theme (or Main ▸ Setup) picks System, Light or Dark for the
  menus, dialogs and title bar; System follows the desktop's light/dark setting.
* **Frequency**: spin the mouse wheel over a digit to tune by that digit; the digit
  under the pointer is underlined. Double-click (or Ctrl+F) to type a frequency
  (`14.074`, `14074`, `14.074.000`, `7074.5 kHz`). Up/Down tune 100 Hz,
  PgUp/PgDn 1 kHz.
* **Mode / Band / Functions**: rows of buttons, built from what the rig's Hamlib
  backend says it supports. A band button returns to the last spot you used on that
  band.
* **ATU Tune**: on radios that support it (see
  [Radio-specific features](#radio-specific-features)), starts the internal antenna
  tuner. The radio transmits while it tunes.
* **ANT**: shows the antenna port in use; click to switch to the next one (ANT 1 →
  ANT 2 → ANT 1). Shown only when the radio's Hamlib backend can switch antennas (the
  K3's can; tested on a K3 with Hamlib 4.5.5), and disabled while transmitting.
* **RX ANT**: on radios that have one (see
  [Radio-specific features](#radio-specific-features)), switches reception to the
  separate RX antenna input; lit while it's in use.
* **Read-outs**: spin the wheel over Power, AF/RF gain, Squelch, Keyer, NR, Mic or Comp
  to adjust them.
* **AF / RF sliders** (Full layout, right of the buttons): drag up or down to set the AF
  gain (volume) and RF gain, or use the wheel. Shown when the radio's Hamlib backend can
  read and set them.

* **Elecraft K-Pod** (Linux): the knob tunes, the rocker picks VFO A, VFO B or RIT/XIT, and
  the eight buttons do what you choose for a tap and a hold. Turn it on in Main ▸ Setup ▸
  K-Pod; the user guide (F1) has the details. It's read directly through `hidraw`, so it
  needs no extra packages and works with any radio.

Any optional reading the radio refuses, or takes over 2 s to answer, is never asked
again; the list is remembered per radio model. For radios where it's known in advance
(so far the K3), those readings are never asked at all, not even once.

The client never disconnects while rigctld is in the middle of a command: Hamlib 4.5's
rigctld can hang for good when a client drops out mid-transaction, and then only a
restart of rigctld brings it back (the radio itself is fine).

## Radio-specific features

Everything above works with any radio Hamlib supports, as far as its Hamlib backend
allows. Some features go beyond Hamlib for particular radios, by sending the radio's own
commands through rigctld's `send_raw`. Others work around quirks in a backend.
"Tested" means tried on a real radio.

### Elecraft K3 / K3S (Hamlib models 2029 / 2043)

| Feature | How | Tested |
|---|---|---|
| **ATU Tune** button | Taps the ATU TUNE switch: `SWT19;` (K3S/K3/KX3 Programmer's Reference, rev. F6, table 7) | K3, Hamlib 4.5.5 |
| **RX ANT** button | The backend's `rx_ant` extra level: `L rx_ant 1` / `0`, read with `l rx_ant` (the radio's `AR` command) | K3, Hamlib 4.5.5 |
| **VFO B display** read-out | Whatever the radio's VFO B display shows (its frequency, or what DISP selects there, such as `PA  34C` for the PA temperature) appears at the lower right of the VFO panel, in the mode's size but not bold. Read every few seconds with `DB;` (Programmer's Reference rev. F6, DB), sent as `send_raw ; DB;` | K3, Hamlib 4.5.5 |
| **VFO B display** right-click menu | Chooses what VFO B shows: Normal, Time, Date, RIT/XIT offset, Supply voltage, Supply current, PA temperature or Front panel temperature, with `DB00;` … `DB07;` (DB SET format 2). The TECH MD modes (08–11) aren't offered | K3, Hamlib 4.5.5 |
| **Transmit meter** | Follows the meter selected on the radio: power in watts, or ALC in bars (0–7). The radio has one transmit bar graph, so only the selected one can be read; the app switches when the radio refuses the other. The K4 (Hamlib model 2047) uses the same backend code and gets the same treatment | K3, Hamlib 4.5.5 |
| **SWR** read-out | Read with `SW;` (Programmer's Reference rev. G5, SW; needs firmware 5.66), sent as `send_raw ; SW;`, once per poll while transmitting, and shown only then. Works with either transmit meter selected. The radio goes on reporting the last value while receiving, and it can be junk from the power dropping (20.9 into a 1.0:1 load), so the app reads it once after unkeying, only to recognise it as left over | K3 (firmware 5.67), Hamlib 4.5.5 |

Hamlib 4.5.5's K3 backend, as seen on a K3:

* NB and AGC can't be read (protocol error), and reading APF fails only after 6 seconds.
  The app never asks them on a K3, so the NB and APF buttons can't show whether they're
  on, and the AGC read-out is hidden. NB can still be switched on and off (tested);
  APF hasn't been tried.
* **Two clients at once:** if APF is read while another client is also using rigctld,
  rigctld (4.5.5) stops serving everyone a few seconds later, until it's restarted.
  Reproduced on a K3 with two copies of this app. Not reading APF avoids it: two
  copies then ran side by side with no trouble (tested, 600 replies in 40 s).
* Levels are rounded down when converted to the K3's own steps (0.333 of 60 steps
  becomes 19, not 20), so the app always sets a level a hair above the value it means.
* RTTY-R can be set, but the backend then reads it back as PKTLSB, so the DATA-L button
  lights up instead of RTTY-R.
* No A=B or A/B swap: the backend's only VFO operations are UP and DOWN, so those buttons
  are hidden.
* The K3's compression meter (CMP) can't be read: `BG` returns only the ALC half.
* The power reading during transmit reads 0 W, at least during an ATU tune.

### Elecraft KX3 (Hamlib model 2045)

| Feature | How | Tested |
|---|---|---|
| **ATU Tune** button | Taps the ATU TUNE switch: `SWT44;` (K3S/K3/KX3 Programmer's Reference, rev. F6, table 8) | Not yet |

### Adding a radio

A radio-specific feature needs the radio's command (from its programmer's reference) and
someone with the radio to test it. Please open a
[GitHub issue](https://github.com/stevemeuse/mp-rig-display/issues) with the radio, the
feature and the command.

## Test

    make test

## Problems

Please report them as [GitHub issues](https://github.com/stevemeuse/mp-rig-display/issues).

## License

GNU General Public License v3 or later. Copyright 2026 Steve Meuse, N1JFU.
