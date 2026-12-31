# Architektur von klex-os

Farben: blau = Produkt, grün = klex-os, orange = Board, gelb = Daten,
gestrichelt = geplant.

## Überblick

```mermaid
flowchart LR
  subgraph input[" "]
    direction TB
    subgraph product["Produkt"]
      direction LR
      kas["kas.yml<br/>ID, Name, Version"]
      img["Image und<br/>Rezepte"]
      env[".env<br/>KLEX_PUB_KEY"]
    end
    subgraph klex["klex-os"]
      direction LR
      base["base.yml<br/>Yocto 6.0"]
      core["platform-core<br/>Distro, Updates,<br/>Prüfungen"]
      bsp["bsp<br/>Werte des<br/>Boards"]
    end
    product -- bindet ein --> klex
  end

  input ==> build(["klex build<br/>klex release"])
  build --> wic[".wic<br/>zum Flashen"]
  build --> bundle[".rugixb<br/>signiertes Update"]
  build --> report["Board-Report<br/>und SBOM"]

  classDef p fill:#dbeafe,stroke:#2563eb,color:#0f172a
  classDef k fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef b fill:#ffedd5,stroke:#ea580c,color:#0f172a
  classDef o fill:#f1f5f9,stroke:#64748b,color:#0f172a
  classDef frame fill:#ffffff,stroke:#94a3b8,color:#0f172a
  classDef none fill:none,stroke:none
  class kas,img,env p
  class base,core,build k
  class bsp b
  class wic,bundle,report o
  class product,klex frame
  class input none
```

## Prüfungen im Build

Jeder Fehler bricht den Build ab. Risiken, die nur in Dev erlaubt sind, stehen als
Warnung im Board-Report.

```mermaid
flowchart LR
  values["Werte von<br/>Produkt und Board"] --> c1{"1. Angaben<br/>vollständig<br/>und gültig?"}
  c1 -- ja --> c2{"2. Kernel und<br/>U-Boot passend<br/>konfiguriert?"}
  c2 -- ja --> compile["Kompilieren"]
  compile --> c3{"3. Image<br/>richtig<br/>aufgebaut?"}
  c3 -- ja --> ok["Image, Update<br/>und Board-Report"]
  c1 -- nein --> stop["Abbruch mit<br/>klarer Meldung"]
  c2 -- nein --> stop
  c3 -- nein --> stop

  classDef k fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#0f172a
  classDef o fill:#f1f5f9,stroke:#64748b,color:#0f172a
  class c1,c2,c3,compile k
  class stop bad
  class values,ok o
```

## Aufbau auf dem Gerät

```mermaid
flowchart TB
  uenv[("U-Boot-Umgebung<br/>gültiger Slot,<br/>2 Kopien")]
  uboot["U-Boot mit öffentlichem Schlüssel<br/>wählt den Slot,<br/>startet den Watchdog"]
  uenv <--> uboot

  subgraph disk["Disk"]
    ba["Boot A, signiert<br/>Kernel und Prüfsumme<br/>von System A"]
    bb["Boot B, signiert<br/>Kernel und Prüfsumme<br/>von System B"]
    a["System A<br/>dm-verity, nur lesbar"]
    b["System B<br/>dm-verity, nur lesbar"]
    data[("Partition data<br/>/data, Logs, machine-id,<br/>SSH-Host-Key")]
    bb -- prüft --> b
    ba -- prüft --> a
    b --> data
    a --> data
  end
  uboot -- "Slot B, prüft Signatur" --> bb
  uboot -- "Slot A, prüft Signatur" --> ba

  classDef k fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef hw fill:#ffedd5,stroke:#ea580c,color:#0f172a
  classDef d fill:#fef9c3,stroke:#ca8a04,color:#0f172a
  classDef frame fill:#ffffff,stroke:#94a3b8,color:#0f172a
  class a,b,ba,bb k
  class uboot,uenv hw
  class data d
  class disk frame
```

