#!/bin/sh
# Re-apply the MSI keyboard RGB after resume from sleep.
# Honors the kill switch and one-strike failure latch, and serializes through
# msi-kbd-rgb.service so resume cannot delete an active udev claim mid-settle
# and race concurrent HID writes.
case "$1" in
    post)
        [ -e /etc/msi-kbd-rgb.disabled ] && exit 0
        [ -e /run/msi-kbd-rgb.failed ] && exit 0
        if command -v systemctl >/dev/null 2>&1; then
            systemctl is-active --quiet msi-kbd-rgb.service && exit 0
            rm -rf /run/msi-kbd-rgb.claimed
            systemctl start --no-block msi-kbd-rgb.service
        else
            rm -rf /run/msi-kbd-rgb.claimed
            /usr/local/sbin/msi-kbd-rgb.sh
        fi
        ;;
esac
