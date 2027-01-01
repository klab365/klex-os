#!/usr/bin/env bash
# Builds the example product twice as prod build, starts it in QEMU and tests
# update, confirmation, fallback and attacks on the verified boot. Call it with: mise run test:qemu
# All files including the generated test keys are in build/qemu.
set -euo pipefail
# With pipefail, never use "| grep -q": it closes the pipe early, which counts as error
cd "$(dirname "$0")/.."
Q=build/qemu
PORT=${KLEX_QEMU_SSH_PORT:-2222}
OTLP_PORT=$((PORT + 2))
DEPLOY=/v/build/tmp/deploy/images/klex-qemuarm64
mkdir -p "$Q"

fails=0
step() { printf '\n== %s\n' "$*"; }
check() { # title expected actual
  if [ "$2" = "$3" ]; then echo "PASS  $1"; else echo "FAIL  $1: expected '$2', got '$3'"; fails=$((fails + 1)); fi
}
dev() { ssh -q -i "$Q/ssh" -p "$PORT" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=3 -o ServerAliveInterval=5 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=no \
  -o UserKnownHostsFile=/dev/null root@127.0.0.1 "$@"; }
volume() { podman run --rm -i --user root --security-opt label=disable -v "$KLEX_VOL_WORK:/v:ro" -v "$PWD/$Q:/q" --entrypoint "$1" "$KAS_CONTAINER_IMAGE" "${@:2}"; }
boot_id() { dev cat /proc/sys/kernel/random/boot_id 2>/dev/null || true; }
version() { dev 'sed -n s/^IMAGE_VERSION=//p /etc/os-release' 2>/dev/null || echo unreachable; }
groups() { dev rugix-ctrl system info 2>/dev/null | sed 's/.*"activeGroup":"\(.\)","defaultGroup":"\(.\)".*/\1\2/'; }
wait_reboot() { # old boot id, waits until the device runs with another one
  local id
  for _ in $(seq 90); do
    id=$(boot_id)
    if [ -n "$id" ] && [ "$id" != "$1" ]; then return 0; fi
    sleep 2
  done
  echo "device did not come back, see $Q/serial.log" >&2; exit 1
}
install() { dev "cat > /data/update.rugixb" < "$Q/$1"; dev "rugix-ctrl update install --reboot $2 /data/update.rugixb" >"$Q/install.log" 2>&1; }

qemu_pid=
stop_qemu() { if [ -n "$qemu_pid" ]; then kill "$qemu_pid" 2>/dev/null || true; wait "$qemu_pid" 2>/dev/null || true; qemu_pid=; fi; }
start_qemu() {
  # Console as socket to type into, the log collects all output
  KLEX_QEMU_SSH_PORT=$PORT tests/qemu-vm.sh "$Q" -serial chardev:console \
    -chardev "socket,id=console,path=$Q/console,server=on,wait=off,logfile=$Q/serial.log,logappend=on" >"$Q/qemu.log" 2>&1 &
  qemu_pid=$!
}
receiver_pid=
stop_receiver() { if [ -n "$receiver_pid" ]; then kill "$receiver_pid" 2>/dev/null || true; wait "$receiver_pid" 2>/dev/null || true; receiver_pid=; fi; }
start_receiver() { # certificate
  python3 -B tests/otlp_receiver.py "$OTLP_PORT" "$Q/$1.crt" "$Q/$1.key" test-token "$Q/otlp.bin" 2>"$Q/otlp.log" &
  receiver_pid=$!
}
received() { # text, waits until the server got it
  for _ in $(seq 60); do
    if grep -aqF -- "$1" "$Q/otlp.bin"; then echo ok; return; fi
    sleep 2
  done
  echo missing
}
trap 'stop_qemu; stop_receiver' EXIT

step "Keys"
for ca in platform other apps; do
  [ ! -f "$Q/$ca.crt" ] || continue
  openssl ecparam -name prime256v1 -genkey -noout -out "$Q/$ca-ca.key"
  openssl req -x509 -new -sha256 -key "$Q/$ca-ca.key" -out "$Q/$ca-ca.crt" -days 3650 -subj "/CN=klex test $ca CA"
  openssl ecparam -name prime256v1 -genkey -noout -out "$Q/$ca.key"
  openssl req -new -sha256 -key "$Q/$ca.key" -out "$Q/$ca.csr" -subj "/CN=klex test $ca"
  printf 'basicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nextendedKeyUsage=codeSigning\n' > "$Q/$ca.ext"
  openssl x509 -req -sha256 -in "$Q/$ca.csr" -CA "$Q/$ca-ca.crt" -CAkey "$Q/$ca-ca.key" -CAcreateserial \
    -out "$Q/$ca.crt" -days 365 -extfile "$Q/$ca.ext" 2>/dev/null
