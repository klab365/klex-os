#!/bin/sh
# Confirms an update once the system has been healthy for 30 seconds. Otherwise
# reboots, which leads back to the old slot because nothing was confirmed.
# No answer always counts as unhealthy, never as "no failed units".
set -eu

SECONDS_HEALTHY=30
# How long systemctl waits for an answer
export SYSTEMD_BUS_TIMEOUT=5s

info=$(rugix-ctrl system info)
active=$(echo "$info" | sed -n 's/.*"activeGroup":"\([^"]*\)".*/\1/p')
default=$(echo "$info" | sed -n 's/.*"defaultGroup":"\([^"]*\)".*/\1/p')
if [ -z "$active" ] || [ -z "$default" ]; then
    echo "cannot read the active slot: $info" >&2
    exit 1
fi
[ "$active" != "$default" ] || exit 0

go_back() {
    echo "slot $active is not healthy, going back to $default: $1" >&2
    # Without systemd, the forced reboot is the only way
    systemctl reboot || { sync; systemctl reboot --force --force; }
    exit 1
}

check() {
    state=$(systemctl show --property=Version --value) && [ -n "$state" ] || go_back "systemd does not answer"
    failed=$(systemctl list-units --failed --plain --no-legend) || go_back "systemd does not answer"
    [ -z "$failed" ] || go_back "failed units: $(echo "$failed" | cut -d' ' -f1 | tr '\n' ' ')"
}

i=0
while [ $i -lt $SECONDS_HEALTHY ]; do
    check
    i=$((i + 1))
    sleep 1
done
check
rugix-ctrl system commit
echo "slot $active confirmed"