Beim Raspberry Pi 4 und 5 gibt es kein U-Boot: Die Firmware im EEPROM wählt den Slot über
`autoboot.txt` (tryboot). Beim Pi 4 prüft sie die Signatur von `boot.img`, der Schlüssel
kommt beim ersten Start ins EEPROM. Im Chip verankert ist er noch nicht, und der Pi 5 prüft
noch nicht.

## Update und Rückfall

Beispiel: Slot A läuft, das Update kommt in Slot B.

```mermaid
stateDiagram-v2
  direction TB
  state "Slot A läuft (bestätigt)" as A
  state "Update prüfen" as V
  state "In Slot B schreiben" as W
  state "Slot B einmalig starten" as T
  state "30 Sekunden beobachten" as H
  state "Slot B läuft (bestätigt)" as B

  [*] --> A
  A --> V: Update empfangen
  V --> A: Signatur ungültig oder alte Version
  V --> W: Signatur gültig
  W --> A: Stromausfall
  W --> T: Neustart
  T --> A: Kernel oder System verändert, defekt oder eingefroren
  T --> H: System startet
  H --> A: Dienst abgestürzt oder keine Antwort
  H --> B: gesund

  classDef good fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef step fill:#f1f5f9,stroke:#64748b,color:#0f172a
  class A,B good
  class V,W,T,H step
```

## Logs und Metriken

Das Journal gibt es immer. Der Versand ist eine Option (`KLEX_TELEMETRY_URL`).

```mermaid
flowchart LR
  subgraph device["Gerät"]
    services["Dienste<br/>und Kernel"] --> journal[("Journal<br/>/var/log")]
    metrics["Metriken<br/>CPU, RAM, Disk,<br/>Netzwerk, Temperatur"]
    journal --> fb["Fluent Bit<br/>puffert bis 64 MB"]
    metrics --> fb
    token[("Secrets<br/>/data/klex/secrets")] -- "nur sein Token" --> fb
  end
  prov(["klex provision<br/>--secrets"]) -- "erster Start" --> token
  journal -- "SSH" --> cli(["klex logs"])
  fb -. "OTLP über HTTPS" .-> server["Server,<br/>z. B. OpenTelemetry"]

  classDef k fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef d fill:#fef9c3,stroke:#ca8a04,color:#0f172a
  classDef o fill:#f1f5f9,stroke:#64748b,color:#0f172a
  classDef frame fill:#ffffff,stroke:#94a3b8,color:#0f172a
  class fb,cli,prov k
  class journal,token d
  class services,metrics,server o
  class device frame
```

## Dev und Prod

| | Dev | Prod |
|---|---|---|
| SSH | nur mit Schlüssel | nur mit Schlüssel |
| Konsole | ohne Passwort | gesperrt |
| Update-Zertifikat | optional | Pflicht |
| Watchdog | optional | Pflicht |
| Zweite Kopie der U-Boot-Umgebung | Warnung | Pflicht |
| Schlüssel für den Kernel | öffentlicher Testschlüssel | eigener, Pflicht |
| U-Boot-Konsole | offen | gesperrt |
| Ältere Versionen installieren | erlaubt | abgelehnt |
| Start des Watchdogs in U-Boot | Warnung | Warnung |

## Stand und Ausblick

```mermaid
flowchart LR
  s1["Basis, Updates,<br/>Rückfall, klex, SBOM<br/>in QEMU getestet"] --> s2["Härtung und<br/>geprüfter Start<br/>in QEMU getestet"]
  s2 --> s3["Raspberry Pi 4<br/>Updates und Rückfall<br/>auf dem Gerät getestet"]
  s3 --> s4["Schlüssel im Chip,<br/>Daten verschlüsseln"]
  s4 --> s5["Container-Apps<br/>und ADK"]
  s5 --> s6["WASM"]

  classDef done fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef todo fill:#ffffff,stroke:#64748b,color:#0f172a,stroke-dasharray:5 4
  class s1,s2 done
  class s3,s4,s5,s6 todo
```
