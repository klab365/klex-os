# Raspberry Pi

Raspberry Pi 4, Raspberry Pi 5 und Compute Module. Struktur der Seite: [Maschinen](README.md).

## 1. Stand

| | Pi 4 | Pi 5 | Compute Module mit eMMC |
|---|---|---|---|
| Maschine | `klex-raspberrypi4` | `klex-raspberrypi5` | noch keine |
| Image | auf dem Gerät getestet | gebaut, nicht getestet | geplant |
| A/B-Updates mit Rückfall | getestet | nicht getestet | geplant |
| Signatur des Boot-Images | wird geprüft, getestet | noch nicht | geplant |
| Einrichten | SD-Karte | SD-Karte | geplant: USB mit `rpiboot` |
| Schlüssel im Chip | nicht vorgesehen, siehe [Security](#4-security) | geplant | geplant |

Für das Compute Module fehlen eine Maschine, eine Datei in `kas/bsp` und eine `provision.py`, die
`rpiboot` aufruft. Auch für das Compute Module Lite mit SD-Karte gibt es noch keine Maschine.

## 2. Hardware

| | Pi 4 | Pi 5 | Compute Module mit eMMC |
|---|---|---|---|
| Speicher | SD-Karte | SD-Karte | eMMC, fest verbaut |
| Bootloader | EEPROM, ein Teil in `boot.img` | EEPROM | EEPROM |
| Konsole, 115200 Baud, 3,3 V | GPIO-Leiste: Pin 6 GND, 8 TX, 10 RX | Debug-Anschluss zwischen den HDMI-Buchsen | je nach Trägerboard |
| Watchdog | `/dev/watchdog0` | `/dev/watchdog0` | offen |

Nicht im Image: Grafik, WLAN und Bluetooth. Die Firmware für WLAN und Bluetooth hat eine eigene
Lizenz, ein Produkt muss sie selbst hinzufügen.

## 3. Start und Updates

Es gibt kein U-Boot. Der Bootloader im EEPROM wählt den Slot über `autoboot.txt` (*tryboot*).

| Nr. | Partition | Inhalt |
|---|---|---|
| 1 | config | `autoboot.txt`, Zustand von Rugix, Secrets bis zum ersten Start, beim Pi 4 der Bootloader |
| 2 | boot A | `boot.img` und Signatur `boot.sig` |
| 3 | boot B | wie 2 |
| 4 | system A | dm-verity, nur lesbar |
| 5 | system B | wie 4 |
| 6 | data | alles Dauerhafte |

- `boot.img` enthält Kernel, Device Trees, `klex-init`, die Prüfsumme des Systems und beim Pi 4
  einen Teil der Firmware. Ein Update ersetzt das alles.
- Ein Update wird genau einmal gestartet, ohne Bestätigung geht es zurück.
- Ist die Signatur falsch, startet der Bootloader gleich den bestätigten Slot.
- Updates ersetzen den Bootloader im EEPROM nicht.

## 4. Security

### Vertrauenskette

```mermaid
flowchart LR
  eeprom["Bootloader im EEPROM<br/>öffentlicher Schlüssel"] -- "prüft Signatur<br/>(nur Pi 4)" --> boot["boot.img<br/>Kernel, klex-init, Prüfsumme"]
  boot -- "dm-verity" --> system["System"]
```

Der Anfang der Kette, der Bootloader im EEPROM, ist nicht im Chip verankert.

### Schlüssel

| | dev | prod |
|---|---|---|
| Schlüssel | öffentlich, im Repo | eigener `boot.pem` aus `klex keys`, RSA 2048 |
| Wo der öffentliche Teil liegt (Pi 4) | im EEPROM | im EEPROM |
| Der Pi 4 startet danach | nur Images mit dem dev-Schlüssel | nur Images dieses Produkts |

Die Firmware kann nur RSA 2048. Geht `boot.pem` verloren, sind keine Updates mehr möglich, die das
Gerät startet.

### Angriffe

| Angriff | Pi 4 | Pi 5 | mit Schlüssel im Chip |
|---|---|---|---|
| Kernel verändert | abgewehrt | nicht abgewehrt | abgewehrt |
| System verändert | abgewehrt | nur solange der Kernel unverändert ist | abgewehrt |
| Bootloader mit eigener Karte ersetzt | nicht abgewehrt | nicht abgewehrt | abgewehrt |
| Bootloader mit Root-Rechten ersetzt | nicht abgewehrt | nicht abgewehrt | abgewehrt |

### Schlüssel im Chip brennen

klex-os **brennt nichts**. Brennen ist endgültig: Der Schlüssel kann nie mehr geändert werden, und
der Bootloader lässt sich danach nur noch über USB retten.

Beim Pi 4 ist es nicht vorgesehen. Es geht dort nicht von der SD-Karte, sondern nur über USB,
nachdem ein GPIO-Pin als Schalter dafür gebrannt wurde. Für Geräte, die diesen Schutz brauchen,
eignen sich Pi 5 oder Compute Module besser.

## 5. Einrichten

### Pi 4 und Pi 5 mit SD-Karte

```bash
./klex build examples/raspberrypi4/dev.yml
./klex provision examples/raspberrypi4/dev.yml --image dev
```

Karte in den Pi stecken und einschalten. Für den Pi 5 `examples/raspberrypi5` nehmen. Beim ersten
Start **nicht den Strom abziehen**:

1. Nur Pi 4: `recovery.bin` schreibt den Bootloader mit dem Schlüssel ins EEPROM, benennt sich in
   `recovery.000` um, damit das nur einmal passiert, und startet neu.
2. klex-os legt die fehlenden Partitionen an und startet.

| Aufgabe (Pi 4) | So geht es |
|---|---|
| Zwischen dev und prod wechseln | Karte neu schreiben, der erste Start übernimmt den Schlüssel |
| Nur den Bootloader laden | `klex provision --bootloader` |
| Bootloader zurücksetzen | Raspberry Pi Imager: Misc utility images > Bootloader > SD Card Boot, einmal starten |
| Bootloader nicht verändern | `KLEX_BSP_CONFIG_FILES = ""` im Produkt |

| Problem | Lösung |
|---|---|
| Pi 4 startet nicht, grüne LED bleibt aus | Bootloader ist zu alt: wie oben zurücksetzen, das aktualisiert ihn |
| Raspberry Pi OS startet nicht mehr | Bootloader zurücksetzen |
| Raspberry Pi Imager kann die Karte nicht aushängen | `diskutil unmountDisk force /dev/diskN` |

### Compute Module mit eMMC (geplant)

1. Jumper für den USB-Modus (`nRPIBOOT`) auf dem Trägerboard setzen, USB-Kabel anschließen.
2. `rpiboot` startet das Modul über USB, der eMMC erscheint als Laufwerk.
3. `klex provision` schreibt das Image. Auch der Bootloader mit dem Schlüssel kommt über USB,
   `recovery.bin` wirkt beim eMMC nicht.

## 6. Testen

`tests/rpi.sh` prüft Updates, Rückfall und Signaturen auf einem echten Gerät mit dev-Image. Die
Vorbereitung steht im Kommentar der Datei. Von Hand: Stromausfall und das prod-Image.

## 7. Dateien

| Thema | Ort |
|---|---|
| Werte der Boards | `kas/bsp/raspberrypi4.yml`, `kas/bsp/raspberrypi5.yml` |
| Maschinen, Kernel, Bootloader, `provision.py` | `layers/meta-bsp-raspberrypi` |
| `boot.img`, Signatur, Prüfungen | `layers/meta-platform-core/lib/klex/tryboot.py` |
| Partitionen | `files/wic/klex-ab-tryboot.wks.in` und `recipes-bsp/klex-board` in `meta-platform-core` |
| Tests | `tests/rpi.sh`, `tests/make_rpi_boot_images.py` |
| Beispiele | `examples/raspberrypi4`, `examples/raspberrypi5` |
