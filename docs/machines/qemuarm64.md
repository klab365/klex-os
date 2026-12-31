# QEMU arm64

Virtuelles Board zum Entwickeln und Testen und die Referenz für Boards mit U-Boot.
Struktur der Seite: [Maschinen](README.md).

## 1. Stand

| | `klex-qemuarm64` |
|---|---|
| Image | getestet |
| A/B-Updates mit Rückfall | getestet |
| Signatur des Boot-Images | wird geprüft, getestet |
| Einrichten | `klex provision` auf eine virtuelle Disk |
| Schlüssel im Chip | nicht möglich, es gibt keinen Chip |

## 2. Hardware

| | |
|---|---|
| Speicher | virtuelle Disk `vda`, dazu Flash für U-Boot und seine Umgebung |
| Konsole | `ttyAMA0`, direkt im Terminal |
| Watchdog | `i6300esb`, wird von U-Boot gestartet |
| Netzwerk | SSH über Port 2222 auf dem eigenen Rechner |

## 3. Start und Updates

U-Boot wählt den Slot. Welcher gültig ist, steht in der U-Boot-Umgebung im Flash, in zwei Kopien
gegen Stromausfall.

| Nr. | Partition | Inhalt |
|---|---|---|
| 1 | config | Zustand von Rugix, Secrets bis zum ersten Start |
| 2 | boot A | `fitImage`, signiert |
| 3 | system A | dm-verity, nur lesbar |
| 4 | boot B | wie 2 |
| 5 | system B | wie 3 |
| 6 | data | alles Dauerhafte |

- Ein Update wird genau einmal gestartet, ohne Bestätigung geht es zurück.
- Ist die Signatur falsch, startet U-Boot neu und nimmt den bestätigten Slot.
- Updates ersetzen U-Boot nicht.

## 4. Security

### Vertrauenskette

```mermaid
flowchart LR
  uboot["U-Boot<br/>öffentlicher Schlüssel eingebaut"] -- "prüft Signatur" --> boot["fitImage<br/>Kernel, klex-init, Prüfsumme"]
  boot -- "dm-verity" --> system["System"]
```

Der Anfang der Kette, U-Boot selbst, wird nicht geprüft.

### Schlüssel

| | dev | prod |
|---|---|---|
| Schlüssel | öffentlich, im Repo | eigener `boot.pem` aus `klex keys`, RSA 4096 |
| Wo der öffentliche Teil liegt | in U-Boot | in U-Boot |

### Angriffe

| Angriff | Schutz |
|---|---|
| Kernel oder System verändert | abgewehrt |
| Boot-Befehl in der U-Boot-Umgebung verändert | abgewehrt, nur die zwei Variablen für den Slot werden gelesen |
| Start über die Konsole unterbrechen | in prod abgewehrt |
| U-Boot ersetzt | nicht abgewehrt |

## 5. Einrichten

```bash
./klex build examples/qemuarm/dev.yml
mise run qemu                      # richtet die Disk ein und startet, beenden: Ctrl-A, X
mise run qemu --reset              # mit neuer, leerer Disk
```

| Problem | Lösung |
|---|---|
| `QEMU is running` | das laufende QEMU beenden: Ctrl-A, X |
| Port 2222 ist belegt | `KLEX_QEMU_SSH_PORT` setzen |

## 6. Testen

`mise run test:qemu` baut zwei prod-Images und prüft Start, Updates, Rückfall, Angriffe und
Stromausfall. Von Hand ist nichts nötig.

## 7. Dateien

| Thema | Ort |
|---|---|
| Werte des Boards | `kas/bsp/qemuarm64.yml` |
| Maschine, U-Boot, Kernel, `provision.py` | `layers/meta-bsp-qemuarm64` |
| Start von QEMU | `tests/qemu-vm.sh`, `tests/qemu-run.sh` |
| Tests | `tests/qemu.sh` |
| Beispiel | `examples/qemuarm` |
