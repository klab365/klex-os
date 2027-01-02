# AGENTS.md

Context for AI agents working in this repo. What klex-os does and how it is used is in
[README.md](README.md), read it first. This file contains how the parts work together, the
rules and the traps.

## What this repo is

A Yocto platform (Wrynose, 6.0 LTS) that products include as a library through kas. Goal:
the same secure base on every board, a new board needs as little as possible, and mistakes
are found by the build instead of on the device. The base stays simple: secure start, reliable
updates with fallback and logs, the same on every board. Everything else belongs into a product.

Three parts with clear borders:

| Part                              | Contains                                  | Must not contain        |
| --------------------------------- | ----------------------------------------- | ----------------------- |
| base: `layers/meta-platform-core` | everything that is equal everywhere, all checks | board or product specifics |
| board: `kas/bsp/<board>.yml`, `layers/meta-bsp-<board>` | values, drivers, `provision.py` | copies of generated files |
| `klex`, `cli/`                    | build, keys, release, provisioning        | board specifics         |

## Commands

```bash
./klex build examples/qemuarm/dev.yml          # dev build, result in build/images
./klex kas shell examples/qemuarm/dev.yml -c "bitbake -n example-image"   # quick check of recipes
./klex kas shell examples/qemuarm/dev.yml      # interactive BitBake shell
mise run test:cli                              # after changes in cli/ or a provision.py
mise run test:qemu                             # after changes to boot, updates, kernel, U-Boot or security
mise run qemu                                  # start the dev image, needs a terminal
tests/rpi.sh <ip> <directory>                  # after changes to the Raspberry Pi, overwrites its slots
mise run cache:info                            # disk usage of the volumes
mise run clean                                 # delete the work volume, asks first
```

- Builds need `KLEX_PUB_KEY` in the environment or in `.env`.
- Always use `klex` or `mise run kas`, never `kas-container` directly: klex passes the volumes.
- `klex release` and prod builds need real keys. For tests, set `KLEX_KEYS_DIR` to a
  directory below `build/` and remove the keys and `examples/*/keys` afterwards.

## Where things are

| Topic                         | Place                                                               |
| ----------------------------- | ------------------------------------------------------------------- |
| defaults of `KLEX_` variables | `conf/distro/klex.conf`                                             |
| check of all values           | `classes-global/klex-config-check.bbclass`, `lib/klex/bsp.py`       |
| check of kernel and U-Boot    | `classes-global/klex-bsp-check.bbclass`, `lib/klex/bsp.py`          |
| check of the image, board report | `lib/klex/image.py`                                              |
| slot images, bundle           | `classes-recipe/klex-image.bbclass`, `lib/klex/{image,fit,verity}.py` |
| boot flow of the Raspberry Pi | `lib/klex/tryboot.py`, `files/wic/klex-ab-tryboot.wks.in`          |
| boot command of U-Boot        | `recipes-bsp/u-boot/files/klex-boot.cmd.in`, `klex-u-boot.inc`      |
| kernel options                | `recipes-kernel/linux/klex-kernel.inc` and `files/*.cfg`            |
| start of the verified system  | `recipes-bsp/klex-init`                                             |
| partitions, Rugix, env config | `recipes-bsp/klex-board`, `files/wic/klex-ab.wks.in`                |
| confirmation, update check, persistent paths | `recipes-core/klex-rugix-conf`                       |
| logs and metrics to a server  | `recipes-core/klex-telemetry`, `recipes-extended/fluentbit`, `lib/klex/telemetry.py` |
| apps                          | `lib/klex/apps.py` translates `KLEX_APP_RUNTIMES` to `RUGIX_FEATURES` of `meta-rugix`, `KLEX_APP_CERT` in `recipes-core/klex-rugix-conf`, examples in `tests/apps` |
| Docker                        | `kas/apps-docker.yml`, `dynamic-layers/virtualization-layer`, `recipes-kernel/linux/files/klex-docker.cfg` |
| image for app developers      | `/sdk`, built by `/.github/workflows/sdk.yml`. `sdk/test.sh` runs the commands of `sdk/README.md` |
| secrets of a device           | `cli/klexcli/secrets.py`, `recipes-core/klex-secrets`, `secrets_place` in `lib/klex/image.py` |
| firewall, sysctl, mounts      | `recipes-core/klex-hardening`                                       |

Paths are relative to `layers/meta-platform-core`.

How an image is made: rootfs → ext4 → `do_klex_slot` appends the dm-verity tree and signs
the boot image that contains the root hash → `do_image_wic` → `do_klex_check_image` checks
everything and writes the board report and `*.klex.json`, which tells `klex` the files.

## Rules

Base and boards
- The base checks, the board implements. For everything a board can do wrong, add a check to
  `lib/klex` with a message that says how to fix it. Test it with a wrong value.
- Boot command, partitions, Rugix and env config are generated from `KLEX_BSP_*`. Never copy
  them into a board layer.
- klex-os layers are declared under the repo key `klex-os` without `url`: here it is this
  repo, a product adds the `url`. Never rename the key, never use `path: layers/...`.
- Settings of a product are always `KLEX_` variables. Names of Rugix or Yocto layers stay inside of the base.
- Every image uses `inherit klex-image`. Persistent data belongs in `/data`,
  secrets of a device in `/data/klex/secrets`, never in the image or an update.
