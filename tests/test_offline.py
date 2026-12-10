"""Offline, hardware-free unit tests for msi_perkeyrgb.

These tests must NEVER open a USB or hidraw device.
"""

import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

from msi_perkeyrgb import main as cli_main
from msi_perkeyrgb import msiprotocol


class TestProtocol(unittest.TestCase):
    def test_key_colors_packet_length_and_framing(self) -> None:
        pkt = msiprotocol.make_key_colors_packet("alphanum", {4: [0xCB, 0xA6, 0xF7]})
        self.assertEqual(len(pkt), 524)
        self.assertEqual(pkt[:4], [0x0E, 0x00, 0x2A, 0x00])
        self.assertEqual(pkt[4:16], [0xCB, 0xA6, 0xF7, 0, 0, 0, 0, 0, 0, 1, 0, 4])
        self.assertEqual(pkt[-2:], [0x08, 0x39])

    def test_refresh_packet(self) -> None:
        pkt = msiprotocol.make_refresh_packet()
        self.assertEqual(len(pkt), 64)
        self.assertEqual(pkt[0], 0x09)
        self.assertEqual(pkt[1:], [0x00] * 63)


class TestCliNoHardwareTouch(unittest.TestCase):
    def test_no_action_flag_never_opens_keyboard(self) -> None:
        buf = io.StringIO()
        with (
            mock.patch("sys.argv", ["msi-perkeyrgb", "--model", "GS75"]),
            mock.patch.object(cli_main, "MSI_Keyboard") as mock_kb,
            redirect_stdout(buf),
        ):
            cli_main.main()
        mock_kb.assert_not_called()
        self.assertIn("Nothing to do", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
