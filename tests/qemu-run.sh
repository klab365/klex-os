#!/usr/bin/env bash
# Starts the last dev build of the QEMU example with a console, see mise run qemu.
# The disk is kept until a new dev image has been built.
set -euo pipefail
cd "$(dirname "$0")/.."
Q=build/qemu-run
DEPLOY=/v/build/tmp/deploy/images/qemuarm64
IMAGE=example-image-dev-qemuarm64.rootfs.wic
mkdir -p "$Q"
volume() { podman run --rm --user root -v "$KLEX_VOL_WORK:/v:ro" --entrypoint "$1" "$KAS_CONTAINER_IMAGE" "${@:2}"; }

# A prod build, e.g. of test:qemu, removes the dev image. The disk still works then.
current=$(cat "$Q/image" 2>/dev/null || true)
name=$(volume readlink "$DEPLOY/$IMAGE" || true)
if [ -z "$name" ] && { [ -z "$current" ] || [ "${1:-}" = "--reset" ]; }; then
  echo "No dev image found, build it first: mise run kas build examples/qemuarm/dev.yml" >&2; exit 1
fi
if [ -n "$name" ] && { [ "${1:-}" = "--reset" ] || [ "$name" != "$current" ]; }; then
  echo "Creating a new disk from $name"
  rm -f "$Q/image" "$Q/flash1.img"
  volume cat "$DEPLOY/$IMAGE" > "$Q/disk.img"
  volume cat "$DEPLOY/u-boot.bin" > "$Q/flash0.img"
  truncate -s 6G "$Q/disk.img"; truncate -s 64M "$Q/flash0.img" "$Q/flash1.img"
  echo "$name" > "$Q/image"
fi
cat <<TXT
Quit:  Ctrl-A, then X
SSH:   ssh -p ${KLEX_QEMU_SSH_PORT:-2222} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1

TXT
exec tests/qemu-vm.sh "$Q" -serial mon:stdio
