# klex-os

Embedded Linux platform based on **Yocto Wrynose (6.0 LTS)**. The base is the
same on every board and in every product: distro `klex`, read-only rootfs,
updates and device identity. Products reference klex-os in their kas file.

The only board so far is QEMU arm64.

Diagrams (German): [docs/architecture.md](docs/architecture.md)

---

## Use klex-os in a product

A product is its own repo. Its kas file references klex-os and includes
`kas/base.yml`, everything else (boards, layers, images) is up to the product:

```yaml
header:
  version: 14
  includes:
    - repo: klex-os
      file: kas/base.yml

repos:
  klex-os:
    url: https://github.com/klab365/klex-os.git
    branch: wrynose # pin with "commit:" for releases

machine: qemuarm64

local_conf_header:
  product: |
    KLEX_PRODUCT_ID = "acme-gateway"
    KLEX_PRODUCT_NAME = "ACME Gateway"
    KLEX_PRODUCT_VERSION = "1.0.0"
```

### Product variables

The build stops immediately if a required variable is missing or invalid.

| Variable               | Required   | Meaning                                                     |
| ---------------------- | ---------- | ----------------------------------------------------------- |
| `KLEX_PRODUCT_ID`      | yes        | technical id, `IMAGE_ID` in `/etc/os-release`               |
| `KLEX_PRODUCT_NAME`    | yes        | display name, also in the login banner                      |
| `KLEX_PRODUCT_VERSION` | yes        | product version, independent of the klex-os version         |
| `KLEX_UPDATE_CERT`     | by `klex`  | path of the certificate for updates     |
| `KLEX_PUB_KEY`         | yes        | public key for SSH as root, from the environment (`.env`). Several: separated by `;` |
| `KLEX_BOOT_KEY`        | by `klex`  | private RSA key (PEM) that signs the boot image             |
| `KLEX_BUILD_TYPE`      | no, `prod` | `dev` is set by `kas/flavour/dev.yml`                       |
| `KLEX_HOSTNAME_PREFIX` | no, id     | the device adds a suffix: `acme-gateway-3f9a2c`             |
| `KLEX_TIMEZONE`        | no, `UTC`  | time zone                                                   |
| `KLEX_SYSTEM_SIZE`     | no, `1GiB` | size of one A/B slot                                        |


Build it with plain kas: `KLEX_PUB_KEY="$(cat ~/.ssh/id_ed25519.pub)" kas-container --runtime-args "-e KLEX_PUB_KEY" build kas.yml`. `examples/`
contains one example product per board, currently `examples/qemuarm`.

Images use `inherit klex-image`, which makes the rootfs read-only.

On macOS the build must be in a podman volume, because Yocto needs a
case-sensitive file system. See the `kas` task in `mise.toml` for the arguments.

---

## Repo layout

```
klex-os/
├── kas/
│   ├── base.yml                ← upstream layers (pinned) and distro, always first
│   ├── bsp/qemuarm64.yml       ← one file per board
│   └── flavour/
│       ├── dev.yml             ← dev build: debug tools, root login without password
│       └── ci.yml              ← CI cache paths
├── layers/
│   ├── meta-platform-core/     ← distro, image class, updates, board checks
│   └── meta-bsp-qemuarm64/     ← only what is special about the board
├── cli/, klex                  ← the klex command
└── examples/                   ← one example product per board
```

## Work on klex-os

Requires `mise` and `podman`, on macOS and Linux. Podman may run without root. Docker is not
supported.

```bash
mise install
cp .env.example .env                           # enter KLEX_PUB_KEY, the public SSH key
./klex build examples/qemuarm/dev.yml         # dev build, result in build/images
mise run qemu                                 # start it, login as root without password on the console
mise run test:qemu                            # prod build, tests updates in QEMU
```

`kas.yml` of the example is the prod build and needs `KLEX_UPDATE_CERT`. Both
QEMU tasks need `qemu-system-aarch64` on the host (`brew install qemu`). The test uses its own keys in `build/qemu`.

## The klex command

`./klex` without arguments asks what to do. Everything can also be given as option,
then it runs without questions, for example in CI.

| Command                      | Does                                                               |
| ---------------------------- | ------------------------------------------------------------------ |
| `klex build [config]`        | builds and copies the finished images to `build/images`            |
| `klex keys [config]`         | creates the keys of a product, later checks them, `--renew`        |
| `klex release [config]`      | prod build with signed update, result in `build/releases`          |
| `klex provision [config]`    | loads an image onto a device: `--image`, `--device`, `--yes`       |
| `klex kas <args>`            | runs `kas-container` with the volumes, e.g. `klex kas shell <config>` |

### Keys and releases

`klex keys` creates the keys of a product once. Prod builds use them automatically,
nothing has to be set in the kas file.

| Where                              | What                                              |
| ---------------------------------- | ------------------------------------------------- |
| `~/.klex/keys/<product id>/`       | private keys, never in git (`KLEX_KEYS_DIR`)      |
| `keys/` next to the kas file       | public keys, **commit them**                      |

**Save a copy of the private keys, for example in 1Password.** If `boot.pem` is lost,
delivered devices cannot be updated anymore. klex never replaces existing keys and
refuses private keys that do not fit to the committed public ones.

