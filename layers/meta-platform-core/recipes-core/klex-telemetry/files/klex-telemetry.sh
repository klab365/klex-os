#!/bin/sh
# Starts Fluent Bit with the credentials of this device from /data/klex/telemetry:
#   token   required, sent as "Authorization: Bearer <token>"
#   ca.crt  optional, CA of the server if it is not a public one
set -eu

credentials="$CREDENTIALS_DIRECTORY/device"
. /etc/os-release
KLEX_TOKEN=$(cat "${credentials}_token")
KLEX_CA=/etc/ssl/certs/ca-certificates.crt
[ ! -e "${credentials}_ca.crt" ] || KLEX_CA="${credentials}_ca.crt"
KLEX_HOST=$(cat /proc/sys/kernel/hostname)
export KLEX_TOKEN KLEX_CA KLEX_HOST IMAGE_ID IMAGE_VERSION
exec fluent-bit --config=/etc/klex/telemetry.yaml
