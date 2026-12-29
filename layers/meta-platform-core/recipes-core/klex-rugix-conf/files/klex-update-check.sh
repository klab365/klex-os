#!/bin/sh
# First payload of every update: "<product id> <version>" on stdin. Runs after the
# signature was checked and before anything is written. An error stops the update.
set -eu

read -r id version
cat > /dev/null
. /etc/os-release

if [ "$id" != "$IMAGE_ID" ]; then
    echo "update rejected: it is for $id, this device is $IMAGE_ID" >&2
    exit 1
fi

# Compares major.minor.patch, prints -1, 0 or 1
order=$(printf '%s\n%s\n' "$version" "$IMAGE_VERSION" | awk -F'[.+-]' '
    { for (i = 1; i <= 3; i++) v[NR, i] = $i + 0 }
    END { for (i = 1; i <= 3; i++) if (v[1, i] != v[2, i]) { print v[1, i] < v[2, i] ? -1 : 1; exit } print 0 }')

if [ "$order" = -1 ]; then
    if [ "$VARIANT_ID" = dev ]; then
        echo "dev build: installing the older version $version over $IMAGE_VERSION" >&2
    else
        echo "update rejected: version $version is older than $IMAGE_VERSION" >&2
        exit 1
    fi
fi