done
for name in telemetry.klex.test other.klex.test; do
  [ ! -f "$Q/$name.crt" ] || continue
  openssl req -x509 -newkey rsa:2048 -nodes -sha256 -keyout "$Q/$name.key" -out "$Q/$name.crt" -days 3650 \
    -subj "/CN=$name" -addext "subjectAltName=DNS:$name" 2>/dev/null
done
[ -f "$Q/ssh" ] || ssh-keygen -q -t ed25519 -N '' -C klex-test -f "$Q/ssh"

[ -f "$Q/boot.pem" ] || openssl genrsa -out "$Q/boot.pem" 4096 2>/dev/null
[ -f "$Q/boot-other.pem" ] || openssl genrsa -out "$Q/boot-other.pem" 4096 2>/dev/null

for v in 0.1.0 0.2.0; do
  step "Prod build $v"
  cat > "$Q/test-$v.yml" <<YML
header:
  version: 14
  includes:
    - examples/qemuarm/kas.yml
repos:
  klex-os:
    layers:
      tests/layers/meta-klex-test:
local_conf_header:
  zz-test: |
    KLEX_PRODUCT_VERSION:forcevariable = "$v"
    KLEX_UPDATE_CERT = "/repo/$Q/platform-ca.crt"
    KLEX_APP_CERT = "/repo/$Q/apps-ca.crt"
    KLEX_BOOT_KEY = "/repo/$Q/boot.pem"
    KLEX_PUB_KEY:forcevariable = "$(cat "$Q/ssh.pub")"
    KLEX_TELEMETRY_URL = "https://telemetry.klex.test:$OTLP_PORT"
    IMAGE_INSTALL:append = " klex-test-fault"
YML
  if ! mise run kas build "$Q/test-$v.yml" >"$Q/build-$v.log" 2>&1; then
    grep -E 'ERROR|FAIL' "$Q/build-$v.log" | cut -c1-300 | tail; exit 1
  fi
  volume cat "$DEPLOY/example-image-prod-klex-qemuarm64.rootfs.rugixb" > "$Q/$v.rugixb"
  if [ "$v" = 0.1.0 ]; then
    volume cat "$DEPLOY/example-image-prod-klex-qemuarm64.rootfs.wic" > "$Q/disk.img"
    volume cat "$DEPLOY/u-boot.bin" > "$Q/flash0.img"
  fi
done
rm -f "$Q"/*-signed.rugixb "$Q/other.rugixb"
volume sh -euc 'b=$(find /v/build/tmp/work/*/rugix-bundler-native /v/build/tmp/sysroots-components -name rugix-bundler -type f | head -n 1)
  for v in 0.1.0 0.2.0; do "$b" signatures sign /q/$v.rugixb /q/platform.crt /q/platform.key /q/$v-signed.rugixb; done
  "$b" signatures sign /q/0.2.0.rugixb /q/other.crt /q/other.key /q/other.rugixb'
# Like an app developer: no Yocto, only Go from mise
for v in 1 2 broken; do
  mkdir -p "$Q/app-$v"
  CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -C tests/apps/hello-go -buildvcs=false -ldflags "-X main.version=$v" -o "$PWD/$Q/app-$v/hello-go" .
  cp tests/apps/hello-go/hello-go.service "$Q/app-$v/"
