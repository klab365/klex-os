# klex-os

Embedded Linux platform for products, based on **Yocto Wrynose (6.0 LTS)**. klex-os
provides everything that is the same on every device: a small read-only system, signed
updates with automatic fallback, verified boot, hardening and the tools to build and load
devices. A product adds its board, its software and its keys.

```
product repo    kas.yml, own layers and images, public keys
     │ includes
klex-os         base (distro klex) + board support + klex command
     │ builds
device          signed boot image + verified system, twice (A/B) + data
```

Diagrams: [docs/architecture.md](docs/architecture.md)

**Status:** everything below is tested on QEMU arm64. On a Raspberry Pi 4, start,
signatures and updates are tested with dev and prod images, the fallback after all kinds of
faults with dev, power loss with prod. The
image for the Raspberry Pi 5 is only built. The use from a separate product repo
and container apps are the next steps.

- [Quick start](#quick-start)
- [The klex command](#the-klex-command)
- [Use klex-os in a product](#use-klex-os-in-a-product)
- [How a device works](#how-a-device-works)
- [Security](#security)
- [Machines](#machines)
- [Add a board](#add-a-board)
- [Repo layout](#repo-layout)
- [Tests](#tests)

## Quick start

Requires [mise](https://mise.run) and podman, on macOS or Linux. Podman may run without
root, Docker is not supported. To start the result, QEMU is needed (`brew install qemu`).

```bash
mise trust && mise install
cp .env.example .env                     # enter KLEX_PUB_KEY, your public SSH key
./klex build examples/qemuarm/dev.yml
mise run qemu                            # login as root without password, quit: Ctrl-A, X
```

The first build compiles everything and takes a while, later ones reuse the cache. On
macOS, give the machine of podman enough memory and CPUs (`podman machine set`).

Yocto runs in a container, so nothing else has to be installed. klex creates three podman
volumes: downloads and the cache of built parts (shared by all products) and the work
directory of the project.

## The klex command

`./klex` without arguments asks what to do. With options it runs without questions, for
example in CI. Without a terminal it never asks, it stops with a message.

| Command                   | Does                                                         | Result           |
| ------------------------- | ------------------------------------------------------------ | ---------------- |
| `klex build [config]`     | builds the product                                           | `build/images`   |
| `klex keys [config]`      | creates the keys of the product once, later checks them      | see below        |
| `klex release [config]`   | prod build with signed update, SBOM and checksums            | `build/releases` |
| `klex provision [config]` | loads an image onto a device: `--image`, `--device`, `--secrets`, `--bootloader`, `--yes` | log in `build`   |
| `klex logs <device>`      | shows the logs of a device over SSH, `--save` for support    | `build/logs`     |
| `klex kas <args>`         | runs `kas-container`, e.g. `klex kas shell <config>`         |                  |

`config` is the kas file of the product. If it is missing, klex looks for it and asks only
if there are several.

### Dev and prod

A build is a prod build unless it includes `kas/flavour/dev.yml`.

|                              | dev                     | prod                   |
| ---------------------------- | ----------------------- | ---------------------- |
| SSH                          | only with `KLEX_PUB_KEY` | only with `KLEX_PUB_KEY` |
| Login on the serial console  | root without password   | locked                 |
| U-Boot prompt                | open                    | locked                 |
| Keys                         | public test key         | own keys, required     |
| Older updates                | allowed                 | rejected               |
| Watchdog, second environment | optional, warning       | required               |
| Debug tools, mDNS            | yes                     | no                     |

### Keys

`klex keys` creates them once per product. Prod builds use them automatically, nothing has
to be set in the kas file.

| Key                                    | Where                          | Used for                                |
| -------------------------------------- | ------------------------------ | --------------------------------------- |
| `boot.pem`                             | `~/.klex/keys/<product id>/`   | signs the boot image                    |
| `update-signer.key`                    | `~/.klex/keys/<product id>/`   | signs updates                           |
| `update-ca.key`                        | `~/.klex/keys/<product id>/`   | only for `klex keys --renew`, may be offline |
| `boot.pub`, `update-ca.crt`, `update-signer.crt` | `keys/` next to the kas file | **commit them**                |

**Save a copy of the private keys, for example in 1Password.** U-Boot on the device only
accepts `boot.pem`. If it is lost, delivered devices can never be updated again. klex never
replaces keys and refuses private keys that do not fit to the committed public ones.
`KLEX_KEYS_DIR` changes the directory.

Devices check the certificate of the signer when they install an update. It is valid for
two years, klex warns 90 days before. Older releases have to be signed again after that.

### Keys in CI

In CI, the private keys come from secret variables instead of files:

| Variable                 | Content                    | Needed for                   |
| ------------------------ | -------------------------- | ---------------------------- |
| `KLEX_BOOT_PRIVATE_KEY`  | `boot.pem`                 | every prod build             |
| `KLEX_UPDATE_PRIVATE_KEY`| `update-signer.key`        | `klex release`               |

The value is the PEM text, base64 of it for systems that only allow one line
(`base64 < boot.pem`), or a 1Password reference `op://...`. The public keys come from git, so
klex notices wrong ones. The private keys are only written to a temporary directory (on Linux
in memory), are not passed to other programs and are deleted at the end. `update-ca.key` does
not belong into CI, renew the certificate on your computer.

```bash
./klex release kas.yml    # with KLEX_PUB_KEY and both variables set
```

### Releases

`klex release` refuses dev builds and versions that were already released, and asks if there
are uncommitted changes. Keep the directory of a release:

| File                | Content                                                               |
| ------------------- | --------------------------------------------------------------------- |
| `image.wic`         | complete image for new devices                                        |
| `update.rugixb`     | signed update for devices in the field                                |
| `sbom.cdx.json`     | all components (CycloneDX), also kernel, U-Boot and bundled libraries |
| `vex.cdx.json`      | vulnerabilities that are patched or do not apply. Open ones are not checked yet |
| `board-report.txt`  | partitions and results of all checks                                  |
| `image.json`        | product, version, commits, checksum                                   |
| `SHA256SUMS`        | checksums of all files                                                |

The files for `klex provision` are there, too.

### Load a device

`klex provision` takes the board from the kas file, looks for devices, asks before anything
is deleted, writes the image, reads it back and compares it. It never writes to internal
disks. Every device is logged in `build/provision-log.jsonl`.

`--secrets` also gives the device its own tokens and passwords, no SSH is needed for it:

```bash
ls secrets/device-001          # one file per secret, only this name is shown and logged
# mqtt-password  telemetry-token
./klex provision --secrets secrets/device-001
```

A file can also contain a 1Password reference (`op://...`). klex refuses secrets that are in
git. The device moves them to `/data/klex/secrets` at the first start and overwrites the place
where they were. To change them later without deleting the device, use SSH.

### Logs of a device

```bash
./klex logs acme-gateway-3f9a2c.local --follow          # .local only works with dev builds
./klex logs 192.168.1.20 --unit klex-boot-confirm --boot -1
./klex logs 192.168.1.20 --since "1 hour ago" --save    # journal, slots, services, resources
```

It needs the private key that belongs to `KLEX_PUB_KEY`. A saved file can contain
confidential data.

## Use klex-os in a product

A product is its own repo. The kas file includes the base and a board of klex-os:

```yaml
# kas.yml, the prod build
header:
  version: 14
  includes:
    - repo: klex-os
      file: kas/base.yml
    - repo: klex-os
      file: kas/bsp/qemuarm64.yml

repos:
  klex-os:
    url: https://github.com/klab365/klex-os.git
    branch: wrynose # add "commit:" for releases

  acme-gateway:
    layers:
      layers/meta-acme:

target:
  - acme-image

local_conf_header:
  product: |
    KLEX_PRODUCT_ID = "acme-gateway"
    KLEX_PRODUCT_NAME = "ACME Gateway"
    KLEX_PRODUCT_VERSION = "1.0.0"
```

```yaml
# dev.yml, the same for development
header:
  version: 14
  includes:
    - kas.yml
    - repo: klex-os
      file: kas/flavour/dev.yml
```

The image is a recipe in the layer of the product:

```bitbake
# layers/meta-acme/recipes-core/images/acme-image.bb
SUMMARY = "ACME Gateway"
LICENSE = "MIT"

inherit klex-image

IMAGE_INSTALL += "jq"
```

`examples/qemuarm` is a complete example inside of this repo.

> This was tested with a local copy of klex-os, not with the `url` yet. A simple way to run `klex` in
> a product repo is still open.

### Settings

The build stops at once if something required is missing, and lists all mistakes.

| Variable               | Default    | Meaning                                                          |
| ---------------------- | ---------- | ---------------------------------------------------------------- |
| `KLEX_PRODUCT_ID`      | required   | technical id, also the start of the hostname                     |
| `KLEX_PRODUCT_NAME`    | required   | display name                                                     |
| `KLEX_PRODUCT_VERSION` | required   | version of the product, `1.0.0`. Increase it for every release   |
| `KLEX_HOSTNAME_PREFIX` | product id | the device adds a suffix: `acme-gateway-3f9a2c`                  |
| `KLEX_TIMEZONE`        | `UTC`      |                                                                  |
| `KLEX_SYSTEM_SIZE`     | `1GiB`     | size of a system slot. Cannot be changed on delivered devices    |
| `KLEX_LOG_SIZE`        | `64M`      | maximum size of the journal                                      |
| `KLEX_TELEMETRY_URL`   | empty      | server for logs and metrics, see [Logs and metrics](#logs-and-metrics) |
| `KLEX_APP_RUNTIMES`    | empty      | apps with their own updates: `binary`, `docker`, see [Apps](#apps) |
| `KLEX_APP_CERT`        | empty      | certificate for apps, separate from updates of the system        |

From the environment or `.env`. The keys never belong into the kas file:

| Variable        | Meaning                                                                             |
| --------------- | ----------------------------------------------------------------------------------- |
| `KLEX_PUB_KEY`  | required, public SSH key for root. Several separated by `;`, or a 1Password reference `op://...` |
| `KLEX_TELEMETRY_URL` | server for logs and metrics, also as `op://...`. A value in the kas file wins     |
| `KLEX_KEYS_DIR` | directory of the private keys, default `~/.klex/keys`                                |
| `KLEX_BOOT_PRIVATE_KEY`, `KLEX_UPDATE_PRIVATE_KEY` | private keys for CI, see [Keys in CI](#keys-in-ci)  |

`KLEX_BOOT_KEY` and `KLEX_UPDATE_CERT` are set by klex.

### Extend the system

| Goal                     | How                                                                             |
| ------------------------ | ------------------------------------------------------------------------------- |
| more packages            | `IMAGE_INSTALL` in the image recipe                                             |
| secret of a device       | file in `/data/klex/secrets`, see [Secrets](#secrets)                           |
| app with its own updates | `KLEX_APP_RUNTIMES`, see [Apps](#apps)                                         |
| open a port              | file in `/etc/klex/firewall.d`, e.g. `tcp dport 443 accept`                     |
| keep more data           | use `/data`, or a file in `/etc/rugix/state`, see `klex.toml` of `klex-rugix-conf` |
| Wi-Fi, Bluetooth, ...    | `DISTRO_FEATURES:append = " wifi"` and the packages, they are off by default    |
| bundled software in SBOM | `CYCLONEDX_EXTRA_BOM_FILES` in the recipe                                       |

### Apps

Apps are installed and updated without an update of the system, and their developers need neither
Yocto nor kas. `rugix-ctrl apps` does this on the device. The product allows it:

```yaml
local_conf_header:
  apps: |
    KLEX_APP_RUNTIMES = "binary"      # or "binary docker"
```

| Runtime  | For | In the system |
| -------- | --- | ------------- |
| `binary` | one program that runs as systemd service | almost nothing |
| `docker` | containers with a `docker-compose.yml` | Docker, about 290 MB. Also include `kas/apps-docker.yml` |

A `binary` should be static, e.g. Go with `CGO_ENABLED=0` or Rust with musl. Otherwise it depends on the
libraries of the system, and glibc must not be older than the one it was built with.

App developers pack and sign with the container image [klex-sdk](sdk/README.md), which also
describes the keys. Examples: `tests/apps/hello-go` (Go), `hello-rust` and
`hello-cpp` (D-Bus and TCP, with `libsystemd` of the system), `hello-compose` (nginx, Python and Postgres). On the device:

```bash
ssh root@<device> rugix-ctrl apps install --root-cert /etc/rugix/app-root.crt - < hello-go.rugixb
ssh root@<device> rugix-ctrl apps logs hello-go
```

- Use `Type=notify` in the service. An app update is only undone if the start of the service fails.
  With `Type=simple`, a program that crashes right after its start counts as started.
- The product decides whose apps are accepted: `KLEX_APP_CERT` is the CA certificate for apps, for
  example `KLEX_APP_CERT := "${LAYERDIR}/files/app-ca.crt"` in the `layer.conf` of the product. The
  app team can own this CA. It cannot sign updates of the system with it. Several teams can each get
  their own signer certificate from it. Without `KLEX_APP_CERT`, apps are signed with the key for updates.
- Dev builds accept the public dev key of `klex-sdk` if `KLEX_APP_CERT` is not set. Prod builds refuse it.
- `--root-cert` is only needed with `KLEX_APP_CERT`. Without the option, `rugix-ctrl` expects the key for
  updates and rejects the app.
- A changed `KLEX_APP_CERT` needs an update of the system.
- An app cannot open a port to the network, the firewall is part of the system. The product opens it, see
  [Extend the system](#extend-the-system).
- With `DynamicUser=yes`, an app cannot use D-Bus yet, the connection is closed. Use a fixed user.
- Data belongs into `${DATA_DIR}`, it is kept in updates.
- Containers: Docker does not change the firewall. A published port is closed from outside until the product
  opens it with a file in `/etc/klex/firewall.d`, see `example-firewall`. Programs in containers see the
  address of the device instead of the one of the client.
- Containers: plan the space on `/data`. `tests/apps/hello-compose` with nginx, Python and Postgres has a bundle
  of 155 MB and needs about 750 MB, for a short time more while it is updated.
- Containers that are not healthy do not undo an update of the system, only a failed Docker does.
- A failed app of the kind `binary` also undoes an update of the system that is not confirmed yet.

## How a device works

### Partitions

| Nr. | Name       | Size   | Content                                       |
| --- | ---------- | ------ | --------------------------------------------- |
| 1   | `config`   | 16 MB  | state of Rugix, secrets until the first start |
| 2   | `boot-a`   | 64 MB  | signed boot image: kernel, `klex-init`, root hash |
| 3   | `system-a` | 1 GB   | system, read-only                             |
| 4   | `boot-b`   | 64 MB  | like 2                                        |
| 5   | `system-b` | 1 GB   | like 3                                        |
| 6   | `data`     | rest   | everything persistent                         |

The image contains 1 to 3. The rest is created at the first start and uses the whole disk.
On the Raspberry Pi, `boot-b` is partition 3 and `system-a` partition 4.

### Start

1. **U-Boot** has the boot logic and the public key built in. It selects the slot, starts
   the watchdog if the board can do it and verifies the signature of the boot image.
2. **klex-init** opens the system with dm-verity. The root hash is part of the signed image.
3. **rugix-ctrl** mounts the persistent data, then starts **systemd**.
4. **klex-boot-confirm** confirms a new version after 30 seconds without failed units.

### Updates

An update is written to the unused slot while the device is running. The new version is
started exactly once. Without confirmation, the next start leads back to the old version:
after a broken or frozen kernel, a changed system, a crashing service or a power loss.

Updates are rejected if they are not signed with the key of the product, made for another
product or, in prod builds, older than the running version. They do not replace U-Boot
(on the Raspberry Pi: the firmware in the EEPROM) and the partition table.

```bash
rugix-ctrl update install /data/update.rugixb    # on the device
```

### Persistent data

The system is read-only. These paths survive reboots and updates:

| Path              | Content                                              |
| ----------------- | ---------------------------------------------------- |
| `/data`           | data of the product, host key of SSH in `/data/klex` |
| `/var/log`        | journal, at most `KLEX_LOG_SIZE`                     |
| `/etc/machine-id` | identity of the device                               |

They are not reset if an update fails, so an older version must be able to read them.

### Secrets

Tokens and passwords of a device belong into `/data/klex/secrets`, one file each. Only root can
read the directory. They come from `klex provision --secrets` or later over SSH. A service gets only the ones in its unit, also if it does not run as root:

```ini
[Unit]
ConditionPathExists=/data/klex/secrets/mqtt-password
[Service]
LoadCredential=mqtt-password:/data/klex/secrets/mqtt-password
```

The service reads `$CREDENTIALS_DIRECTORY/mqtt-password`. Without the condition, a missing file
is a failed unit, which undoes an update. Never put secrets into the image or an update.

### Logs and metrics

The journal on the device always works. Sending is an option: with `KLEX_TELEMETRY_URL`, the
image contains Fluent Bit, which sends the journal and metrics (CPU, memory, disk, network,
temperature) with OTLP over HTTPS, for example to an OpenTelemetry Collector or Grafana Alloy.

```bitbake
KLEX_TELEMETRY_URL = "https://otel.example.com"    # a name, not an IP address
```

It can be set in the kas file, in `.env` or as variable in CI. The address is not a secret: it is
part of the image and of the board report. Never put a token into it.

Every device needs its own token, it is sent as `Authorization: Bearer`. Without it, nothing
is sent. The token is never part of the image. Put it into the secrets of the device as
`telemetry-token` with `klex provision --secrets`, or later over SSH:

```bash
ssh root@<device> 'umask 077; cat > /data/klex/secrets/telemetry-token
  systemctl restart klex-telemetry' < token
```

If the server does not have a certificate of a public CA, put its CA into
`/data/klex/secrets/telemetry-ca.crt`. Without a connection, up to 64 MB are kept in `/data`, then the
oldest data is dropped. A server that is not reachable does not undo an update.

A product adds sources with a file in `/etc/klex/telemetry.d`, see `10-system.yaml` of
`klex-telemetry`. Available plugins: `fluentbit_%.bbappend`.

## Security

| Attack                                          | Protection                                                    |
| ----------------------------------------------- | ------------------------------------------------------------- |
| changed or foreign kernel                       | U-Boot verifies the signature                                 |
| changed system                                  | dm-verity, the root hash is signed                            |
| changed boot command in the U-Boot environment  | only the two slot variables are read                          |
| serial console                                  | prod: neither U-Boot prompt nor login                         |
| network                                         | firewall, only SSH with a key is open                         |
| manipulated or old update                       | signature, product and version are checked first              |
| programs in `/data`, access to raw memory       | mounted without exec and devices, kernel lockdown in prod     |

Limits:

- **U-Boot itself is not verified.** That needs keys in the SoC and depends on the board.
  Until then, somebody with physical access can replace it.
- `/data` is not encrypted, on purpose: the base stays simple. Planned as option for boards with a
  TPM: Rugix can encrypt it with a key in the TPM (`luks2-tpm2`). A key in a file on the same disk
  would not protect anything.
- Apps run as root if their service does not set another user. `KLEX_APP_CERT` separates the keys, it does
  not isolate a malicious app. Without it, whoever can sign apps can also sign updates.
- Software in container apps is not part of the SBOM of the system.
- `docker` is only tested in QEMU, not on the Raspberry Pi.
- Root can select the other slot, which may contain the previous version.
- Outgoing connections are not restricted.
- With `KLEX_TELEMETRY_URL`, the complete journal leaves the device. Software must not log secrets.
- `/data/klex/secrets` is on the unencrypted `/data`. Use tokens per device that can be revoked.

## Machines

Every board has a page with the same chapters: state, hardware, start and updates,
security, provisioning, tests and files. Overview: [docs/machines](docs/machines/README.md).

| Machine             | Example                 | State                       | Page |
| ------------------- | ----------------------- | --------------------------- | ---- |
| `klex-qemuarm64`    | `examples/qemuarm`      | tested                      | [QEMU arm64](docs/machines/qemuarm64.md) |
| `klex-raspberrypi4` | `examples/raspberrypi4` | tested on the device        | [Raspberry Pi](docs/machines/raspberrypi.md) |
| `klex-raspberrypi5` | `examples/raspberrypi5` | only built, signature not checked | [Raspberry Pi](docs/machines/raspberrypi.md) |
| Compute Module      |                         | planned                     | [Raspberry Pi](docs/machines/raspberrypi.md) |

## Add a board

**The board implements, the base checks.** The base creates the boot command, partitions,
U-Boot environment config, Rugix config and login console from a few values.

1. Copy `kas/bsp/qemuarm64.yml` to `kas/bsp/<board>.yml` and fill in the values. They are
   explained in the file.
2. Create `layers/meta-bsp-<board>` with what depends on the hardware:
   - the machine `klex-<board>` in `conf/machine`, which includes the one of the vendor
   - a working U-Boot and kernel, usually from the layer of the vendor
   - if their recipes have other names than `u-boot` and `linux-yocto`: a `.bbappend` with
     `require recipes-bsp/u-boot/klex-u-boot.inc` or `require recipes-kernel/linux/klex-kernel.inc`
   - the public key (`KLEX_KEY_DTB`) in the control device tree of U-Boot
   - drivers for disk and watchdog, two copies of the U-Boot environment
   - `provision.py`, which loads images onto the board, and `KLEX_BSP_PROVISION` in `layer.conf`
3. Create `examples/<board>/kas.yml` and `dev.yml` and build them. The build stops at
   everything that is missing and says how to fix it.
4. Write `docs/machines/<board>.md` with the chapters of [docs/machines](docs/machines/README.md).
5. Test update, fallback, a broken kernel and power loss on the device. The build cannot
   prove how the hardware behaves.

| When               | Checks of the build                                                               |
| ------------------ | --------------------------------------------------------------------------------- |
| at the start       | values of product and board, keys, whether the board can do the boot flow         |
| before compiling   | kernel: drivers, dm-verity, firewall, hardening                                   |
| before compiling   | U-Boot: verifies images, cannot be interrupted, environment is stored and protected |
| finished image     | key in U-Boot, signature, root hash, sizes, logins, SBOM, contract of `provision.py` |

`provision.py` contains one class with `find()`, `write()` and optionally `read()`. The
contract is in [cli/klexcli/board.py](cli/klexcli/board.py), an example in
[layers/meta-bsp-qemuarm64/provision.py](layers/meta-bsp-qemuarm64/provision.py).

Limits: only `uboot` and `rpi-tryboot` as boot flow and only GPT disks. There is no space reserved for a
bootloader on the same disk yet, such a board needs its own `WKS_FILE`.

## Repo layout

```
klex-os/
├── klex, cli/                  the klex command (Python, standard library only)
├── kas/
│   ├── base.yml                upstream layers (pinned commits) and distro
│   ├── bsp/<board>.yml         values of a board
│   └── flavour/dev.yml, ci.yml
├── layers/
│   ├── meta-platform-core/     the base
│   │   ├── conf/distro/        distro klex, defaults of all KLEX_ variables
│   │   ├── classes-*/          image class and build checks
│   │   ├── lib/klex/           rules of the checks, signing, dm-verity
│   │   └── recipes-*/
│   └── meta-bsp-<board>/       only what is special about a board
├── examples/<board>/           an example product per board
├── tests/
├── docs/architecture.md, docs/machines/  one page per board family
└── mise.toml                   tools and tasks for working on klex-os
```

One branch per Yocto LTS release, `wrynose` is the default branch.

## Tests

| Command             | Tests                                                                         |
| ------------------- | ----------------------------------------------------------------------------- |
| `mise run test:cli` | the klex command, a few seconds                                               |
| `mise run test:qemu` | builds a prod image and tests start, updates, fallback and attacks in QEMU, about 10 minutes with a filled cache |

`tests/rpi.sh` tests updates and fallback on a real Raspberry Pi, see the comment in the file.
It overwrites the slots of the device.

`test:qemu` uses its own keys in `build/qemu`. Other tasks: `mise tasks`.

## License

[MIT](LICENSE). Patches (`*.patch`) have the license of the software they change. Images built with
klex-os contain software with other licenses, see the SBOM.
