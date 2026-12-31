# QEMU arm64

Virtual board for development and tests, and the reference for boards with U-Boot.
Structure of this page: [machines](README.md).

## 1. State

| | `klex-qemuarm64` |
|---|---|
| Image | tested |
| A/B updates with fallback | tested |
| Signature of the boot image | checked, tested |
| Provisioning | `klex provision` to a virtual disk |
| Key in the chip | not possible, there is no chip |

## 2. Hardware

| | |
|---|---|
| Storage | virtual disk `vda`, and flash for U-Boot and its environment |
| Console | `ttyAMA0`, directly in the terminal |
| Watchdog | `i6300esb`, started by U-Boot |
| TPM | none, QEMU could emulate one |
| Network | SSH on port 2222 of your computer |

## 3. Start and updates

U-Boot selects the slot. The confirmed one is stored in the U-Boot environment in the flash, in
two copies because of power loss.

| Nr. | Partition | Content |
|---|---|---|
| 1 | config | state of Rugix, secrets until the first start |
| 2 | boot A | `fitImage`, signed |
| 3 | system A | dm-verity, read-only |
| 4 | boot B | like 2 |
| 5 | system B | like 3 |
| 6 | data | everything persistent |

- An update is started exactly once, without confirmation the old version comes back.
- If the signature is wrong, U-Boot resets and takes the confirmed slot.
- Updates do not replace U-Boot.

## 4. Security

### Chain of trust

```mermaid
flowchart LR
  uboot["U-Boot<br/>public key built in"] -- "verifies signature" --> boot["fitImage<br/>kernel, klex-init, root hash"]
  boot -- "dm-verity" --> system["System"]
```

The start of the chain, U-Boot itself, is not verified.

### Keys

| | dev | prod |
|---|---|---|
| Key | public, in the repo | own `boot.pem` of `klex keys`, RSA 4096 |
| Where the public part is | in U-Boot | in U-Boot |

### Attacks

| Attack | Protection |
|---|---|
| Changed kernel or system | prevented |
| Changed boot command in the U-Boot environment | prevented, only the two variables of the slot are read |
| Interrupt the start on the console | prevented in prod |
| Replaced U-Boot | not prevented |

## 5. Provisioning

```bash
./klex build examples/qemuarm/dev.yml
mise run qemu                      # prepares the disk and starts, quit: Ctrl-A, X
mise run qemu --reset              # with a new, empty disk
```

| Problem | Solution |
|---|---|
| `QEMU is running` | quit the running QEMU: Ctrl-A, X |
| Port 2222 is in use | set `KLEX_QEMU_SSH_PORT` |

## 6. Tests

`mise run test:qemu` builds two prod images and tests start, updates, fallback, attacks and power
loss. Nothing has to be tested by hand.

## 7. Files

| Topic | Place |
|---|---|
| Values of the board | `kas/bsp/qemuarm64.yml` |
| Machine, U-Boot, kernel, `provision.py` | `layers/meta-bsp-qemuarm64` |
| Start of QEMU | `tests/qemu-vm.sh`, `tests/qemu-run.sh` |
| Tests | `tests/qemu.sh` |
| Example | `examples/qemuarm` |
