#!/usr/bin/env bash
# Starts the newest dev image of the QEMU example with a console, see mise run qemu.
# The disk is kept until there is a newer image.
set -euo pipefail
cd "$(dirname "$0")/.."
Q=build/qemu-run

newest=$(find build/images -maxdepth 1 -name 'example-qemuarm-*-klex-qemuarm64-dev' 2>/dev/null | xargs -r ls -td | head -n 1)
if [ -z "$newest" ]; then
  echo "No dev image found, build it first: ./klex build examples/qemuarm/dev.yml" >&2; exit 1
fi
if [ "${1:-}" = "--reset" ] || [ ! -e "$Q/image" ] || [ "$newest/image.json" -nt "$Q/image" ]; then
  ./klex provision examples/qemuarm/dev.yml --image dev --yes
fi
cat <<TXT
Quit:  Ctrl-A, then X
SSH:   ssh -p ${KLEX_QEMU_SSH_PORT:-2222} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1

TXT
exec tests/qemu-vm.sh "$Q" -serial mon:stdio
