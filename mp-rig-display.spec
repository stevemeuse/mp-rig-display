Name:           mp-rig-display
Version:        0.0.20
Release:        1%{?dist}
Summary:        Show and control a radio through Hamlib's rigctld
License:        GPL-3.0-or-later
URL:            https://github.com/stevemeuse/mp-rig-display
Source0:        %{url}/archive/v%{version}/%{name}-%{version}.tar.gz
BuildArch:      noarch
Packager:       Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com>

BuildRequires:  make
BuildRequires:  python3
Requires:       python3
%if 0%{?suse_version}
Requires:       python3-PyQt6
%else
Requires:       python3-pyqt6
%endif
Recommends:     hamlib

%description
MP Rig Display connects to Hamlib's rigctld and shows what the radio is
doing: frequency in large type, mode, filter width, VFO, split, S-meter or
transmit power, gains and keyer speed. Mode, band and function buttons are
built from what the radio's Hamlib backend supports, and the mouse wheel
tunes any digit of the frequency. rigctld may run on this computer or
elsewhere on the network.

%prep
%autosetup

%build
# Nothing to build: pure Python.

%install
make install DESTDIR=%{buildroot} PREFIX=%{_prefix} PYTHON=%{__python3}
%if %{defined py_byte_compile}
%py_byte_compile %{__python3} %{buildroot}%{_datadir}/%{name}
%endif

%post
# Apply the K-Pod's udev rule to one that is already plugged in, so it needn't be
# replugged. Only the K-Pod is triggered. Keep in step with debian/mp-rig-display.postinst.
if [ -S /run/udev/control ]; then
    udevadm control --reload || :
    for dev in /sys/class/hidraw/*; do
        if grep -qs '^HID_ID=0003:000004D8:0000F12D$' "$dev/device/uevent"; then
            udevadm trigger --action=change "$dev" || :
        fi
    done
fi
:

%files
%license LICENSE
%doc README.md
%{_bindir}/%{name}
%{_datadir}/%{name}/
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg
%{_datadir}/metainfo/%{name}.metainfo.xml
%{_mandir}/man1/%{name}.1*
%{_prefix}/lib/udev/rules.d/70-%{name}-kpod.rules

%changelog
* Sat Dec 26 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.20-1
- Full layout: new vertical AF gain and RF gain sliders at the lower right, next to the band buttons. Drag up or down, or use the mouse wheel.

* Sat Dec 26 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.19-1
- Linux: installing the .deb or .rpm now sets up access to an Elecraft K-Pod that is already plugged in, so you no longer need to unplug it and plug it back in.

* Sat Dec 26 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.18-1
- Linux: use an Elecraft K-Pod with any radio (turn it on in Main > Setup > K-Pod). The knob tunes, the rocker picks VFO A, VFO B or RIT/XIT, and each of the eight buttons has a tap and a hold action you can choose. If the K-Pod is already plugged in when you install this version, unplug it and plug it back in.
- Fixed: just after changing VFO, the frequency and mode of the other VFO could show for a moment.

* Mon Dec 21 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.17-1
- Elecraft K3, K3S and K4: the transmit meter follows the one selected on the radio, power in watts or ALC in bars.
- Elecraft K3 and K3S: new SWR read-out, updated while transmitting (needs radio firmware 5.66 or later).
- Fixed: transmitting with the K3's meter set to ALC turned the power reading off for good. It comes back by itself after updating.

* Sun Dec 20 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.16-1
- New --profile NAME option: runs a second copy with its own settings (another radio). The window title ends with [NAME]; see the user guide.

* Sun Dec 20 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.15-1
- Update check: once a day MP Rig Display asks GitHub for a newer release and offers to download it (Help > Check for updates…; turn it off in Setup).

* Sat Dec 19 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.14-1
- Dark title bar stays dark when Always on top is turned on or off (Linux, X11).

* Sat Dec 19 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.13-1
- Elecraft K3 / K3S: the VFO panel shows what the radio's VFO B display shows (its frequency, or what DISP selects there, such as the PA temperature) at the lower right; right-click to choose what it shows.

* Fri Dec 18 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.12-1
- Windows and macOS: fixed a crash that could happen when the theme changed or a window closed.

* Fri Dec 18 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.11-1
- New trial downloads for Windows (zip) and Apple Silicon Macs (.dmg); the README explains how to install them. Hamlib's rigctld still runs separately.

* Fri Dec 18 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.10-1
- The window title no longer repeats the app name (it read "MP Rig Display — radio — MP Rig Display").

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.9-1
- New user guide: Help > User guide (F1).
- New --host and --port options connect to another rigctld for one run, without changing the saved setting; --help lists them.
- The About box now gives the author, the project page and where to report problems.
- The connection to rigctld now uses code shared with MP Rotor Control (no change in behaviour).

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.8-1
- New theme option (View > Theme or Setup): System, Light or Dark menus, dialogs and title bar.
* Tue Dec 15 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.7-1
- New RX ANT button, next to ANT, on radios whose Hamlib backend offers the rx_ant extra (such as the K3): switches reception to the separate RX antenna input and lights while it's in use.

* Tue Dec 15 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.6-1
- New ANT button (on radios whose Hamlib backend can switch antennas, such as the K3): shows the antenna port in use and switches to the next one. It is disabled while transmitting.

* Mon Dec 14 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.5-1
- A second copy of the app connecting to a K3's rigctld (from another computer, or after a fresh install) could stop rigctld from answering anyone until it was restarted. On a K3 the app no longer asks the three readings the K3's Hamlib backend can't answer (APF, NB, AGC), one of which took 6 s to fail and set this off.

* Sun Dec 13 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.4-1
- The mouse wheel on a level read-out (AF and RF gain, squelch, power, NR, mic, compression) now moves the radio one step on every notch, even where the radio's steps are coarser than 1 %, and scrolling back returns exactly to where it started.
- Levels are set a hair above the value meant, so a Hamlib backend that rounds down (4.5's K3 backend does) lands on the right step: mic gain 20/60 no longer becomes 19/60.

* Sun Dec 13 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.3-1
- New Minimal layout (View > Minimal, Ctrl+Shift+3): the frequency panel alone, with an RX / TX / OFFLINE indicator, for information only.
- The Compact layout shows the same RX / TX / OFFLINE indicator.
- The frequency panel is sized to what it shows instead of leaving room for four MHz digits.
- The status bar no longer reports the connection twice.

* Sun Dec 13 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.2-1
- New Compact layout (View > Compact, Ctrl+Shift+2): the VFO buttons, the frequency panel and small mode and band buttons.

* Sun Dec 13 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.0.1-1
- First prototype.
