# AGENTS.md

Context for AI agents working in this repo.

## What this repo is

Custom embedded linux platform built with yocto. Targeting different hardware platforms, but with common os and tools. The main goal is to have a single, unified build system and configuration that can produce images for multiple boards with minimal duplication.

## Toolchain

| Tool     | Notes                                                        |
| -------- | ------------------------------------------------------------ |
| `mise`   | task runner, the sole task interface                         |
| `podman` | must be installed on the host (macOS: `podman machine start`) |

`kas-container` 5.2 is managed by mise and runs the kas image (`KAS_CONTAINER_IMAGE`) with podman.
Always call it through `mise run kas`, which passes the named volumes via `--runtime-args`.

## Key commands

```bash
mise run cache:check    # verify volumes are writable and case-sensitive
mise run cache:info     # disk usage of the volumes
mise run kas <args>     # run kas-container, e.g. mise run kas build kas/base.yml:kas/bsp/<board>.yml
mise run kas shell <config>  # interactive BitBake shell
./klex build <config>   # build, finished images in build/images
./klex keys [config]    # create or check the keys of a product
./klex release [config] # prod build with signed update in build/releases
./klex provision        # load an image onto a device
mise run test:cli       # tests of the klex command, a few seconds
mise run qemu           # start the last QEMU dev build with a console
mise run test:qemu      # prod build + update/fallback tests in QEMU, run after changes to updates or boot
mise run clean          # delete the work volume, keep downloads and sstate
```

## Volumes

| Volume (variable in `mise.toml`)           | Container path     | Used as        |
| ------------------------------------------ | ------------------ | -------------- |
| `klex-os-downloads` (`KLEX_VOL_DOWNLOADS`) | `/cache/downloads` | `DL_DIR`       |
| `klex-os-sstate` (`KLEX_VOL_SSTATE`)       | `/cache/sstate`    | `SSTATE_DIR`   |
| `klex-os-work` (`KLEX_VOL_WORK`)           | `/yocto`           | `KAS_WORK_DIR` |

The repo is mounted at `/repo`. Build output is in `/yocto/build`, not on the host.

## klex-os as a library

Products live in their own repos and include klex-os through kas (`examples/qemuarm` is the starting point).

- `kas/base.yml` + `layers/meta-platform-core` (distro `klex`) are the core. Nothing product- or
  board-specific belongs there.
- Every image uses `inherit klex-image` (read-only rootfs). Persistent data belongs in `/data`.
- Products must set `KLEX_PRODUCT_ID/NAME/VERSION`, the environment must contain `KLEX_PUB_KEY` (checked by `klex-config-check.bbclass`, defaults in `klex.conf`).
- `examples/<board>` is one example product per board. Examples must not change the base.
- klex-os layers are declared under the repo key `klex-os` without `url`. Standalone, that is this
  repo; a product adds `url`/`commit`. Never rename the key and never use `path: layers/...`.
- The kas file is the only interface. The mise tasks are for working on klex-os itself, products do not inherit them.

## kas file composition

A build config includes `kas/base.yml`, one `kas/bsp/<board>.yml` and optionally a
flavour, and sets the product variables. See `examples/qemuarm/kas.yml`.

- `base.yml`: upstream layers (pinned commits, Wrynose), distro `klex`
- `bsp/<board>.yml`: `machine:`, board layers and the `KLEX_BSP_*` values, no includes. Currently only `qemuarm64`.
- Boot chain: U-Boot verifies `fitImage` (FIT signature), `klex-init` opens the system with dm-verity. Slot images are made in `klex-image.bbclass` and `lib/klex`. Never write into `system.img` afterwards, this breaks the root hash.
- The base checks, the BSP implements: put hardware specific code into the BSP layer and add a check with a helpful message to `lib/klex`.
- Never print, commit or replace private keys. They are created only by `cli/klexcli/keys.py`.
- `cli/` is Python with the standard library only. The board part of provisioning belongs to `provision.py` of the BSP layer, questions and safety checks to `cli/`.
- Software on the device outside of the rootfs belongs into `KLEX_SBOM_RECIPES`, bundled libraries into `CYCLONEDX_EXTRA_BOM_FILES`. Else it is missing in the SBOM.
- `tests/layers` is only for `test:qemu`, never include it in a product.
- Boot script, partitions, Rugix and env config are generated from `KLEX_BSP_*` in `meta-platform-core`. Do not copy them into a BSP. The checks are in `lib/klex`.
- `examples/<board>/kas.yml` is the prod build, `dev.yml` adds the dev flavour.
- `flavour/dev.yml`: debug tools and open root login. Without it, the build is a prod build.

Upstream layers are checked out in the work volume (`/yocto`). Never edit files there.

## Branches

One branch per Yocto LTS release, named like it. `wrynose` is the default branch, there is no `main`.
Work happens in feature branches. Versions of klex-os are tags (`v<major>.<minor>.<patch>`).

## Never commit

`src/external/`, `build/`, `downloads/`, `sstate-cache/` — all git-ignored for good reason.

## Adding a new BSP

1. Copy `kas/bsp/qemuarm64.yml` to `kas/bsp/<board>.yml` and fill in the `KLEX_BSP_*` values
2. Add `examples/<board>/kas.yml` and build with `./klex build examples/<board>/dev.yml`
