"""Offline tests for the public codec with synthetic keys."""

import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "custom_components/tuya_rgbcct_8002/beacon_codec.py"
spec = importlib.util.spec_from_file_location("beacon_codec", path)
codec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(codec)


class CodecTests(unittest.TestCase):
    def test_power_pair(self):
        key, mask = bytes(range(16)), bytes(range(16, 32))
        header = codec.frame_header(0x1234, 0x5678, 4)
        on = codec.encode(header, codec.power_dp(True), key, mask)
        off = codec.encode(header, codec.power_dp(False), key, mask)
        self.assertEqual((on[13], off[13]), (0x33, 0xD6))
        self.assertEqual(codec.verify_power_pair(on, off, key), mask)
        with self.assertRaises(ValueError):
            codec.verify_power_pair(on, off, bytes(16))

    def test_arbitrary_parameters(self):
        key, mask = bytes(range(16)), bytes(range(16, 32))
        header = codec.frame_header(0x1234, 0x5678, 5)
        color = codec.color_dp(161, 133, 72)
        self.assertEqual(color.hex(), "0b040085483f")
        self.assertEqual(codec.decode(codec.encode(header, color, key, mask), key, mask), color.ljust(16, b"\0"))
        self.assertEqual(codec.white_dps(255, 6500, 2700, 6500), (bytes.fromhex("0324000003e8"), bytes.fromhex("0424000003e8")))

    def test_sequence_rollover(self):
        self.assertEqual(codec.later_sequence(0xFFFF, 0), 0)
        self.assertEqual(codec.later_sequence(0, 0xFFFF), 0)