done
mkdir -p "$Q/app-rust"
(cd tests/apps/hello-rust && cargo build -q --release --locked)
cp tests/apps/hello-rust/hello-rust.service tests/apps/hello-rust/target/aarch64-unknown-linux-musl/release/hello-rust "$Q/app-rust/"
mkdir -p "$Q/app-cpp"
podman build -q --platform linux/arm64 -t klex-test-cpp tests/apps/hello-cpp >/dev/null
podman run --rm --platform linux/arm64 --network none --security-opt label=disable -v "$PWD/$Q/app-cpp:/out" klex-test-cpp
cp tests/apps/hello-cpp/hello-cpp.service "$Q/app-cpp/"
rm -f "$Q"/app-*.rugixb
podman build -q -t klex-sdk:test -f sdk/Containerfile sdk >/dev/null
podman run --rm --network none --security-opt label=disable -v "$PWD/$Q:/src" klex-sdk:test sh -euc '
  for v in 1 2 broken; do
    rugix-bundler apps pack binary --app hello-go --service app-$v/hello-go.service app-$v/hello-go ./app-$v-unsigned.rugixb
    rugix-bundler signatures sign ./app-$v-unsigned.rugixb apps.crt apps.key ./app-$v.rugixb
  done
  for v in rust cpp; do
    rugix-bundler apps pack binary --app hello-$v --service app-$v/hello-$v.service app-$v/hello-$v ./app-$v-unsigned.rugixb
    rugix-bundler signatures sign ./app-$v-unsigned.rugixb apps.crt apps.key ./app-$v.rugixb
  done
  rugix-bundler signatures sign ./app-1-unsigned.rugixb other.crt other.key ./app-other.rugixb
  rugix-bundler signatures sign ./app-1-unsigned.rugixb platform.crt platform.key ./app-platform.rugixb
  rugix-bundler signatures sign ./0.2.0.rugixb apps.crt apps.key ./apps.rugixb'
# Containers: the own image as file, the others come from the registry
rm -rf "$Q/compose"; cp -R tests/apps/hello-compose "$Q/compose"
for v in 1 2 broken; do
  podman build -q --platform linux/arm64 --build-arg "VERSION=$v" -t klex-test-api tests/apps/hello-compose/api >/dev/null
  rm -f "$Q/compose/api.tar"; podman save -q --format docker-archive -o "$Q/compose/api.tar" klex-test-api
  podman run --rm --security-opt label=disable -v "$PWD/$Q:/src" klex-sdk:test sh -euc "cd compose
    rugix-bundler apps pack docker-compose --app hello-compose --platform linux/arm64 --include web --health-check-timeout 60 docker-compose.yml ./app.rugixb
    rugix-bundler signatures sign ./app.rugixb ../apps.crt ../apps.key ../app-compose-$v.rugixb"
done
# The tools of the build need their original path
podman run --rm --user root --security-opt label=disable -v "$KLEX_VOL_WORK:/yocto:ro" -v "$PWD:/repo" --entrypoint bash "$KAS_CONTAINER_IMAGE" -euc '
  work=$(ls -d /yocto/build/tmp/work/klex_qemuarm64*/example-image/1.0)
  export PATH="$work/recipe-sysroot-native/usr/bin:$work/recipe-sysroot-native/usr/sbin:$PATH"
  python3 -B /repo/tests/make_boot_images.py "$work/klex-slot" /repo/'"$Q"'/boot.pem /repo/'"$Q"'/boot-other.pem /repo/'"$Q"
# Like klex provision --secrets
volume cat "$DEPLOY/example-image-prod-klex-qemuarm64.rootfs.klex.json" > "$Q/image.json"
rm -rf "$Q/secrets"; mkdir "$Q/secrets"; printf test-token > "$Q/secrets/telemetry-token"; echo other > "$Q/secrets/test-secret"
PYTHONPATH=cli python3 -B - "$Q" <<'PY'
import json, sys
from klexcli import secrets
from klexcli.project import Project
q = sys.argv[1]
secrets.add(q + "/disk.img", json.load(open(q + "/image.json"))["secrets"], secrets.read(Project(), q + "/secrets"))
PY
rm -f "$Q/flash1.img"
truncate -s 6G "$Q/disk.img"; truncate -s 64M "$Q/flash0.img" "$Q/flash1.img"

step "First start, somebody types on the serial console"
: > "$Q/serial.log"
start_qemu
python3 - "$Q/console" <<'PY'
import socket, sys, time
s = socket.socket(socket.AF_UNIX)
for _ in range(50):
    try:
        s.connect(sys.argv[1]); break
    except OSError:
        time.sleep(0.05)
s.setblocking(False)
end = time.time() + 6
while time.time() < end:
    try:
        s.send(b" \x03\r"); s.recv(65536)
    except OSError:
        pass
    time.sleep(0.02)
