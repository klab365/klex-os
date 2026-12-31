# Raspberry Pi 4, Pi 5 und Compute Module

Wie klex-os auf dem Raspberry Pi startet, wie ein Gerät eingerichtet wird und was der
Schutz leistet. Die Kurzfassung steht im [README](../README.md#raspberry-pi-4-and-5).

## Stand

| | Pi 4, SD-Karte | Pi 5, SD-Karte | Compute Module mit eMMC |
|---|---|---|---|
| Maschine | `klex-raspberrypi4` | `klex-raspberrypi5` | noch keine |
| Image | auf dem Gerät getestet | gebaut, nicht getestet | geplant |
| A/B-Updates mit Rückfall | getestet | gebaut, nicht getestet | geplant |
| Signatur von `boot.img` wird geprüft | ja, getestet | noch nicht | geplant |
| Einrichten | `klex provision` auf SD-Karte | `klex provision` auf SD-Karte | geplant: `rpiboot` über USB |
| Schlüssel im Chip brennen | nicht vorgesehen | geplant | geplant |

## Start und Updates

Es gibt kein U-Boot. Der Bootloader im EEPROM der Platine wählt den Slot (*tryboot*).

```mermaid
flowchart TB
  eeprom["Bootloader im EEPROM<br/>öffentlicher Schlüssel (Pi 4)"]
  subgraph card["SD-Karte"]
    config["1 config<br/>autoboot.txt: welcher Slot"]
    ba["2 boot A<br/>boot.img und boot.sig"]
    bb["3 boot B<br/>boot.img und boot.sig"]
    sa["4 system A<br/>dm-verity"]
    sb["5 system B<br/>dm-verity"]
    data[("6 data")]
    ba -- prüft --> sa
    bb -- prüft --> sb
  end
  eeprom --> config
  eeprom -- "prüft Signatur (Pi 4)" --> ba
  eeprom -- "prüft Signatur (Pi 4)" --> bb
```

- `boot.img` enthält alles, was der Slot zum Starten braucht: Kernel, Device Trees, `klex-init`,
  die Prüfsumme des Systems und beim Pi 4 einen Teil der Firmware.
- Ein Update wird in den freien Slot geschrieben und genau einmal gestartet. Ohne Bestätigung
  führt der nächste Start zurück zum alten Slot.
- Ist die Signatur falsch, startet der Bootloader gleich den bestätigten Slot.
- Updates ändern den Bootloader im EEPROM nicht.

## Gerät mit SD-Karte einrichten

```bash
./klex build examples/raspberrypi4/dev.yml
./klex provision examples/raspberrypi4/dev.yml --image dev
```

Karte in den Pi stecken und einschalten. Beim **ersten Start** des Pi 4:

1. `recovery.bin` von der ersten Partition schreibt den Bootloader mit dem Schlüssel ins EEPROM.
2. Es benennt sich in `recovery.000` um, damit das nur einmal passiert, und startet neu.
3. klex-os startet und legt Slot B und die Datenpartition an.

Dabei nicht den Strom abziehen.

| Aufgabe | So geht es |
|---|---|
| Serielle Konsole Pi 4 | GPIO-Leiste: Pin 6 GND, Pin 8 TX, Pin 10 RX, 115200 Baud, 3,3 V |
| Serielle Konsole Pi 5 | Debug-Anschluss zwischen den HDMI-Buchsen |
| Zwischen dev und prod wechseln | Karte neu schreiben, der erste Start übernimmt den Schlüssel |
| Nur den Bootloader laden | `klex provision --bootloader` |
| Bootloader zurücksetzen | Raspberry Pi Imager: Misc utility images > Bootloader > SD Card Boot, einmal starten |
| Bootloader nicht verändern | `KLEX_BSP_CONFIG_FILES = ""` im Produkt |

Startet ein neuer Pi 4 nicht und die grüne LED bleibt aus, ist sein Bootloader zu alt: einmal
wie oben zurücksetzen, das bringt ihn auch auf den neuesten Stand.

## Schlüssel

| | dev | prod |
|---|---|---|
| Schlüssel | öffentlich, im Repo | eigener `boot.pem` aus `klex keys`, RSA 2048 |
| Pi 4 startet danach | nur Images mit dem dev-Schlüssel | nur Images dieses Produkts |

Auf dem Gerät ist nur der öffentliche Teil. Geht `boot.pem` verloren, sind keine Updates mehr
möglich, die das Gerät startet.

### Was der Schutz leistet

| Angriff | Schlüssel im EEPROM | zusätzlich im Chip gebrannt |
|---|---|---|
| Kernel oder System auf der Karte verändert | abgewehrt | abgewehrt |
| Bootloader mit eigener Karte ersetzt | nicht abgewehrt | abgewehrt |
| Bootloader mit Root-Rechten ersetzt | nicht abgewehrt | abgewehrt |

klex-os **brennt nichts**. Brennen ist endgültig: Der Schlüssel kann nie mehr geändert werden, und
der Bootloader lässt sich danach nur noch über USB retten. Beim Pi 4 geht es nicht von der
SD-Karte, sondern nur über USB, nachdem ein GPIO-Pin als Schalter dafür gebrannt wurde. Darum
ist es dort nicht vorgesehen. Für Geräte, die diesen Schutz brauchen, eignen sich Pi 5 oder
Compute Module besser.

## Compute Module (geplant)

Das Compute Module mit eMMC hat keine Karte zum Herausnehmen. Boot, Slots und Updates bleiben
gleich, nur das Einrichten ist anders:

1. Jumper für den USB-Modus (`nRPIBOOT`) auf dem Trägerboard setzen, USB-Kabel anschließen.
2. `rpiboot` startet das Modul über USB, der eMMC erscheint als Laufwerk.
3. `klex provision` schreibt das Image wie auf eine Karte. Auch der Bootloader mit dem Schlüssel
   kommt über USB, `recovery.bin` wirkt beim eMMC nicht.

Dafür fehlen: eine Maschine `klex-raspberrypi…-cm` in `layers/meta-bsp-raspberrypi`, eine Datei in
`kas/bsp` und eine eigene `provision.py`, die `rpiboot` aufruft. Ein Compute Module Lite ohne
eMMC nutzt eine SD-Karte, auch dafür gibt es noch keine Maschine.

## Testen

`tests/rpi.sh` prüft Updates, Rückfall und Signaturen auf einem echten Gerät, der Kommentar in der
Datei beschreibt die Vorbereitung. Stromausfall wird von Hand getestet.

## Wo was liegt

| Thema | Ort |
|---|---|
| Werte der Boards | `kas/bsp/raspberrypi4.yml`, `kas/bsp/raspberrypi5.yml` |
| Maschinen, Kernel, Bootloader, `provision.py` | `layers/meta-bsp-raspberrypi` |
| `boot.img`, Signatur, Prüfungen | `layers/meta-platform-core/lib/klex/tryboot.py` |
| Partitionen | `files/wic/klex-ab-tryboot.wks.in` und `recipes-bsp/klex-board` in `meta-platform-core` |
