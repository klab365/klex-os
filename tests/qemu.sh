#!/usr/bin/env bash
# Builds the example product twice as prod build, starts it in QEMU and tests
# update, confirmation and fallback. Call it with: mise run test:qemu
# All files including the generated test keys are in build/qemu.
set -euo pipefail
cd "$(dirname "$0")/.."
Q=build/qemu
PORT=${KLEX_QEMU_SSH_PORT:-2222}
DEPLOY=/v/build/tmp/deploy/images/qemuarm64
mkdir -p "$Q"

fails=0
step() { printf '\n== %s\n' "$*"; }
check() { # title expected actual
  if [ "$2" = "$3" ]; then echo "PASS  $1"; else echo "FAIL  $1: expected '$2', got '$3'"; fails=$((fails + 1)); fi
}
dev() { ssh -q -i "$Q/ssh" -p "$PORT" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=3 -o StrictHostKeyChecking=no \
  -o UserKnownHostsFile=/dev/null root@127.0.0.1 "$@"; }
volume() { podman run --rm -i --user root -v "$KLEX_VOL_WORK:/v:ro" -v "$PWD/$Q:/q" --entrypoint "$1" "$KAS_CONTAINER_IMAGE" "${@:2}"; }
boot_id() { dev cat /proc/sys/kernel/random/boot_id 2>/dev/null || true; }
version() { dev 'sed -n s/^IMAGE_VERSION=//p /etc/os-release' 2>/dev/null || echo unreachable; }
groups() { dev rugix-ctrl system info 2>/dev/null | sed 's/.*"activeGroup":"\(.\)","defaultGroup":"\(.\)".*/\1\2/'; }
wait_reboot() { # old boot id, waits until the device runs with another one
  local id
  for _ in $(seq 90); do
    id=$(boot_id)
    if [ -n "$id" ] && [ "$id" != "$1" ]; then return 0; fi
    sleep 2
  done
  echo "device did not come back, see $Q/serial.log" >&2; exit 1
}
install() { dev "cat > /data/update.rugixb" < "$Q/$1"; dev "rugix-ctrl update install --reboot $2 /data/update.rugixb" >"$Q/install.log" 2>&1; }

qemu_pid=
stop_qemu() { if [ -n "$qemu_pid" ]; then kill "$qemu_pid" 2>/dev/null || true; wait "$qemu_pid" 2>/dev/null || true; qemu_pid=; fi; }
start_qemu() {
  KLEX_QEMU_SSH_PORT=$PORT tests/qemu-vm.sh "$Q" -serial "file:$Q/serial.log" >"$Q/qemu.log" 2>&1 &
  qemu_pid=$!
}
trap stop_qemu EXIT

step "Keys"
for ca in platform other; do
  [ ! -f "$Q/$ca.crt" ] || continue
  openssl ecparam -name prime256v1 -genkey -noout -out "$Q/$ca-ca.key"
  openssl req -x509 -new -sha256 -key "$Q/$ca-ca.key" -out "$Q/$ca-ca.crt" -days 3650 -subj "/CN=klex test $ca CA"
  openssl ecparam -name prime256v1 -genkey -noout -out "$Q/$ca.key"
  openssl req -new -sha256 -key "$Q/$ca.key" -out "$Q/$ca.csr" -subj "/CN=klex test $ca"
  printf 'basicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nextendedKeyUsage=codeSigning\n' > "$Q/$ca.ext"
  openssl x509 -req -sha256 -in "$Q/$ca.csr" -CA "$Q/$ca-ca.crt" -CAkey "$Q/$ca-ca.key" -CAcreateserial \
    -out "$Q/$ca.crt" -days 365 -extfile "$Q/$ca.ext" 2>/dev/null
done
[ -f "$Q/ssh" ] || ssh-keygen -q -t ed25519 -N '' -C klex-test -f "$Q/ssh"

for v in 0.1.0 0.2.0; do
  step "Prod build $v"
  cat > "$Q/test-$v.yml" <<YML
header:
  version: 14
  includes:
    - examples/qemuarm/kas.yml
local_conf_header:
  zz-test: |
    KLEX_PRODUCT_VERSION:forcevariable = "$v"
    KLEX_UPDATE_CERT = "/repo/$Q/platform-ca.crt"
    KLEX_PUB_KEY:forcevariable = "$(cat "$Q/ssh.pub")"
YML
  if ! mise run kas build "$Q/test-$v.yml" >"$Q/build-$v.log" 2>&1; then
    grep -E 'ERROR|FAIL' "$Q/build-$v.log" | cut -c1-300 | tail; exit 1
  fi
  if [ "$v" = 0.1.0 ]; then
    volume cat "$DEPLOY/example-image-prod-qemuarm64.rootfs.wic" > "$Q/disk.img"
    volume cat "$DEPLOY/u-boot.bin" > "$Q/flash0.img"
  else
    volume cat "$DEPLOY/example-image-prod-qemuarm64.rootfs.rugixb" > "$Q/unsigned.rugixb"
  fi
done
rm -f "$Q/platform.rugixb" "$Q/other.rugixb"
volume sh -euc 'b=$(find /v/build/tmp/work/*/rugix-bundler-native /v/build/tmp/sysroots-components -name rugix-bundler -type f | head -n 1)
  for k in platform other; do "$b" signatures sign /q/unsigned.rugixb "/q/$k.crt" "/q/$k.key" "/q/$k.rugixb"; done'
rm -f "$Q/flash1.img"
truncate -s 6G "$Q/disk.img"; truncate -s 64M "$Q/flash0.img" "$Q/flash1.img"