PY
wait_reboot none
check "U-Boot cannot be interrupted" 0 "$(grep -ac '^=> ' "$Q/serial.log" || true)"
check "Rugix has no errors" 0 "$(grep -ac 'Rugix init failed\|Rugix initialization failed' "$Q/serial.log" || true)"
check "boot image was verified" ok "$(grep -aq 'sha256,rsa4096:klex-boot+ OK' "$Q/serial.log" && echo ok)"
check "version" 0.1.0 "$(version)"
check "active and confirmed slot" aa "$(groups)"
check "rootfs is read-only" ro "$(dev 'grep " / " /proc/mounts | cut -d" " -f4 | cut -d, -f1')"
check "rootfs is verified by dm-verity" /dev/dm-0 "$(dev 'grep " / " /proc/mounts | cut -d" " -f1')"
check "no programs from /data" denied "$(dev 'cp /bin/busybox /data/x; /data/x true 2>/dev/null || echo denied; rm -f /data/x')"
check "no raw memory access" absent "$(dev '[ -e /dev/mem ] || echo absent')"
check "kernel lockdown" ok "$(dev 'dmesg | grep -qi "Kernel is locked down" && echo ok')"
check "open ports" "22" "$(dev "awk 'FNR > 1 { split(\$2, a, \":\"); if (a[1] ~ /^0+\$/ && (\$4 == \"0A\" || FILENAME ~ /udp/)) print a[2] }' /proc/net/tcp /proc/net/tcp6 /proc/net/udp /proc/net/udp6" | sort -u | while read -r p; do echo $((16#$p)); done)"
dev 'nohup nc -l -p 8080 > /data/fw 2>/dev/null </dev/null &' ; sleep 1
(echo hello | nc -w 3 127.0.0.1 $((PORT + 1)) >/dev/null 2>&1 || true); sleep 1
check "firewall blocks other ports" 0 "$(dev 'wc -c < /data/fw')"
dev 'killall nc; rm -f /data/fw' || true
check "/data is writable" ok "$(dev 'echo x > /data/kept && echo ok')"
check "watchdog is active" 30s "$(dev 'systemctl show -p RuntimeWatchdogUSec --value')"
check "no root password" '*' "$(dev 'grep ^root: /etc/shadow | cut -d: -f2')"
check "no login without a key" denied "$(ssh -q -p "$PORT" -o PubkeyAuthentication=no -o BatchMode=yes -o StrictHostKeyChecking=no \
  -o UserKnownHostsFile=/dev/null root@127.0.0.1 echo open 2>/dev/null || echo denied)"
sleep 5
check "no failed units" "" "$(dev 'systemctl --failed --plain --no-legend')"
identity() { dev 'hostname; cat /etc/machine-id'; ssh-keyscan -t rsa -p "$PORT" 127.0.0.1 2>/dev/null | cut -d' ' -f3; }
id1=$(identity)
echo "$id1" | cut -c1-60

step "Secrets of klex provision"
check "are stored" "600 root test-token" "$(dev 'cd /data/klex/secrets; stat -c "%a %U" telemetry-token; cat telemetry-token' | tr '\n' ' ' | sed 's/ $//')"
check "all of them" "telemetry-token test-secret" "$(dev 'ls /data/klex/secrets' | tr '\n' ' ' | sed 's/ $//')"
check "only root can read them" "700 root" "$(dev 'stat -c "%a %U" /data/klex/secrets')"
check "are removed from the config partition" 0 "$(dev 'dd if=/dev/vda1 bs=1M skip=15 2>/dev/null | tr -d "\0" | wc -c')"
check "other services still reach /data/klex" "755" "$(dev 'stat -c %a /data/klex')"
check "service uses them at the first start" active "$(dev 'systemctl is-active klex-telemetry' || true)"

step "Logs over SSH"
klex_logs() { ./klex logs 127.0.0.1 -p "$PORT" -i "$Q/ssh" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no \
  -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "$@"; }
dev 'logger -t klex-test "hello from the device"'
check "klex logs" ok "$(klex_logs --boot --since "10 min ago" | grep -c 'hello from the device' >/dev/null && echo ok)"
saved=$(klex_logs --save | sed -n 's/^.*logs: //p')
check "klex logs --save" ok "$(tar -xOf "$saved" journal.txt.gz | gunzip | grep -c 'hello from the device' >/dev/null && echo ok)"
check "state of the device is saved" ok "$(tar -xOf "$saved" slots.json | grep -c activeGroup >/dev/null && echo ok)"
rm -f "$saved"

