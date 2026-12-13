from time import sleep
from os.path import exists
import ctypes as ct
import platform
import re
import shutil
import subprocess
from .hidapi_types import set_hidapi_types

DELAY = 0.01


def _find_tool(name):
    found = shutil.which(name)
    if found:
        return found
    for prefix in ("/usr/sbin", "/sbin", "/usr/bin", "/bin"):
        candidate = "%s/%s" % (prefix, name)
        if exists(candidate):
            return candidate
    return None


def _select_hidapi_candidates(ldconfig_output):
    """Return existing libhidapi-libusb paths, preferring the current Python bitness."""
    is_64bit = platform.architecture()[0] == "64bit"
    preferred = []
    fallback = []
    for line in ldconfig_output.splitlines():
        match = re.search(r"(/.*libhidapi-libusb\.so\S*)", line)
        if not match:
            continue
        path = match.group(1)
        if not exists(path):
            continue
        line_is_64 = "64" in line or "x86-64" in line or "aarch64" in line
        if line_is_64 == is_64bit:
            preferred.append(path)
        else:
            fallback.append(path)
    return preferred + fallback


class HIDLibraryError(Exception):
    pass


class HIDNotFoundError(Exception):
    pass


class HIDOpenError(Exception):
    pass


class HIDSendError(Exception):
    pass


class HID_Keyboard:

    def __init__(self, usb_id):

        # Locating HIDAPI library
        ldconfig_bin = _find_tool("ldconfig")
        if not ldconfig_bin:
            raise HIDLibraryError("Cannot run ldconfig to locate the hidapi library")
        try:
            s = subprocess.check_output([ldconfig_bin, "-p"], text=True, stderr=subprocess.DEVNULL)
        except OSError as e:
            raise HIDLibraryError("Failed to run ldconfig: %s" % e) from e

        candidates = _select_hidapi_candidates(s)
        if not candidates:
            raise HIDLibraryError("Cannot locate the hidapi library")

        # Loading HIDAPI library (skipping wrong-ELFCLASS entries on multilib hosts)
        self._hidapi = None
        last_err = None
        for lib_path in candidates:
            try:
                self._hidapi = ct.cdll.LoadLibrary(lib_path)
                break
            except OSError as e:
                last_err = e
        if self._hidapi is None:
            raise HIDLibraryError("Cannot load hidapi library: %s" % last_err) from last_err

        set_hidapi_types(self._hidapi)

        # Checking if the USB device corresponding to the keyboard exists
        vid, pid = usb_id
        vid_str = hex(vid)[2:].zfill(4)
        pid_str = hex(pid)[2:].zfill(4)
        id_str = vid_str + ":" + pid_str
        lsusb_bin = _find_tool("lsusb")
        if lsusb_bin:
            try:
                s = subprocess.check_output([lsusb_bin], text=True, stderr=subprocess.DEVNULL)
            except OSError as e:
                raise HIDLibraryError("Failed to run lsusb: %s" % e) from e
            if s.find(id_str) == -1:
                raise HIDNotFoundError

        self._device = self._hidapi.hid_open(vid, pid, ct.c_wchar_p(0))

        if self._device is None:
            self._hidapi.hid_exit()
            raise HIDOpenError

    def close(self):
        """Release the HID interface and let hidapi reattach its kernel driver."""
        if self._device is None:
            return

        device = self._device
        self._device = None
        self._hidapi.hid_close(device)
        self._hidapi.hid_exit()

    def send_feature_report(self, data):
        if self._device is None:
            raise HIDSendError("HID device is closed.")
        ret = self._hidapi.hid_send_feature_report(self._device, bytes(data), len(data))
        sleep(DELAY)  # The RGB controller derps if commands are sent too fast.

        if ret == -1 or ret != len(data):
            raise HIDSendError("HIDAPI returned error upon sending feature report to keyboard.")

    def send_output_report(self, data):
        if self._device is None:
            raise HIDSendError("HID device is closed.")
        ret = self._hidapi.hid_write(self._device, bytes(data), len(data))
        sleep(DELAY)

        if ret == -1 or ret != len(data):
            raise HIDSendError("HIDAPI returned error upon sending output report to keyboard.")
