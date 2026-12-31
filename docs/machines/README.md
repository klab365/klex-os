# Machines

One page per board family, all with the same structure. What is the same on every board is in the
[README](../../README.md) and the [architecture](../architecture.md), these pages only contain
what is special.

| Machine | Boot flow | Signature checked | State | Page |
|---|---|---|---|---|
| `klex-qemuarm64` | `uboot` | yes | tested | [qemuarm64.md](qemuarm64.md) |
| `klex-raspberrypi4` | `rpi-tryboot` | yes | tested on the device | [raspberrypi.md](raspberrypi.md) |
| `klex-raspberrypi5` | `rpi-tryboot` | not yet | only built | [raspberrypi.md](raspberrypi.md) |
| Compute Module | `rpi-tryboot` | planned | planned | [raspberrypi.md](raspberrypi.md) |

## Structure of a page

Every page has exactly these chapters in this order. If one does not apply, it says why.

| Chapter | Answers |
|---|---|
| 1. State | Which variants exist, what is tested, what is missing? |
| 2. Hardware | Storage, console, watchdog, TPM or other key storage, what is not supported? |
| 3. Start and updates | What selects the slot, which partitions, what does an update replace? |
| 4. Security | Chain of trust, keys, attacks that are prevented and that are not |
| 5. Provisioning | From the build to the running device, undo it, solve problems |
| 6. Tests | Automatic tests and what is tested by hand |
| 7. Files | Where is what? |