- Pin upstream layers to commits in `kas/base.yml`.

Security
- Never print, commit or replace private keys. Only `cli/klexcli/keys.py` creates them. The
  only committed keys are `files/keys/dev-boot-INSECURE.pem` and `/sdk/keys/dev-app-signer-INSECURE.key`, prod
  builds refuse them.
- Private keys from the environment are removed from it at once (`Project.secrets`). Never pass
  them as argument, log them or write them outside of `Keys.temporary`.
- No answer is never a success: an update is only confirmed if systemd answers.
- A change that weakens prod needs a reason and a line in the limits of the README.
- Software on the device outside of the rootfs belongs into `KLEX_SBOM_RECIPES`, bundled
  libraries into `CYCLONEDX_EXTRA_BOM_FILES`.

klex
- Python with the standard library only. Questions and safety checks belong into `cli/`,
  access to the device into `provision.py` of the board.
- Everything that klex asks must also work as option. Without a terminal it must not wait.
- Incompatible changes to `cli/klexcli/board.py` increase `CONTRACT`.

Repo
- Write everything in simple English: documentation, comments, messages, commits and pull requests,
  also if the user writes in another language.
- `examples/<board>/kas.yml` is the prod build, `dev.yml` adds the dev flavour.
- `tests/layers` is only for `test:qemu`, never include it in a product.
- Commits and titles of pull requests are [Conventional Commits](https://www.conventionalcommits.org):
  `<type>: <what changes>`, e.g. `feat: add container apps`. Types: `feat`, `fix`, `docs`, `test`, `refactor`,
  `build`, `ci`, `chore`. Changes that break something for users get a `!`: `feat!: ...`.
- Merge with squash, the title of the pull request becomes the commit. release-please makes the versions of
  `klex-sdk` from it: `fix` 0.1.1, `feat` 0.2.0, other types no release. Only changes in `sdk/` count. Without
  a valid type, there is silently no release. Never edit `sdk/version.txt`, `sdk/CHANGELOG.md` or
  `.release-please-manifest.json` by hand.
- Work in feature branches, merge with a pull request into `wrynose`. There is no `main`.
- Never commit `build/`, `.env` or `examples/*/keys/`.
- Keep README.md, this file, `docs/architecture.md` and `docs/machines` up to date. All pages in
  `docs/machines` have the chapters of its README, a new board gets its own page.

## Traps

- `rpi-tryboot`: Rugix expects boot A and B as partitions 2 and 3, `uboot` has them as 2 and 4.
  It changes the boot partition after an update unless the partition contains `boot.img`.
- macOS mounts a card as soon as nobody has it open and creates files on it. `provision.py` has
  to keep it open between writing and comparing.
- Options like `program_pubkey=1` in a `config.txt` for `recovery.bin` change the chip of the
  Raspberry Pi and can never be undone. Never add them without an explicit order.
- `system.img` must not be changed after `do_klex_slot`, also not by wic (`--label` writes
  into it). It would break the root hash.
- Use `IMAGE_LINK_NAME`, not `IMAGE_NAME`, for files of earlier tasks: its time stamp is newer
  if only a later task runs again.
- U-Boot `.cfg` files in `SRC_URI` are read from the layer. Generated options are merged in
  `do_configure:append` of `klex-u-boot.inc`.
- `KERNEL_EXTRA_FEATURES` of `linux-yocto` is applied last and turns the firewall into modules.
- Fluent Bit: `tls.verify_hostname` is off by default, an include without a match stops it, and
  without `retry_limit: no_limits` data is lost. Not every combination of its options compiles.
- A failed unit undoes an update. Services that depend on the network need `Restart=always` and
  `StartLimitIntervalSec=0`.
- `KLEX_APP_CERT` only applies with `rugix-ctrl apps install --root-cert /etc/rugix/app-root.crt`. Never add it
  to `roots` in `ctrl.toml`, the key for apps could then sign updates of the system.
- Apps are in `/run/rugix/state/apps`, which stays executable, `/data` is `noexec`. Rugix only undoes
  the update of a binary app if `systemctl start` fails, so apps need `Type=notify`.
- `rugix-bundler` fails if the output file has no directory, use `./app.rugixb`.
- The version and checksums of Rugix are in `rugix-binaries.inc`, `klex.conf` and `sdk/Containerfile`.
- Persistent paths of Rugix need an existing mount point in the image and cannot be in `/var/lib`, `/var/cache`,
  `/var/spool` or `/srv` (volatile overlay). If Rugix fails at the start, the confirmed slot still starts with
  only a warning on the console, but every update is undone. The image check finds both.
- Docker must not create firewall rules (`iptables: false`), `klex-hardening` owns them. Kernel options for it have
  to be built in, prod kernels refuse modules.
- Dev and prod builds replace each other in the deploy directory, `klex build` copies them out.
- The image has no `timeout`, `netstat` or `chrt`, `dd` has no `conv=`, and BusyBox `head` and `tail` need `-n`.
- Changing the CPUs of the podman machine invalidates the parse cache, the next build can
  report a changed basehash once.
- The podman machine on macOS caches mounted files for a moment. Do not reuse the name of a
  file that was just deleted or replaced.
- In scripts with `pipefail`, `| grep -q` can fail although it matches. See `tests/qemu.sh`.
- mise sets the variables of `mise.toml` again for every tool, so `.env` is only read by klex.
