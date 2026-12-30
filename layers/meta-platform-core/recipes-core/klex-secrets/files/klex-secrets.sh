#!/bin/sh
# Moves the secrets of klex provision to /data/klex/secrets. They are in the last MiB of
# the config partition, behind its file system, see cli/klexcli/secrets.py. After a power
# loss it starts again, the place is only overwritten when everything is stored.
set -eu

PART=@PART@
OFFSET=15 # MiB
TARGET=/data/klex/secrets
NEW=/data/klex/secrets.new

header=$(dd if=$PART bs=512 skip=$((OFFSET * 2048)) count=1 2>/dev/null | tr -d '\0')
case "$header" in "klex-secrets 1 "*) ;; *) exit 0 ;; esac
# shellcheck disable=SC2086
set -- $header
size=$3 sum=$4

# Not only for root, services have their own directories in it
mkdir -p "${TARGET%/*}"
umask 077
rm -rf "$NEW"
mkdir -p "$TARGET" "$NEW/files"
chmod 0700 "$TARGET"
dd if=$PART bs=512 skip=$((OFFSET * 2048 + 1)) count=$(((size + 511) / 512)) 2>/dev/null > "$NEW/tar"
if [ "$(sha256sum < "$NEW/tar" | cut -d' ' -f1)" != "$sum" ]; then
    rm -rf "$NEW"
    echo "the secrets in $PART are damaged, load the device again" >&2
    exit 1
fi
tar -xof "$NEW/tar" -C "$NEW/files"
for file in "$NEW"/files/*; do
    [ -f "$file" ] && [ ! -L "$file" ] || continue
    chmod 0600 "$file"
    mv "$file" "$TARGET/"
    echo "stored ${file##*/}"
done
rm -rf "$NEW"
sync
# dd of BusyBox has no conv=fsync
dd if=/dev/zero of=$PART bs=1M seek=$OFFSET count=1 2>/dev/null
sync
if [ "$(dd if=$PART bs=1M skip=$OFFSET count=1 2>/dev/null | tr -d '\0' | wc -c)" != 0 ]; then
    echo "cannot remove the secrets from $PART" >&2
    exit 1
fi