- `update-ca.key` is only needed for `klex keys --renew` and can be stored offline.
- Devices check the certificate of the signer when they install an update. It is valid
  for two years, klex warns 90 days before. Older releases have to be signed again then.

`klex release` refuses dev builds, uncommitted changes (`--allow-dirty`) and versions
that were already released. The directory contains the image, the signed update, the
SBOM and checksums.

The SBOM is created by [meta-cyclonedx](https://github.com/iris-GmbH/meta-cyclonedx) with
every build. `sbom.cdx.json` lists all components in the CycloneDX format, also the kernel,
U-Boot and the Rust libraries of Rugix. `vex.cdx.json` lists vulnerabilities that are
fixed by patches or do not apply. Open vulnerabilities are not checked yet. If a recipe
installs something that contains other software, it adds the list with
`CYCLONEDX_EXTRA_BOM_FILES`.

`klex provision` takes the board from the kas file. It selects the image, looks for
devices, asks before it deletes anything, compares the written content and logs every
device in `build/provision-log.jsonl`. It never writes to internal disks.

The board only implements the access to the device in `provision.py` of its BSP layer
(`find`, `write`, `read`). The contract is in `cli/klexcli/board.py` and is
checked by the build. Example: `layers/meta-bsp-qemuarm64/provision.py`.

## Updates

Rugix Ctrl with two slots, the kernel is part of the slot. The new system is
started once and confirmed by `klex-boot-confirm` after 30 seconds without failed
units. In all other cases the next start leads back to the old slot.

`KLEX_UPDATE_CERT` is installed as the trusted root. Bundles must be signed with a
certificate of this CA. SHA-1 certificates are rejected.

An update is rejected if it is not signed, made for another product or, in prod
builds, older than the running version.

## Security

Every step verifies the next one:

```
U-Boot (public key built in) -> signed boot image -> root hash -> system (dm-verity)
```

- The boot image contains the kernel, `klex-init` and the root hash of the system.
  Changing the kernel or a single byte of the system stops the start of this slot.
- The boot logic is part of U-Boot. Only the two slot variables are read from the
  stored environment. Prod builds cannot be interrupted on the serial console.
- Firewall: only SSH is open. A product opens ports with files in
  `/etc/klex/firewall.d`, for example `tcp dport 443 accept`.
- Kernel lockdown and no raw memory access in prod builds, hardened sysctl settings,
  no programs or devices on `/data`.

Limits:

- **U-Boot itself is not verified yet.** That needs keys in the SoC and depends on the
  board. Until then, somebody with physical access can replace U-Boot.
- `/data` is not encrypted.
- Root can select the other slot, which may contain the previous version.

The keys are created with `klex keys`, see [Keys and releases](#keys-and-releases).

Dev builds use the public key pair in `layers/meta-platform-core/files/keys`. Prod
builds refuse it.

## Persistent data

The rootfs is read-only. These paths survive reboots and updates:

| Path              | Content                                                        |
| ----------------- | -------------------------------------------------------------- |
| `/data`           | application data, SSH host key in `/data/klex`                 |
| `/var/log`        | journal, at most 64 MB                                         |
| `/etc/machine-id` | identity of the device                                         |

A product adds more with files in `/etc/rugix/state`, see `klex.toml` of
`klex-rugix-conf`.

## Add a board

1. Copy `kas/bsp/qemuarm64.yml` to `kas/bsp/<board>.yml` and fill in the values.
2. Add `layers/meta-bsp-<board>` with what depends on the hardware:
   - a working U-Boot and kernel, usually from the layer of the vendor
   - if their recipes are not named `u-boot` and `linux-yocto`: one `.bbappend` each
     with `require recipes-bsp/u-boot/klex-u-boot.inc` and
     `require recipes-kernel/linux/klex-kernel.inc`
   - the public key (`KLEX_KEY_DTB`) in the control device tree of U-Boot
   - drivers for disk and watchdog, two copies of the U-Boot environment
   - `provision.py` and `KLEX_BSP_PROVISION`, so that `klex provision` can load images
3. Add `examples/<board>/kas.yml` and `dev.yml` and build them. The build stops at
   everything that is missing and says how to fix it.

The base generates the boot command, partition layout, U-Boot environment config,
Rugix config and login console from these values. The build checks:

| When                  | Check                                                                      |
| --------------------- | -------------------------------------------------------------------------- |
| start of the build    | all `KLEX_BSP_*` values are set and valid                                  |
| start of the build    | the board is able to do the chosen `KLEX_BSP_BOOT_FLOW`                     |
| before compiling      | kernel: drivers, dm-verity, firewall and hardening are built in            |
| before compiling      | U-Boot: verifies images, cannot be interrupted, environment is stored and protected |
| finished image        | key, signature and root hash match, sizes, update tools                    |

The watchdog is started by U-Boot if it has a driver for the board, otherwise by
`KLEX_BSP_UBOOT_WATCHDOG`. If neither is possible, the board report warns: a kernel
that freezes before systemd starts then stays frozen.

The result is printed as a board report. The build cannot prove how the hardware
behaves, so test update, rollback, a broken kernel and power loss on the device.

Limits: only U-Boot as boot flow and a GPT disk. A SoC that loads its bootloader from this disk needs its own `WKS_FILE`.
