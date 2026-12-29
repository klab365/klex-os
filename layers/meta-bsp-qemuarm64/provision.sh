#!/usr/bin/env bash
# Loads an image onto the board, here a virtual QEMU disk in build/qemu-run. Called
# by "klex provision", which selects the image, asks and compares the result. The
# commands are described in cli/klexcli/provision.py.
set -euo pipefail
disk=$KLEX_PROJECT/build/qemu-run

case "$1" in
find)
  printf 'qemu\tVirtual QEMU disk, 6 GB\n'
  ;;
write)
  if pgrep -f "file=$disk/disk.img|file=build/qemu-run/disk.img" >/dev/null; then
    echo "QEMU is running, quit it first (Ctrl-A, then X)" >&2
    exit 1
  fi
  mkdir -p "$disk"
  rm -f "$disk/image" "$disk/flash1.img"
  cp "$3" "$disk/disk.img"
  cp u-boot.bin "$disk/flash0.img"
  truncate -s 6G "$disk/disk.img"
  truncate -s 64M "$disk/flash0.img" "$disk/flash1.img"
  basename "$PWD" > "$disk/image"
  ;;
read)
  head -c "$3" "$disk/disk.img"
  ;;
*)
  exit 2
  ;;
esac