step "Logs and metrics to a server"
dev 'systemctl stop klex-telemetry; mv /data/klex/secrets/telemetry-token /data/klex/; systemctl start klex-telemetry'
check "nothing runs without credentials" inactive "$(dev 'systemctl is-active klex-telemetry' || true)"
: > "$Q/otlp.bin"
# Trusted, but the certificate of another server
cat "$Q/telemetry.klex.test.crt" "$Q/other.klex.test.crt" > "$Q/telemetry-ca.crt"
start_receiver other.klex.test
dev 'mv /data/klex/telemetry-token /data/klex/secrets/; systemctl start klex-telemetry; sleep 3'
check "runs without an own CA" active "$(dev 'systemctl is-active klex-telemetry' || true)"
dev 'umask 077; cat > /data/klex/secrets/telemetry-ca.crt' < "$Q/telemetry-ca.crt"
dev '{ cat /etc/hosts; echo "10.0.2.2 telemetry.klex.test"; } > /run/hosts; chmod 644 /run/hosts; mount --bind /run/hosts /etc/hosts
  systemctl restart klex-telemetry; logger -t klex-test "sent while offline"'
sleep 20
check "certificate of another server is refused" 0 "$(wc -c < "$Q/otlp.bin" | tr -d ' ')"
check "for the right reason" ok "$(dev 'journalctl --no-pager -u klex-telemetry' | grep -c 'certificate verify failed' >/dev/null && echo ok)"
check "service keeps running" active "$(dev 'systemctl is-active klex-telemetry' || true)"
check "does not run as root" klex-telemetry "$(dev 'stat -c %U /proc/$(systemctl show -p MainPID --value klex-telemetry)')"
stop_receiver; start_receiver telemetry.klex.test
dev 'systemctl restart klex-telemetry'
check "logs from before arrive later" ok "$(received 'sent while offline')"
dev 'logger -t klex-test "sent while online"'
check "new logs arrive" ok "$(received 'sent while online')"
check "metrics arrive" ok "$(received node_memory_MemAvailable_bytes)"
check "name of the device is included" ok "$(received "$(dev cat /proc/sys/kernel/hostname)")"
check "token of the device is used" "0" "$(grep -ac token-wrong "$Q/otlp.bin" || true)"
check "no open port" "" "$(dev "awk 'FNR > 1 && \$4 == \"0A\" { print \$2 }' /proc/net/tcp /proc/net/tcp6" | grep -v ':0016$' | grep -v '^3[56]00007F:0035$' || true)"
# From here on, the server is not reachable. All updates below have to work without it.
stop_receiver

step "Apps"
app() { dev 'rugix-ctrl apps install --root-cert /etc/rugix/app-root.crt -' < "$Q/app-$1.rugixb" > "$Q/app.log" 2>&1 && echo installed || echo rejected; }
app_state() { dev 'systemctl is-active rugix-app-hello-go; cat /run/rugix/state/apps/hello-go/data/version' 2>/dev/null | tr '\n' ' ' | sed 's/ $//'; }
check "app without signature" rejected "$(app 1-unsigned)"
check "app signed with another key" rejected "$(app other)"
check "app signed with the key for updates" rejected "$(app platform)"
check "nothing was installed" "" "$(dev 'ls /run/rugix/state/apps 2>/dev/null' || true)"
check "signed app" installed "$(app 1)"
check "app runs" "active 1" "$(app_state)"
check "app update" installed "$(app 2)"
check "new version runs" "active 2" "$(app_state)"
check "app update that does not start" rejected "$(app broken)"
check "old version runs again" "active 2" "$(app_state)"
check "logs of the app" ok "$(dev 'rugix-ctrl apps logs hello-go' | grep -c 'hello from version 2' >/dev/null && echo ok)"
check "second app, in Rust" installed "$(app rust)"
check "third app, in C++ with libraries of the system" installed "$(app cpp)"
b=$(boot_id); dev 'systemctl reboot' || true; wait_reboot "$b"; sleep 10
check "app runs after a restart" "active 2" "$(app_state)"
check "second app, too" active "$(dev 'systemctl is-active rugix-app-hello-rust')"
check "third app answers over TCP with data from D-Bus" ok "$(dev 'printf "GET / HTTP/1.0\r\n\r\n" | nc 127.0.0.1 8080' | grep -c 'rugix-app-hello-rust.service active' >/dev/null && echo ok)"
check "no failed units" "" "$(dev 'systemctl --failed --plain --no-legend')"

