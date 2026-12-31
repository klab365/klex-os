# Raspberry Pi

Raspberry Pi 4, Raspberry Pi 5 and Compute Module. Structure of this page: [machines](README.md).

## 1. State

| | Pi 4 | Pi 5 | Compute Module with eMMC |
|---|---|---|---|
| Machine | `klex-raspberrypi4` | `klex-raspberrypi5` | none yet |
| Image | tested on the device | builds, but did not boot in the hardware test | planned |
| A/B updates with fallback | tested | not tested | planned |
| Signature of the boot image | checked, tested | not checked yet | planned |
| Provisioning | SD card | SD card | planned: USB with `rpiboot` |
| Key in the chip | not intended, see [Security](#4-security) | planned | planned |

Raspberry Pi OS Lite booted with Ethernet on the same Pi 5 and EEPROM, but from a different
SD card. The cause of the klex-os boot failure is not confirmed.

The Compute Module still needs a machine, a file in `kas/bsp` and a `provision.py` that calls
`rpiboot`. There is no machine for the Compute Module Lite with SD card yet either.

## 2. Hardware

| | Pi 4 | Pi 5 | Compute Module with eMMC |
|---|---|---|---|
| Storage | SD card | SD card | eMMC, soldered |
| Bootloader | EEPROM, a part in `boot.img` | EEPROM | EEPROM |
| Console, 115200 baud, 3.3 V | GPIO header: pin 6 GND, 8 TX, 10 RX | debug connector between the HDMI ports | depends on the carrier board |
| Watchdog | `/dev/watchdog0` | `/dev/watchdog0` | open |
| TPM | none | none | none, depends on the carrier board |

Not in the image: graphics, Wi-Fi and Bluetooth. The firmware for Wi-Fi and Bluetooth has an own
license, a product has to add it itself.

## 3. Start and updates

There is no U-Boot. The bootloader in the EEPROM selects the slot with `autoboot.txt` (*tryboot*).

| Nr. | Partition | Content |
|---|---|---|
| 1 | config | `autoboot.txt`, state of Rugix, secrets until the first start, on the Pi 4 the bootloader |
| 2 | boot A | `boot.img` and its signature `boot.sig` |
| 3 | boot B | like 2 |
| 4 | system A | dm-verity, read-only |
| 5 | system B | like 4 |
| 6 | data | everything persistent |

- `boot.img` contains the kernel, device trees, `klex-init`, the root hash of the system and on the
  Pi 4 a part of the firmware. An update replaces all of it.
- An update is started exactly once, without confirmation the old version comes back.
- If the signature is wrong, the bootloader directly starts the confirmed slot.
- Updates do not replace the bootloader in the EEPROM.

## 4. Security

### Chain of trust

```mermaid
flowchart LR
  eeprom["Bootloader in the EEPROM<br/>public key"] -- "verifies signature<br/>(only Pi 4)" --> boot["boot.img<br/>kernel, klex-init, root hash"]
  boot -- "dm-verity" --> system["System"]
```

The start of the chain, the bootloader in the EEPROM, is not anchored in the chip.

### Keys

| | dev | prod |
|---|---|---|
| Key | public, in the repo | own `boot.pem` of `klex keys`, RSA 2048 |
| Where the public part is (Pi 4) | in the EEPROM | in the EEPROM |
| Afterwards, the Pi 4 starts | only images with the dev key | only images of this product |

The firmware only supports RSA 2048. If `boot.pem` is lost, no more updates are possible that the
device starts.

### Attacks

| Attack | Pi 4 | Pi 5 | with the key in the chip |
|---|---|---|---|
| Changed kernel | prevented | not prevented | prevented |
| Changed system | prevented | only as long as the kernel is unchanged | prevented |
| Bootloader replaced with another card | not prevented | not prevented | prevented |
| Bootloader replaced by root | not prevented | not prevented | prevented |

### Burn the key into the chip

klex-os **burns nothing**. Burning is final: the key can never be changed again, and the bootloader
can only be repaired over USB afterwards.

It is not intended for the Pi 4. There it does not work from the SD card, only over USB after a
GPIO pin was burned as switch for it. For devices that need this protection, a Pi 5 or a Compute
Module is a better choice.

## 5. Provisioning

### Pi 4 and Pi 5 with SD card

```bash
./klex build examples/raspberrypi4/dev.yml
./klex provision examples/raspberrypi4/dev.yml --image dev
```

Insert the card and switch the Pi on. For the Pi 5, use `examples/raspberrypi5`. **Do not
disconnect the power** during the first start:

1. Only Pi 4: `recovery.bin` writes the bootloader with the key into the EEPROM, renames itself to
   `recovery.000`, so that it happens only once, and restarts.
2. klex-os creates the missing partitions and starts.

| Task (Pi 4) | How |
|---|---|
| Change between dev and prod | write the card again, the first start loads the key |
| Load only the bootloader | `klex provision --bootloader` |
| Reset the bootloader | Raspberry Pi Imager: Misc utility images > Bootloader > SD Card Boot, start it once |
| Do not change the bootloader | `KLEX_BSP_CONFIG_FILES = ""` in the product |

| Problem | Solution |
|---|---|
| Pi 4 does not start, the green LED stays off | the bootloader is too old: reset it as above, this also updates it |
| Raspberry Pi OS does not start anymore | reset the bootloader |
| Raspberry Pi Imager cannot unmount the card | `diskutil unmountDisk force /dev/diskN` |

### Compute Module with eMMC (planned)

1. Set the jumper for the USB mode (`nRPIBOOT`) on the carrier board, connect the USB cable.
2. `rpiboot` starts the module over USB, the eMMC appears as disk.
3. `klex provision` writes the image. The bootloader with the key also comes over USB,
   `recovery.bin` has no effect with eMMC.

## 6. Tests

`tests/rpi.sh` tests updates, fallback and signatures on a real device with a dev image. The
comment in the file describes the preparation. By hand: power loss and the prod image.

## 7. Files

| Topic | Place |
|---|---|
| Values of the boards | `kas/bsp/raspberrypi4.yml`, `kas/bsp/raspberrypi5.yml` |
| Machines, kernel, bootloader, `provision.py` | `layers/meta-bsp-raspberrypi` |
| `boot.img`, signature, checks | `layers/meta-platform-core/lib/klex/tryboot.py` |
| Partitions | `files/wic/klex-ab-tryboot.wks.in` and `recipes-bsp/klex-board` in `meta-platform-core` |
| Tests | `tests/rpi.sh`, `tests/make_rpi_boot_images.py` |
| Examples | `examples/raspberrypi4`, `examples/raspberrypi5` |
