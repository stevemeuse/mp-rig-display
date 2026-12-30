# MP Rig Display: User Guide

MP Rig Display shows what your radio is doing (frequency, mode, filter width, VFO, split,
S-meter or power, gains, keyer speed, RIT/XIT) and puts the common controls on buttons.
It talks to the radio through Hamlib's **rigctld**, so it works with any radio Hamlib
supports, and it shares the radio with your other programs (WSJT-X, loggers and so on).

## Getting connected

MP Rig Display doesn't open the radio's serial port itself: rigctld does. Start rigctld
for your radio, on this computer or another one on the network, for example:

    rigctld -m 2029 -r /dev/ttyUSB0 -s 38400      # Elecraft K3

`rigctl -l` lists the model numbers.

Then open **Main ▸ Setup…** (Ctrl+,) and fill in **Connect to rigctld**:

| Setting | What it does |
|---|---|
| Host | The computer rigctld runs on (`localhost` if it's this one) |
| Port | rigctld's port, 4532 unless you started it with `-t` |
| Poll the radio | How often to ask the radio what it's doing: Fast (250 ms), Normal (500 ms), Gentle (1 s) or Slow (2 s) |

A gentler poll leaves more of the radio's serial link for your other programs.

The status bar says what's happening. **Main ▸ Reconnect** (Ctrl+Shift+R) tries again
straight away; MP Rig Display also retries on its own every few seconds.

`mp-rig-display --host shack-pc --port 4532` connects somewhere else for one run only,
without changing the saved setting.

### Two radios at once

Run a second copy with its own settings by giving it a profile name:

    mp-rig-display --profile ft991

The profile keeps everything Setup and the View menu keep (the rigctld address, layout,
window place, theme…) apart from the ordinary settings, and the window title ends with
**[ft991]** so you can tell the windows apart. A new profile starts from the defaults:
open Setup in that window and point it at the second radio's rigctld, which needs a port
of its own (`rigctld … -t 4542`). Use the same `--profile` every time, for example in a
copy of the desktop launcher.

## Tuning

- **Mouse wheel over a digit** of the frequency tunes by that digit. The digit under
  the pointer is underlined.
- **Double-click the frequency**, or **Radio ▸ Enter frequency…** (Ctrl+F), to type one.
  It understands `14.074`, `14074`, `14.074.000` and `7074.5 kHz`.
- **Up / Down** tune 100 Hz, **PgUp / PgDn** 1 kHz. They're on the Radio menu too, as
  **Tune up 100 Hz**, **Tune down 100 Hz**, **Tune up 1000 Hz** and **Tune down 1000 Hz**.
- A **band button** returns to the last frequency you used on that band.

## Buttons and read-outs

The **Mode**, **Band** and **Functions** rows are built from what your radio's Hamlib
backend says it can do, so different radios show different buttons. A lit button is on.

The **read-outs** show the radio's settings and meters. Spin the mouse wheel over
**Power**, **AF** or **RF gain**, **Squelch**, **Keyer**, **NR**, **Mic** or **Comp** to
change them. **PTT** shows RX or TX, and **RIT/XIT** the offset.

The **AF** and **RF** sliders at the lower right (Full layout) set the AF gain (volume) and
RF gain. Drag up or down from anywhere on a slider: the level moves from where it is, so
a click alone never changes the volume. The mouse wheel works on them too. They appear
only when your radio's Hamlib backend can read and set these levels.

While transmitting, the S-meter becomes a **power** meter. On an Elecraft K3, K3S or K4 it
shows **ALC** instead (0 to 7 bars) when the radio's own meter is set to ALC.

On a K3 or K3S, **SWR** shows the SWR while you transmit: yellow above 2:1, red above 2.5:1.
While receiving it shows a dash.

Some buttons only appear on radios that support them:

- **ATU Tune** starts the radio's internal antenna tuner. The radio transmits while it
  tunes.
- **ANT** shows the antenna port in use; click it to switch to the next one. It's
  disabled while transmitting.
- **RX ANT** switches reception to the radio's separate RX antenna input; it's lit while
  in use.

If the radio refuses a reading, or takes more than 2 seconds to answer it, MP Rig
Display stops asking for it, and remembers that for that radio model. The README's
**Radio-specific features** section lists what is known about particular radios.

## Layouts

**View** has three layouts, also on the right-click menu.

| Layout | Keys | What it shows |
|---|---|---|
| Full | Ctrl+Shift+1 | Everything |
| Compact | Ctrl+Shift+2 | The VFO buttons, the frequency panel with an RX / TX / OFFLINE indicator, and small mode and band buttons |
| Minimal | Ctrl+Shift+3 | The frequency panel alone: frequency, mode, filter width and RX / TX / OFFLINE |

Minimal is for information only: it doesn't tune, and the window is always just big
enough for what it shows. Full and Compact remember their own window sizes.

**Always on top** (View, or the right-click menu) keeps the window above the others.

## Elecraft K-Pod

On Linux, MP Rig Display can use an Elecraft K-Pod plugged into this computer's USB port, with
any radio. Turn it on in **Main ▸ Setup… ▸ K-Pod**. The status bar then shows **K-Pod**, green
while it's connected; hold the pointer over it for details. It works in every layout, Minimal
included.

- **Knob**: tunes by the **Tuning step** for each of its 200 ticks a turn: 10 Hz (2 kHz a
  turn) unless you change it in Setup.
- **Rocker**: left selects VFO A, centre VFO B. On the right, the knob changes the RIT offset
  (500 Hz a turn) and turns RIT on if it's off; if only XIT is on, it changes that instead.
  Moving the rocker back leaves RIT as it is. The VFO doesn't change when MP Rig Display
  starts, only when you move the rocker.
- **Buttons 1-8**: a tap and a hold each do what Setup says. At first, taps select the bands
  80, 40, 30, 20, 17, 15, 12 and 10 m; holds select LSB, USB, CW and DATA, then switch NB, NR,
  PRE and ATT. **Next tuning step** goes round the steps. **ATU Tune** makes the radio
  transmit, so no button does it unless you choose it.

The package installs a rule that lets you use the K-Pod, and applies it at once, even to one
that's already plugged in. If the pointer text still says **No permission**, unplug the K-Pod
and plug it back in. When running from source, install the rule first, then replug the K-Pod:

    sudo install -m 644 data/70-mp-rig-display-kpod.rules /etc/udev/rules.d/
    sudo udevadm control --reload

Only one program at a time can use the K-Pod.

## Setup

**Main ▸ Setup…** (Ctrl+,), also on the right-click menu, holds the connection settings
above and **Appearance ▸ Theme**: System, Light or Dark for the menus, dialogs and title
bar (also View ▸ Theme). **System** follows the desktop's light or dark setting.
The **Check GitHub for a newer version once a day** box turns the update check on or off
(see [Updates](#updates)).

MP Rig Display remembers the window's place and size, the layout and the settings.

## Updates

Once a day, a few seconds after it starts, MP Rig Display asks GitHub whether there's a
newer release. If there is, a window shows what's new, with three buttons:

- **Download** opens the right file in your web browser: the `.deb` or `.rpm` if you
  installed a package, the Windows zip, or the Mac `.dmg`. Install it as you did the first
  time; MP Rig Display installs nothing itself. Run from the source tree, it opens the
  release page instead.
- **Skip this version**: no more reminders until the next release.
- **Later**: ask again tomorrow.

**Help ▸ Check for updates…** asks straight away, and also says when you're up to date or
GitHub couldn't be reached. To stop the daily check, clear **Check GitHub for a newer
version once a day** in Setup. Nothing about you or your radio is sent: only a request for
the latest release.

## Keyboard shortcuts

| Keys | Does |
|---|---|
| Ctrl+, | Setup |
| Ctrl+Shift+R | Reconnect |
| Ctrl+F | Enter a frequency |
| Up / Down | Tune 100 Hz |
| PgUp / PgDn | Tune 1 kHz |
| Ctrl+Shift+1 / 2 / 3 | Full / Compact / Minimal layout |
| F1 | This guide |
| Ctrl+Q | Quit |

## Problems

- **"rigctld not reachable"**: check rigctld is running, and the host and port in Setup.
  If it's on another computer, check that rigctld wasn't started with `-T 127.0.0.1`
  (which keeps it to that computer) and that no firewall blocks the port.
- **"rigctld hasn't answered"**: rigctld has stopped responding. It may need
  restarting; the radio itself is fine. MP Rig Display never drops the connection in the
  middle of a command, because that can hang Hamlib 4.5's rigctld for good.
- **Buttons missing for your radio**: the radio's Hamlib backend doesn't offer them.

Report problems at <https://github.com/stevemeuse/mp-rig-display/issues>.
