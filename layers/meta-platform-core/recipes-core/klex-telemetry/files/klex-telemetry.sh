#!/bin/sh
# Starts Fluent Bit with the credentials of this device from /data/klex/secrets:
#   telemetry-token   required, sent as "Authorization: Bearer <token>"
#   telemetry-ca.crt  optional, CA of the server if it is not a public one
set -eu

own_ca="$CREDENTIALS_DIRECTORY/telemetry-ca.crt"
. /etc/os-release
KLEX_TOKEN=$(cat "$CREDENTIALS_DIRECTORY/telemetry-token")
KLEX_CA=/etc/ssl/certs/ca-certificates.crt
if grep -q "BEGIN CERTIFICATE" "$own_ca"; then KLEX_CA="$own_ca"; fi
KLEX_HOST=$(cat /proc/sys/kernel/hostname)
export KLEX_TOKEN KLEX_CA KLEX_HOST IMAGE_ID IMAGE_VERSION
exec fluent-bit --config=/etc/klex/telemetry.yaml
