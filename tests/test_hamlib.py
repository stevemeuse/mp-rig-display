import unittest

from rig_display.app import band_of, parse_freq
from rig_display.hamlib import (caps_from_dump_caps, caps_from_dump_state, display_text, format_freq,
                                parse_swr, s_units)

K3_STATE = """dump_state:
1
2029
0
500000.000000 30000000.000000 0xdbf -1 -1 0x3 0x3
48000000.000000 54000000.000000 0xdbf -1 -1 0x3 0x3
0 0 0 0 0 0 0
1810000.000000 2000000.000000 0xdbf 10 10000 0x3 0x3
50000000.000000 54000000.000000 0xdbf 10 10000 0x3 0x3
0 0 0 0 0 0 0
0xdbf 1
RPRT 0
"""

K3_CAPS = """Caps dump for model:	2029
Model name:	K3
Mfg name:	Elecraft
Get functions: NB VOX APF LOCK RIT XIT DUAL_WATCH DIVERSITY SEND_MORSE
Set functions: NB VOX APF LOCK RIT XIT DUAL_WATCH DIVERSITY SEND_MORSE
Get level: PREAMP(0..0/0) ATT(0..0/0) AF(0..0/0) KEYSPD(8..50/1) STRENGTH(0..0/0)
Set level: PREAMP(0..0/0) ATT(0..0/0) AF(0..0/0) KEYSPD(8..50/1)
Mode list: AM CW USB LSB RTTY FM CWR RTTYR PKTLSB PKTUSB
VFO list: VFOA VFOB
VFO Ops: UP DOWN
Preamp: 1dB
Attenuator: 10dB
Extra levels:
	ifctr
		Type: NUMERIC
		Label: IF freq
	rx_ant
		Type: CHECKBUTTON
		Label: RX ANT
Extra parameters:
	bandselect
		Type: COMBO
Can get Ant:	Y
Can set Ant:	Y
TX ranges #1 for ITU1:
	1800000 Hz - 2000000 Hz
		Antenna list: ANT1 ANT2
	50000000 Hz - 54000000 Hz
		Antenna list: ANT1 ANT2
RPRT 0
"""


class ParseTests(unittest.TestCase):
    def test_dump_state(self):
        c = caps_from_dump_state(K3_STATE)
        self.assertEqual(c.model_number, 2029)
        self.assertEqual(c.rx_ranges, [(500000, 30000000), (48000000, 54000000)])
        self.assertEqual(c.tx_ranges, [(1810000, 2000000), (50000000, 54000000)])
        self.assertTrue(c.can_receive(14_074_000))
        self.assertFalse(c.can_receive(144_200_000))

    def test_dump_caps(self):
        c = caps_from_dump_caps(K3_CAPS)
        self.assertEqual(c.name, "Elecraft K3")
        self.assertIn("NB", c.get_funcs)
        self.assertIn("KEYSPD", c.set_levels)
        self.assertEqual(c.level_ranges["KEYSPD"], (8, 50, 1))
        self.assertEqual(c.vfo_ops, {"UP", "DOWN"})
        self.assertIn("PKTUSB", c.modes)
        self.assertEqual(c.preamp, [1])
        self.assertEqual(c.attenuator, [10])
        self.assertTrue(c.can_get_ant and c.can_set_ant)
        self.assertEqual(c.antennas, [1, 2])
        self.assertEqual(c.ext_levels, {"ifctr", "rx_ant"})
        bare = caps_from_dump_caps("Model name:\tDummy\nCan set Ant:\tN\n")
        self.assertFalse(bare.can_set_ant)
        self.assertEqual(bare.antennas, [])

    def test_display_text(self):
        self.assertEqual(display_text("DBPA  34C;"), "PA 34C")
        self.assertEqual(display_text("DB50.313.00;"), "50.313.00")
        self.assertEqual(display_text(""), "")

    def test_swr(self):
        self.assertEqual(parse_swr("SW010;"), 1.0)
        self.assertEqual(parse_swr("SW209;"), 20.9)
        self.assertIsNone(parse_swr("?;"))
        self.assertIsNone(parse_swr(""))

    def test_s_units(self):
        self.assertEqual(s_units(-54), "S0")
        self.assertEqual(s_units(-24), "S5")
        self.assertEqual(s_units(0), "S9")
        self.assertEqual(s_units(20), "S9+20")

    def test_freq_text(self):
        self.assertEqual(format_freq(50_323_000), "50.323.000")
        self.assertEqual(format_freq(1_840_500), "1.840.500")
        self.assertEqual(parse_freq("14.074"), 14_074_000)
        self.assertEqual(parse_freq("14074"), 14_074_000)
        self.assertEqual(parse_freq("14074000"), 14_074_000)
        self.assertEqual(parse_freq("14.074.500"), 14_074_500)
        self.assertEqual(parse_freq("7,074.5 kHz"), 7_074_500)
        self.assertIsNone(parse_freq("abc"))

    def test_band_of(self):
        self.assertEqual(band_of(50_323_000), "6")
        self.assertEqual(band_of(14_074_000), "20")
        self.assertIsNone(band_of(11_000_000))


if __name__ == "__main__":
    unittest.main()
