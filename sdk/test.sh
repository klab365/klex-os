#!/usr/bin/env bash
# Runs the commands of sdk/README.md with an image: sdk/test.sh <image> [options of podman run]
# Other engine: ENGINE=docker
set -euo pipefail
cd "$(dirname "$0")/.."
image=$1; shift
dir=$(mktemp -d "$PWD/build/sdk-test.XXXXXX" 2>/dev/null || { mkdir -p build; mktemp -d "$PWD/build/sdk-test.XXXXXX"; })
trap 'rm -rf "$dir"' EXIT
cp tests/apps/hello-go/hello-go.service "$dir/"
# The content does not matter for packing
echo program > "$dir/hello-go"; chmod 755 "$dir/hello-go"

user=()
if [ "${ENGINE:-podman}" = docker ]; then user=(--user "$(id -u):$(id -g)"); fi
commands=$(awk '/^## 3/ { exit } /^```/ { on = /bash/; next } on && !/^alias/' sdk/README.md)
# The functions replace the alias, so that exactly the documented commands are tested
klex-sdk() { "${ENGINE:-podman}" run --rm ${user[@]+"${user[@]}"} ${options[@]+"${options[@]}"} --security-opt label=disable -v "$dir:/src" "$image" "$@"; }
options=("$@")
eval "$commands"

if klex-sdk rugix-bundler signatures verify hello-go-unsigned.rugixb app-ca.crt >/dev/null 2>&1; then
  echo "FAIL  a bundle without signature is valid" >&2; exit 1
fi
[ "$(ls -l "$dir/app-signer.key" | cut -c1-10)" = "-rw-------" ] || { echo "FAIL  others can read the key" >&2; exit 1; }
klex-sdk sh -euc 'rugix-bundler signatures sign hello-go-unsigned.rugixb /keys/dev-app-signer-INSECURE.crt /keys/dev-app-signer-INSECURE.key ./dev.rugixb
  rugix-bundler signatures verify dev.rugixb /keys/dev-app-ca-INSECURE.crt' >/dev/null 2>&1 || { echo "FAIL  public dev key" >&2; exit 1; }
cat > "$dir/docker-compose.yml" <<'YML'
services:
  web:
    image: docker.io/library/busybox:1.37
YML
klex-sdk rugix-bundler apps pack docker-compose --app web --platform linux/arm64 docker-compose.yml ./web.rugixb >/dev/null 2>&1
[ -s "$dir/web.rugixb" ] || { echo "FAIL  container app" >&2; exit 1; }
echo "PASS  keys, pack, sign and verify"
