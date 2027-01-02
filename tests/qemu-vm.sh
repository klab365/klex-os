#!/usr/bin/env bash
# Starts QEMU with the files in a directory: qemu-vm.sh <dir> [qemu options]
# Used by "mise run qemu" and "mise run test:qemu".
set -euo pipefail
dir=$1; shift
command -v qemu-system-aarch64 >/dev/null || { echo "qemu-system-aarch64 is missing (macOS: brew install qemu)" >&2; exit 1; }

accel=(-accel tcg -cpu cortex-a57)
if [ "$(uname -sm)" = "Darwin arm64" ]; then accel=(-accel hvf -cpu host); fi
if [ "$(uname -sm)" = "Linux aarch64" ] && [ -w /dev/kvm ]; then accel=(-accel kvm -cpu host); fi

# SSH is on KLEX_QEMU_SSH_PORT, port 8080 of the device on the port after it, 8090 on the third one.
# flash0 is U-Boot, flash1 its environment. The PCI address of the watchdog is
# used in kas/bsp/qemuarm64.yml.
exec qemu-system-aarch64 -machine virt "${accel[@]}" -smp 4 -m 1024 -display none \
  -drive "if=pflash,format=raw,file=$dir/flash0.img,readonly=on" \
  -drive "if=pflash,format=raw,file=$dir/flash1.img" \
  -drive "if=none,id=d,format=raw,file=$dir/disk.img" -device virtio-blk-pci,drive=d \
  -netdev "user,id=n,hostfwd=tcp:127.0.0.1:${KLEX_QEMU_SSH_PORT:-2222}-:22,hostfwd=tcp:127.0.0.1:$((${KLEX_QEMU_SSH_PORT:-2222} + 1))-:8080,hostfwd=tcp:127.0.0.1:$((${KLEX_QEMU_SSH_PORT:-2222} + 3))-:8090" -device virtio-net-pci,netdev=n \
  -device i6300esb,addr=0x10 -action watchdog=reset "$@"
