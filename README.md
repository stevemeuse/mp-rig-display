# MP Rig Display

A desktop client for Hamlib's `rigctld`: shows what the radio is doing (frequency,
mode, filter width, VFO, split, S-meter / power, gains, keyer speed, RIT/XIT, model)
and puts the common controls on buttons. Same look as MP Power Meter and
MP Rotor Control.

Prototype, version 0.0.3.

## Run

    make run                    # or: python3 -m rig_display [--host H] [--port P]

Connects to `localhost:4532` by default (Main ▸ Setup to change it).

## Using it

* **Layouts** (View menu, or right-click): **Full** (Ctrl+Shift+1) shows everything;
  **Compact** (Ctrl+Shift+2) is just the VFO buttons, the frequency panel (with an
  RX / TX / OFFLINE indicator) and small mode and band buttons; **Minimal** (Ctrl+Shift+3) is the frequency panel alone
  (frequency, mode, filter width and an RX / TX / OFFLINE indicator), for
  information only: it doesn't tune, and the window is always just big enough for
  what it shows. Full and Compact remember their own window sizes.

* **Frequency**: spin the mouse wheel over a digit to tune by that digit; the digit
  under the pointer is underlined. Double-click (or Ctrl+F) to type a frequency
  (`14.074`, `14074`, `14.074.000`, `7074.5 kHz`). Up/Down tune 100 Hz,
  PgUp/PgDn 1 kHz.
* **Mode / Band / Functions**: rows of buttons, built from what the rig's Hamlib
  backend says it supports. A band button returns to the last spot you used on that
  band.
* **Read-outs**: spin the wheel over Power, AF/RF gain, Squelch, Keyer, NR, Mic or Comp
  to adjust them.

Any optional reading the radio refuses, or takes over 2 s to answer, is never asked
again; the list is remembered per radio model. (Hamlib 4.5's K3 backend answers NB and
AGC with a protocol error and takes 6 s to fail APF.)

The client never disconnects while rigctld is in the middle of a command: Hamlib 4.5's
rigctld can hang for good when a client drops out mid-transaction, and then only a
restart of rigctld brings it back (the radio itself is fine).

## Test

    make test