step "Container app"
visit() { # waits until the stack answers from outside of the device
  local text
  for _ in $(seq 60); do
    text=$(curl -s -m 5 "http://127.0.0.1:$((PORT + 3))/" || true)
    case $text in hello*) echo "$text"; return;; esac
    sleep 2
  done
  echo "no answer: $text"
}
check "nginx, Python and Postgres" installed "$(app compose-1)"
check "answer from outside" "hello from Python, version 1, visit 1" "$(visit)"
check "data is on the disk" /dev/vda6 "$(dev 'df /run/rugix/state/docker | tail -n 1 | cut -d" " -f1')"
check "seccomp is active" ok "$(dev 'docker info -f "{{.SecurityOptions}}"' | grep -c 'name=seccomp' >/dev/null && echo ok)"
dev 'rugix-ctrl apps stop hello-cpp; docker network create probe
  docker run -d --name probe --network probe -p 8080:80 --entrypoint sh "$(docker inspect -f "{{.Config.Image}}" hello-compose-web-1)" \
    -c "echo probe > /usr/share/nginx/html/index.html; exec nginx -g \"daemon off;\""; sleep 3' >/dev/null 2>&1 || true
check "other container works" probe "$(dev 'printf "GET / HTTP/1.0\r\n\r\n" | nc 127.0.0.1 8080' | tail -n 1)"
check "its port is closed from outside" "" "$(curl -s -m 5 "http://127.0.0.1:$((PORT + 1))/" || true)"
check "networks of containers are separated" blocked "$(dev 'ip=$(docker inspect -f "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}" hello-compose-web-1)
  docker exec probe wget -T 5 -qO- "http://$ip/" 2>/dev/null || echo blocked')"
dev 'docker rm -f probe; docker network rm probe; rugix-ctrl apps start hello-cpp' >/dev/null 2>&1 || true
check "update" installed "$(app compose-2)"
check "data is kept" "hello from Python, version 2, visit 2" "$(visit)"
check "update that does not get healthy" rejected "$(app compose-broken)"
check "old version runs again" "hello from Python, version 2, visit 3" "$(visit)"
b=$(boot_id); dev 'systemctl reboot' || true; wait_reboot "$b"
check "runs after a restart" "hello from Python, version 2, visit 4" "$(visit)"
check "no failed units" "" "$(dev 'systemctl --failed --plain --no-legend')"
dev 'df -m /run/rugix/state | tail -n 1'

step "Rejected updates"
reject() { # title file
  if install "$2" yes; then r=installed; else r=rejected; fi
  check "$1" rejected "$r"
}
reject "bundle without signature" 0.2.0.rugixb
reject "bundle signed with another key" other.rugixb
reject "bundle signed with the key for apps" apps.rugixb
check "reason" ok "$(grep -q 'verification failed' "$Q/install.log" && echo ok)"

step "Restart without confirmation"
b=$(boot_id); install 0.2.0-signed.rugixb yes || true; wait_reboot "$b"
check "new version runs" 0.2.0 "$(version)"
check "not confirmed yet" ba "$(groups)"
b=$(boot_id); dev 'systemctl --no-block stop klex-boot-confirm; systemctl reboot' || true; wait_reboot "$b"
check "back to the old version" 0.1.0 "$(version)"

step "Healthy update"
b=$(boot_id); install 0.2.0-signed.rugixb yes || true; wait_reboot "$b"; sleep 45
check "confirmed automatically" bb "$(groups)"
check "sending does not disturb the confirmation" active "$(dev 'systemctl is-active klex-telemetry' || true)"
check "same identity after the update" "$id1" "$(identity)"
check "data is kept" x "$(dev cat /data/kept)"
check "app runs after the update of the system" "active 2" "$(app_state)"
check "container app, too" "hello from Python, version 2, visit 5" "$(visit)"
check "secrets are kept" other "$(dev cat /data/klex/secrets/test-secret)"

