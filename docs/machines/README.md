# Maschinen

Eine Seite pro Board-Familie, alle mit derselben Struktur. Was auf jedem Board gleich ist, steht im
[README](../../README.md) und in der [Architektur](../architecture.md), hier nur das Besondere.

| Maschine | Boot Flow | Signaturprüfung | Stand | Seite |
|---|---|---|---|---|
| `klex-qemuarm64` | `uboot` | ja | getestet | [qemuarm64.md](qemuarm64.md) |
| `klex-raspberrypi4` | `rpi-tryboot` | ja | auf dem Gerät getestet | [raspberrypi.md](raspberrypi.md) |
| `klex-raspberrypi5` | `rpi-tryboot` | noch nicht | nur gebaut | [raspberrypi.md](raspberrypi.md) |
| Compute Module | `rpi-tryboot` | geplant | geplant | [raspberrypi.md](raspberrypi.md) |

## Struktur einer Seite

Jede Seite hat genau diese Kapitel in dieser Reihenfolge. Trifft eines nicht zu, steht dort warum.

| Kapitel | Beantwortet |
|---|---|
| 1. Stand | Welche Varianten gibt es, was ist getestet, was fehlt? |
| 2. Hardware | Speicher, Konsole, Watchdog, was wird nicht unterstützt? |
| 3. Start und Updates | Wer wählt den Slot, welche Partitionen, was ersetzt ein Update? |
| 4. Security | Vertrauenskette, Schlüssel, abgewehrte und offene Angriffe |
| 5. Einrichten | Vom Build bis zum laufenden Gerät, zurücksetzen, Fehlersuche |
| 6. Testen | Automatische Tests und was von Hand geprüft wird |
| 7. Dateien | Wo liegt was? |
