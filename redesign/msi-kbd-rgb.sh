#!/bin/bash
# Set the MSI SteelSeries KLC (USB 1038:113a) per-key RGB to a steady color.
#
# ONE consolidated path, triggered by:
#   - udev, when the *hidraw* node appears (device is ready — see 99-msi-rgb.rules)
#   - the system-sleep resume hook (reinit-msi-steelseries-keyboard.sh)
#
# It uses the stock `msi-perkeyrgb` tool, which sends set_colors() + refresh()
# and activates the lights on its own (no unbind/rebind needed).
#
# HARD RULE (see ~/Projects/gentoo-config/GOTCHAS.md, "Repeated failed HID
# writes crash the USB controller"): the controller wedges after failed
# feature-report writes and only the Battery Reset Hole EC reset recovers it.
# ONE-STRIKE POLICY (2026-07-13): a single HIDSendError means the controller is
# unhealthy — every hard wedge on record was preceded by fail→retry sequences,
# and msi-perkeyrgb's exit code after a prior failure is untrustworthy (exit 0
# with the lights still dark). So:
#   * exactly ONE programming attempt per boot — NO retry loop, DO NOT add one back;
#     that one msi-perkeyrgb transaction contains several ordered HID transfers;
#   * an atomic per-boot claim keeps it at one attempt no matter how many udev
#     triggers arrive (the keyboard exposes several hidraw interfaces);
#   * the settle sleep, not retries, is what wins the enumeration race;
#   * on failure we leave the keyboard DARK (safe, recoverable), never bricked.
#     Exit 75 marks this guarded hardware outcome; the systemd unit accepts only
#     that code so optional lighting cannot make the whole host degraded.
#     Manual recovery after a dark boot with a healthy controller:
#       sudo rmdir /run/msi-kbd-rgb.claimed && sudo systemctl start msi-kbd-rgb
set -u

idVendor="1038"
idProduct="113a"
model="GS75"                                # GS76 Stealth uses the GS75 keymap
conf="${MSI_KBD_CONF:-/etc/msi-kbd-rgb.conf}"
disabled="${MSI_KBD_DISABLED:-/etc/msi-kbd-rgb.disabled}"  # kill switch: present = zero HID writes
claim="${MSI_KBD_CLAIM:-/run/msi-kbd-rgb.claimed}"         # tmpfs: auto-clears each boot
failed="${MSI_KBD_FAILED:-/run/msi-kbd-rgb.failed}"        # tmpfs: one-strike failure latch across resume
sysfs_usb="${MSI_KBD_SYSFS_USB:-/sys/bus/usb/devices}"
tool="${MSI_PERKEYRGB_BIN:-/usr/bin/msi-perkeyrgb}"
settle="${MSI_KBD_SETTLE:-5}"                              # seconds for the controller to become write-ready

# Kill switch, checked before the claim and before any device access, so boot
# (udev) and resume (system-sleep hook) both stay hands-off while it exists.
if [ -e "$disabled" ]; then
    echo "msi-kbd-rgb: disabled by $disabled; not touching the controller" >&2
    exit 0
fi

# One-strike latch: if an earlier attempt in this boot failed, never retry
# (even across suspend/resume) until a fresh boot/EC reset clears tmpfs.
if [ -e "$failed" ]; then
    echo "msi-kbd-rgb: prior HID failure latched at $failed; staying hands-off" >&2
    exit 0
fi

# Desired color: 6 hex digits from non-comment lines in the conf file, else default lavender.
color="cba6f7"
if [ -r "$conf" ]; then
    c="$(sed 's/#.*//' "$conf" | grep -oiE '\b[0-9a-f]{6}\b' | head -n1 | tr '[:upper:]' '[:lower:]')"
    [ -n "$c" ] && color="$c"
fi

# Locate the USB port (e.g. 3-12) BEFORE claiming the boot slot so an early
# invocation prior to enumeration does not burn the one-shot claim.
port=""
for d in "$sysfs_usb"/*/; do
    [ -r "${d}idVendor" ] && [ -r "${d}idProduct" ] || continue
    if [ "$(cat "${d}idVendor")" = "$idVendor" ] && [ "$(cat "${d}idProduct")" = "$idProduct" ]; then
        port="$(basename "$d")"
        break
    fi
done
if [ -z "$port" ]; then
    echo "msi-kbd-rgb: $idVendor:$idProduct not present, nothing to do" >&2
    exit 0
fi

# Atomic single-claim per boot. mkdir is atomic, so exactly one invocation wins
# even when the device's several hidraw interfaces fire the rule near-together.
# This is also the brick guard: exactly one programming transaction per boot.
mkdir "$claim" 2>/dev/null || exit 0

# Settle (NOT write-retries) is what wins the enumeration race: the device can
# be enumerated but not yet ready for feature reports right after `add`.
sleep "$settle"

# One strike. A HIDSendError here means the controller is unhealthy — retrying
# risks the hard wedge (Battery Reset Hole recovery), and a post-failure exit 0
# from msi-perkeyrgb has been observed with the lights still dark, so a retry
# can't even be trusted when it claims success.
if ! "$tool" --model "$model" --id "${idVendor}:${idProduct}" -s "$color"; then
    : > "$failed" 2>/dev/null || true
    echo "msi-kbd-rgb: HID write failed; leaving keyboard dark — controller suspect (one-strike brick guard)" >&2
    echo "msi-kbd-rgb: if lights stay dark after an EC reset + reboot, see GOTCHAS 'Repeated failed HID writes'" >&2
    exit 75
fi

echo "msi-kbd-rgb: set #$color via msi-perkeyrgb (single programming attempt)"
