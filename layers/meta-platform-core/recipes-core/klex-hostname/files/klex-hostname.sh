#!/bin/sh
# Hostname = <prefix from /etc/hostname>-<6 hex digits derived from the device>
# Source of the suffix: SoC serial number, else MAC address, else a random id
# stored in /data. Only a hash is used, the serial number does not get public.
set -eu

ROOT="${KLEX_ROOT:-}" # for tests
ID_FILE="$ROOT/data/klex/device-id"

serial() {
    for f in "$ROOT/sys/firmware/devicetree/base/serial-number" "$ROOT/sys/devices/soc0/serial_number"; do
        [ -r "$f" ] || continue
        value=$(tr -d '\0 \n' < "$f")
        # Some boards report only zeros
        if [ -n "$(printf %s "$value" | tr -d 0)" ]; then
            printf %s "$value"
            return 0
        fi
    done
    return 1
}

mac() {
    for dev in "$ROOT"/sys/class/net/*; do
        # Only real network cards with a permanent address, no USB adapters
        [ -e "$dev/device" ] && [ "$(cat "$dev/addr_assign_type")" = 0 ] || continue
        case "$(readlink -f "$dev/device")" in */usb*) continue ;; esac
        cat "$dev/address"
        return 0
    done
    return 1
}

wait_mac() {
    for _ in 1 2 3 4 5; do
        mac && return 0
        sleep 1
    done
    return 1
}

random_id() {
    if [ ! -s "$ID_FILE" ]; then
        id=$(tr -d '-' < /proc/sys/kernel/random/uuid)
        if ! { mkdir -p "${ID_FILE%/*}" && printf '%s\n' "$id" > "$ID_FILE.tmp" && mv "$ID_FILE.tmp" "$ID_FILE"; } 2>/dev/null; then
            echo "cannot write $ID_FILE, the hostname changes at the next boot" >&2
            printf %s "$id"
            return 0
        fi
    fi
    cat "$ID_FILE"
}

if [ -s "$ID_FILE" ]; then
    seed=$(serial || random_id)
else
    seed=$(serial || wait_mac || random_id)
fi

suffix=$(printf %s "$seed" | sha256sum | cut -c1-6)
name="$(cat "$ROOT/etc/hostname")-$suffix"

if [ -n "$ROOT" ]; then
    echo "$name"
    exit 0
fi

# The rootfs is read-only, so mount the name over /etc/hostname. As a static
# hostname it also takes precedence over a name from DHCP.
mkdir -p /run/klex
echo "$name" > /run/klex/hostname
mount --bind /run/klex/hostname /etc/hostname
echo "$name" > /proc/sys/kernel/hostname
