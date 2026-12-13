"""Offline, hardware-free unit tests for msi_perkeyrgb.

These tests must NEVER open a USB or hidraw device.
"""

import io
import os
import pathlib
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from msi_perkeyrgb import config as rgb_config
from msi_perkeyrgb import hidapi_types
from msi_perkeyrgb import hidapi_wrapping
from msi_perkeyrgb import main as cli_main
from msi_perkeyrgb import msi_keyboard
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

    def test_set_color_all_skips_zero_padding_keycodes(self) -> None:
        sent = []
        kb = object.__new__(msi_keyboard.MSI_Keyboard)
        kb._hid_keyboard = mock.Mock()
        kb._hid_keyboard.send_feature_report.side_effect = sent.append
        kb.set_color_all([0, 0, 0])
        self.assertEqual(len(sent), 4)
        for pkt in sent:
            # Every 12-byte slot in the 42-slot payload (offsets 4..508) must
            # either be empty padding or carry a non-zero keycode at slot[11].
            for off in range(4, 4 + 42 * 12, 12):
                slot = pkt[off : off + 12]
                if slot[9] == 1:
                    self.assertNotEqual(slot[11], 0, "active slot must not use keycode 0x00")


class TestConfigAndSafety(unittest.TestCase):
    def setUp(self) -> None:
        self.keymap = msi_keyboard.MSI_Keyboard.get_model_keymap("GS75")

    def test_config_parse_error_inherits_config_error(self) -> None:
        with self.assertRaises(rgb_config.ConfigError):
            rgb_config.load_steady("not-a-color", self.keymap)

    def test_parse_color_accepts_uppercase_hex(self) -> None:
        self.assertEqual(rgb_config.parse_color("CBA6F7"), [0xCB, 0xA6, 0xF7])

    def test_parse_config_handles_blank_lines_crlf_tabs_and_short_lines(self) -> None:
        buf = io.StringIO("\r\n   \r\n# comment\r\nall\tsteady\tCBA6F7\r\n")
        colors_map, warnings = rgb_config.parse_config(buf, self.keymap)
        self.assertEqual(warnings, [])
        self.assertEqual(colors_map["fn"], [0xCB, 0xA6, 0xF7])

        with self.assertRaises(rgb_config.ConfigParseError):
            rgb_config.parse_config(io.StringIO("all steady\n"), self.keymap)

    def test_load_config_stdin_does_not_close_stdin(self) -> None:
        fake_stdin = io.StringIO("all steady cba6f7\n")
        with mock.patch("sys.stdin", fake_stdin):
            rgb_config.load_config("-", self.keymap)
        self.assertFalse(fake_stdin.closed)

    def test_hidapi_types_sets_serial_restype_without_clobbering_symbol(self) -> None:
        fake = mock.MagicMock()
        orig_sym = fake.hid_get_serial_number_string
        hidapi_types.set_hidapi_types(fake)
        self.assertIs(fake.hid_get_serial_number_string, orig_sym)
        self.assertIsNotNone(fake.hid_get_serial_number_string.restype)

    def test_closed_hid_keyboard_refuses_reports(self) -> None:
        hid = object.__new__(hidapi_wrapping.HID_Keyboard)
        hid._device = None
        hid._hidapi = mock.Mock()
        with self.assertRaises(hidapi_wrapping.HIDSendError):
            hid.send_feature_report(b"\x00" * 64)
        with self.assertRaises(hidapi_wrapping.HIDSendError):
            hid.send_output_report(b"\x00" * 64)
        hid._hidapi.hid_send_feature_report.assert_not_called()
        hid._hidapi.hid_write.assert_not_called()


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

    def test_invalid_inputs_fail_before_opening_keyboard(self) -> None:
        for argv in [
            ["msi-perkeyrgb", "--model", "GS75", "-s", "zzzzzz"],
            ["msi-perkeyrgb", "--model", "GS75", "-p", "nonexistent-preset"],
            ["msi-perkeyrgb", "--model", "GS75", "-c", "/nonexistent/path.conf"],
        ]:
            buf = io.StringIO()
            with (
                mock.patch("sys.argv", argv),
                mock.patch.object(cli_main, "MSI_Keyboard") as mock_kb,
                redirect_stdout(buf),
            ):
                mock_kb.get_model_presets = msi_keyboard.MSI_Keyboard.get_model_presets
                mock_kb.get_model_keymap = msi_keyboard.MSI_Keyboard.get_model_keymap
                with self.assertRaises(SystemExit) as cm:
                    cli_main.main()
            self.assertEqual(cm.exception.code, 1)
            mock_kb.assert_not_called()


class TestRedesignScriptOffline(unittest.TestCase):
    def test_conf_ignores_comments_lowercases_hex_and_latches_failure(self) -> None:
        repo_root = pathlib.Path(__file__).resolve().parents[1]
        script = repo_root / "redesign" / "msi-kbd-rgb.sh"
        with tempfile.TemporaryDirectory() as tmp:
            t = pathlib.Path(tmp)
            conf = t / "conf"
            conf.write_text("# feedback facade deadbe\nCBA6F7 # lavender\n")
            sysfs = t / "sysfs"
            dev = sysfs / "3-12"
            dev.mkdir(parents=True)
            (dev / "idVendor").write_text("1038\n")
            (dev / "idProduct").write_text("113a\n")
            args_log = t / "args.log"
            stub = t / "stub-tool"
            stub.write_text(f"#!/bin/sh\necho \"$@\" > {args_log}\nexit 0\n")
            stub.chmod(0o755)
            claim = t / "claimed"
            failed = t / "failed"
            env = {
                **os.environ,
                "MSI_KBD_CONF": str(conf),
                "MSI_KBD_DISABLED": str(t / "disabled"),
                "MSI_KBD_CLAIM": str(claim),
                "MSI_KBD_FAILED": str(failed),
                "MSI_KBD_SYSFS_USB": str(sysfs),
                "MSI_PERKEYRGB_BIN": str(stub),
                "MSI_KBD_SETTLE": "0",
            }
            res = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("-s cba6f7", args_log.read_text())

            # Failure writes the one-strike latch and blocks subsequent attempts even if claim clears.
            claim.rmdir()
            stub.write_text("#!/bin/sh\nexit 1\n")
            res2 = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(res2.returncode, 75)
            self.assertTrue(failed.exists())

            claim.rmdir()
            stub.write_text(f"#!/bin/sh\necho retried > {args_log}\nexit 0\n")
            args_log.unlink()
            res3 = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(res3.returncode, 0)
            self.assertFalse(args_log.exists(), "latched failure must prevent retries")


if __name__ == "__main__":
    unittest.main()
