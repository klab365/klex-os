#!/usr/bin/env bash
# Tests update, confirmation and fallback on a real Raspberry Pi with a dev image:
#   tests/rpi.sh <ip address> <directory> [serial port]
# It overwrites the slots of the device. The directory contains a dev build with
# klex-test-fault (tests/layers): 0.2.0.rugixb, 0.2.0.hash, and the files of
# tests/make_rpi_boot_images.py. Boot images with a wrong signature are only tested if the
# bootloader of the device checks it.
set -euo pipefail
cd "$(dirname "$0")/.."
HOST=$1; Q=$2; TTY=${3:-}
fails=0
step() { printf '\n== %s  (%s)\n' "$*" "$(date +%T)"; }
check() { if [ "$2" = "$3" ]; then echo "PASS  $1"; else echo "FAIL  $1: expected '$2', got '$3'"; fails=$((fails + 1)); fi; }
dev() { ssh -q -o BatchMode=yes -o ConnectTimeout=3 -o ServerAliveInterval=5 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=accept-new \
  -o UserKnownHostsFile="$Q/known-hosts" "root@$HOST" "$@"; }
boot_id() { dev cat /proc/sys/kernel/random/boot_id 2>/dev/null || true; }
version() { dev 'sed -n s/^IMAGE_VERSION=//p /etc/os-release' 2>/dev/null || echo unreachable; }
groups_now() { dev 'rugix-ctrl system info | cat' 2>/dev/null | sed 's/.*"activeGroup":"\(.\)","defaultGroup":"\(.\)".*/\1\2/'; }
other() { if [ "$1" = a ]; then echo b; else echo a; fi; }
wait_reboot() {
  local id
  for _ in $(seq 150); do
    id=$(boot_id); if [ -n "$id" ] && [ "$id" != "$1" ]; then return 0; fi; sleep 2
  done
  echo "FAIL  the device did not come back"; exit 1
}
install() { # reboot mode
  dev 'cat > /data/update.rugixb' < "$Q/0.2.0.rugixb"
  dev "rugix-ctrl update install --reboot $1 --bundle-hash $(cat "$Q/0.2.0.hash") /data/update.rugixb" > "$Q/install.log" 2>&1
}
if [ -n "$TTY" ]; then
  : > "$Q/serial.log"
  python3 -I - "$TTY" "$Q/serial.log" <<'PY' &
import os, sys, termios
fd = os.open(sys.argv[1], os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
a = termios.tcgetattr(fd)
a[0] = a[1] = a[3] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[4] = a[5] = termios.B115200
termios.tcsetattr(fd, termios.TCSANOW, a); os.set_blocking(fd, True)
with open(sys.argv[2], "ab", 0) as log:
    while True:
        log.write(os.read(fd, 4096))
PY
  logger=$!; trap 'kill $logger 2>/dev/null || true' EXIT
fi
size() { if [ -n "$TTY" ]; then wc -c < "$Q/serial.log"; else echo 0; fi; }
started() { tail -c "+$1" "$Q/serial.log" | grep -ao 'root=/dev/mmcblk0p[45]' | sed 's/.*p4/a/;s/.*p5/b/' | tr -d '\n'; }

now=$(groups_now); check "active slot is confirmed" "${now%?}${now%?}" "$now"
old=$(version); dev 'echo x > /data/kept; rm -rf /data/test'

step "Restart without confirmation"
A=${now%?}; B=$(other "$A"); b=$(boot_id); install yes || true; wait_reboot "$b"
check "new version runs" 0.2.0 "$(version)"
check "not confirmed yet" "$B$A" "$(groups_now)"
b=$(boot_id); dev 'systemctl --no-block stop klex-boot-confirm; systemctl reboot' || true; wait_reboot "$b"
check "back to the old version" "$old $A$A" "$(version) $(groups_now)"

step "Healthy update"
b=$(boot_id); install yes || true; wait_reboot "$b"; sleep 45
check "confirmed automatically" "0.2.0 $B$B" "$(version) $(groups_now)"
check "data is kept" x "$(dev cat /data/kept)"
b=$(boot_id); dev systemctl reboot || true; wait_reboot "$b"
check "stays after another restart" "$B$B" "$(groups_now)"

# From here on, the new slot is confirmed and the other one is broken in different ways
A=$B; B=$(other "$A")
if [ "$B" = a ]; then BOOT=2 SYSTEM=4; else BOOT=3 SYSTEM=5; fi
break_other() { # title, command after the update was written, expected in the log of the device
  step "$1"
  local b s t; install no; dev "$2; sync"
  s=$(size); b=$(boot_id); t=$(date +%s)
  dev 'rugix-ctrl system reboot --spare' >/dev/null 2>&1 || true; wait_reboot "$b"
  # The first contact could be the broken system that still runs
  for _ in $(seq 60); do [ "$(groups_now)" = "$A$A" ] && break; sleep 3; done
  check "back in the confirmed slot" "0.2.0 $A$A" "$(version) $(groups_now)"
  echo "      after $(($(date +%s) - t)) seconds"
  if [ -n "$TTY" ] && [ -n "$3" ]; then check "the broken slot was started" "$3" "$(started "$s")"; fi
  dev 'rm -rf /data/test'
}
break_other "Crashing service" 'mkdir -p /data/test; echo crash > /data/test/fault' "$B$A"
check "reason is in the log" ok "$(dev 'journalctl --no-pager -u klex-boot-confirm' | grep -c 'not healthy.*klex-test-fault.service' >/dev/null && echo ok)"
break_other "Frozen system" 'mkdir -p /data/test; echo freeze > /data/test/fault' "$B$A"
break_other "Changed system" "printf changed | dd of=/dev/mmcblk0p$SYSTEM bs=1 seek=1144 2>/dev/null" "$B$A"
boot_image() { # title, image
  dev 'cat > /data/boot.gz' < "$Q/$2.img.gz"
  break_other "$1" "gunzip -c /data/boot.gz > /dev/mmcblk0p$BOOT; rm /data/boot.gz" "$A"
}
boot_image "Kernel that freezes at once" frozen
if [ "$(dev 'hexdump -e "1/1 \"%02x\"" /proc/device-tree/chosen/bootloader/signed' 2>/dev/null | tr -d 0)" != "" ]; then
  boot_image "Kernel signed with another key" wrong-key
  boot_image "Kernel without signature" unsigned
else
  echo "SKIP  signatures, the bootloader of this device does not check them"
fi
break_other "Empty boot partition" "dd if=/dev/zero of=/dev/mmcblk0p$BOOT bs=1M count=64 2>/dev/null" "$A"

echo
if [ "$fails" -gt 0 ]; then echo "$fails checks FAILED"; exit 1; fi
echo "All checks passed"