step "Older version"
reject "signed bundle with an older version" 0.1.0-signed.rugixb
check "reason" ok "$(grep -q 'is older than' "$Q/install.log" && echo ok)"
check "slots are unchanged" bb "$(groups)"

# From here on, B is confirmed and A is broken in different ways
break_a() { # title, command after the update was written to A, expected on the console
  step "$1"
  install 0.2.0-signed.rugixb no
  dev "$2; fw_setenv rugix_boot_spare 1"
  local size b; size=$(wc -c < "$Q/serial.log"); b=$(boot_id)
  dev 'sync; systemctl reboot' || true
  for _ in $(seq 100); do
    if [ "$(tail -c "+$size" "$Q/serial.log" | grep -ac 'klex-os: booting')" -ge 2 ]; then break; fi; sleep 2
  done
  wait_reboot "$b"
  check "slot A was tried first" 2 "$(tail -c "+$size" "$Q/serial.log" | sed -n 's/.*klex-os: booting slot \(.\).*/\1/p' | head -n 1)"
  check "for the right reason" ok "$(tail -c "+$size" "$Q/serial.log" | sed '1,/booting slot 2/d;/booting slot 3/,$d' | grep -ac "$3" >/dev/null && echo ok)"
  check "back in the confirmed slot" bb "$(groups)"
  dev 'rm -rf /data/test'
}
boot_image() { # title, image, expected on the console
  gzip -c "$Q/$2.img" > "$Q/boot.gz"
  dev 'cat > /data/boot.gz' < "$Q/boot.gz"
  break_a "$1" 'gunzip -c /data/boot.gz > /dev/vda2; rm /data/boot.gz' "$3"
}
boot_image "Kernel signed with another key" wrong-key "Failed to verify required signature"
boot_image "Kernel without signature" unsigned "Failed to verify required signature"
boot_image "Signed kernel that freezes at once" frozen "^Starting kernel"
# Without dm-verity, a changed volume name would not disturb anybody
break_a "Changed system" 'printf changed | dd of=/dev/vda3 bs=1 seek=1144 2>/dev/null' 'verity: .* is corrupted'
break_a "Crashing service" 'mkdir -p /data/test; echo crash > /data/test/fault' 'klex-boot-confirm\|reboot: Restarting system'
check "reason is in the log" ok "$(dev 'journalctl --no-pager -u klex-boot-confirm' | grep -c 'not healthy.*failed units: klex-test-fault.service' >/dev/null && echo ok)"
# systemd freezes after a crash, only the watchdog helps then
break_a "Frozen system" 'mkdir -p /data/test; echo freeze > /data/test/fault' '^Starting kernel'
check "systemd was really frozen" ok "$(dev 'journalctl --no-pager' | grep -c 'Freezing execution' >/dev/null && echo ok)"

step "Changed boot command in the U-Boot environment"
b=$(boot_id); dev 'fw_setenv bootcmd "echo hacked"; fw_setenv bootdelay 10; fw_setenv preboot "echo hacked"; sync; systemctl reboot' || true
wait_reboot "$b"
check "is ignored" "bb 0" "$(groups) $(grep -ac '^hacked' "$Q/serial.log" || true)"

step "Damaged U-Boot environment"
for copy in 0 1; do
  # Both copies are current after two writes
  dev 'fw_setenv klex_test 1; fw_setenv klex_test 2; sync'
  kill "$qemu_pid"; wait "$qemu_pid" 2>/dev/null || true
  dd if=/dev/zero of="$Q/flash1.img" bs=262144 seek=$copy count=1 conv=notrunc 2>/dev/null
  start_qemu; wait_reboot none
  check "copy $copy destroyed, slot is remembered" bb "$(groups)"
done

step "Power loss during an update"
dev "cat > /data/update.rugixb" < "$Q/0.2.0-signed.rugixb"
dev 'rugix-ctrl update install /data/update.rugixb' >/dev/null 2>&1 &
sleep 0.7; kill -9 "$qemu_pid"; wait "$qemu_pid" 2>/dev/null || true; start_qemu; wait_reboot none
check "confirmed slot still runs" bb "$(groups)"
check "data is kept" x "$(dev cat /data/kept)"
check "container app survives the power loss" "hello from Python, version 2, visit 6" "$(visit)"

echo
if [ "$fails" -gt 0 ]; then echo "$fails checks FAILED"; exit 1; fi
echo "All checks passed"