step "First start"
start_qemu; wait_reboot none
check "version" 0.1.0 "$(version)"
check "active and confirmed slot" aa "$(groups)"
check "rootfs is read-only" ro "$(dev 'grep " / " /proc/mounts | cut -d" " -f4 | cut -d, -f1')"
check "/data is writable" ok "$(dev 'echo x > /data/test && echo ok')"
check "watchdog is active" 30s "$(dev 'systemctl show -p RuntimeWatchdogUSec --value')"
check "no root password" '*' "$(dev 'grep ^root: /etc/shadow | cut -d: -f2')"
check "no login without a key" denied "$(ssh -q -p "$PORT" -o PubkeyAuthentication=no -o BatchMode=yes -o StrictHostKeyChecking=no \
  -o UserKnownHostsFile=/dev/null root@127.0.0.1 echo open 2>/dev/null || echo denied)"
sleep 5
check "no failed units" "" "$(dev 'systemctl --failed --plain --no-legend')"
identity() { dev 'hostname; cat /etc/machine-id'; ssh-keyscan -t rsa -p "$PORT" 127.0.0.1 2>/dev/null | cut -d' ' -f3; }
id1=$(identity)
echo "$id1" | cut -c1-60

step "Rejected updates"
for k in unsigned other; do
  if install $k.rugixb yes; then r=installed; else r=rejected; fi
  check "bundle: $k" rejected "$r"
done

step "Restart without confirmation"
b=$(boot_id); install platform.rugixb yes || true; wait_reboot "$b"
check "new version runs" 0.2.0 "$(version)"
check "not confirmed yet" ba "$(groups)"
b=$(boot_id); dev 'systemctl --no-block stop klex-boot-confirm; systemctl reboot' || true; wait_reboot "$b"
check "back to the old version" 0.1.0 "$(version)"

step "Healthy update"
b=$(boot_id); install platform.rugixb yes || true; wait_reboot "$b"; sleep 45
check "confirmed automatically" bb "$(groups)"
check "same identity after the update" "$id1" "$(identity)"
check "data is kept" x "$(dev cat /data/test)"

# From here on, B is confirmed and A is broken in different ways
break_a() { # title command (slot A is mounted at /run/a)
  step "$1"
  install platform.rugixb no
  dev "mkdir -p /run/a && mount /dev/vda2 /run/a && cd /run/a && { $2; }; cd /; umount /run/a && fw_setenv rugix_boot_spare 1"
  local size b; size=$(wc -c < "$Q/serial.log"); b=$(boot_id)
  dev 'sync; systemctl reboot' || true
  for _ in $(seq 100); do
    if [ "$(tail -c "+$size" "$Q/serial.log" | grep -ac 'klex-os: booting')" -ge 2 ]; then break; fi; sleep 2
  done
  wait_reboot "$b"
  check "slot A was tried first" 2 "$(tail -c "+$size" "$Q/serial.log" | sed -n 's/.*klex-os: booting partition \(.\).*/\1/p' | head -n 1)"
  check "back in the confirmed slot" bb "$(groups)"
}
unit() { echo "printf '[Service]\nExecStart=$1\n' > etc/systemd/system/broken.service; mkdir -p etc/systemd/system/multi-user.target.wants; ln -s ../broken.service etc/systemd/system/multi-user.target.wants/"; }
break_a "Broken kernel" 'dd if=/dev/zero of=boot/Image bs=1M count=4 2>/dev/null'
# An arm64 image with a valid header and one instruction: jump to itself
break_a "Kernel freezes at once" "{ printf '\\000\\000\\000\\024'; dd if=/dev/zero bs=1 count=12; printf '\\000\\020\\000\\000'; dd if=/dev/zero bs=1 count=36; printf 'ARM\\144'; dd if=/dev/zero bs=1 count=4036; } 2>/dev/null > boot/Image.new && mv boot/Image.new \$(readlink -f boot/Image)"
break_a "Missing init" 'rm usr/lib/systemd/systemd'
break_a "Crashing service" "$(unit /bin/false)"
check "reason is in the log" ok "$(dev 'journalctl --no-pager -u klex-boot-confirm' | grep -q 'not healthy.*failed units: broken.service' && echo ok)"
# systemd freezes after a crash, only the watchdog helps then
break_a "Frozen system" "$(unit "/bin/sh -c \"sleep 5; kill -SEGV 1\"")"

step "Damaged U-Boot environment"
for copy in 0 1; do
  # Both copies are current after two writes
  dev 'fw_setenv klex_test 1; fw_setenv klex_test 2; sync'
  kill "$qemu_pid"; wait "$qemu_pid" 2>/dev/null || true
  dd if=/dev/zero of="$Q/flash1.img" bs=262144 seek=$copy count=1 conv=notrunc 2>/dev/null
  start_qemu; wait_reboot none
  check "copy $copy destroyed, slot is remembered" bb "$(groups)"
done

step "Power loss during an update"
dev "cat > /data/update.rugixb" < "$Q/platform.rugixb"
dev 'rugix-ctrl update install /data/update.rugixb' >/dev/null 2>&1 &
sleep 0.7; kill -9 "$qemu_pid"; wait "$qemu_pid" 2>/dev/null || true; start_qemu; wait_reboot none
check "confirmed slot still runs" bb "$(groups)"
check "data is kept" x "$(dev cat /data/test)"

echo
if [ "$fails" -gt 0 ]; then echo "$fails checks FAILED"; exit 1; fi
echo "All checks passed"
