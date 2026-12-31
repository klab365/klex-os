#!/bin/sh
# Installs or updates an app: klex-app-install <file, URL or - for stdin> [options of rugix-ctrl]
# With KLEX_APP_CERT, only bundles signed for this certificate are accepted.
set -eu
cert=/etc/rugix/app-root.crt
if [ -e "$cert" ]; then set -- --root-cert "$cert" "$@"; fi
exec rugix-ctrl apps install "$@"
