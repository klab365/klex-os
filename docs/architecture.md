# Architecture of klex-os

Colors: blue = product, green = klex-os, orange = board, yellow = data, dashed = planned.

## Overview

```mermaid
flowchart LR
  subgraph input[" "]
    direction TB
    subgraph product["Product"]
      direction LR
      kas["kas.yml<br/>ID, name, version"]
      img["Image and<br/>recipes"]
      env[".env<br/>KLEX_PUB_KEY"]
    end
    subgraph klex["klex-os"]
      direction LR
      base["base.yml<br/>Yocto 6.0"]
      core["platform-core<br/>distro, updates,<br/>checks"]
      bsp["bsp<br/>values of<br/>the board"]
    end
    product -- includes --> klex
  end

  input ==> build(["klex build<br/>klex release"])
  build --> wic[".wic<br/>for flashing"]
  build --> bundle[".rugixb<br/>signed update"]
  build --> report["Board report<br/>and SBOM"]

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

## Checks of the build

Every error stops the build. Risks that are only allowed in dev are warnings in the board
report.

```mermaid
flowchart LR
  values["Values of<br/>product and board"] --> c1{"1. Values<br/>complete<br/>and valid?"}
  c1 -- yes --> c2{"2. Kernel and<br/>U-Boot configured<br/>correctly?"}
  c2 -- yes --> compile["Compile"]
  compile --> c3{"3. Image<br/>built<br/>correctly?"}
  c3 -- yes --> ok["Image, update<br/>and board report"]
  c1 -- no --> stop["Stops with a<br/>clear message"]
  c2 -- no --> stop
  c3 -- no --> stop

  classDef k fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#0f172a
  classDef o fill:#f1f5f9,stroke:#64748b,color:#0f172a
  class c1,c2,c3,compile k
  class stop bad
  class values,ok o
```

## On the device

```mermaid
flowchart TB
  uenv[("U-Boot environment<br/>confirmed slot,<br/>2 copies")]
  uboot["U-Boot with the public key<br/>selects the slot,<br/>starts the watchdog"]
  uenv <--> uboot

  subgraph disk["Disk"]
    ba["Boot A, signed<br/>kernel and root hash<br/>of system A"]
    bb["Boot B, signed<br/>kernel and root hash<br/>of system B"]
    a["System A<br/>dm-verity, read-only"]
    b["System B<br/>dm-verity, read-only"]
    data[("Partition data<br/>/data, logs, machine-id,<br/>SSH host key")]
    bb -- verifies --> b
    ba -- verifies --> a
    b --> data
    a --> data
  end
  uboot -- "slot B, verifies signature" --> bb
  uboot -- "slot A, verifies signature" --> ba

  classDef k fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef hw fill:#ffedd5,stroke:#ea580c,color:#0f172a
  classDef d fill:#fef9c3,stroke:#ca8a04,color:#0f172a
  classDef frame fill:#ffffff,stroke:#94a3b8,color:#0f172a
  class a,b,ba,bb k
  class uboot,uenv hw
  class data d
  class disk frame
```

The diagram shows a board with U-Boot. Boards differ in what selects the slot and where the
key is, for example the Raspberry Pi has no U-Boot. See [machines](machines/README.md).

## Update and fallback

Example: slot A is running, the update goes into slot B.

```mermaid
stateDiagram-v2
  direction TB
  state "Slot A runs (confirmed)" as A
  state "Check the update" as V
  state "Write to slot B" as W
  state "Start slot B once" as T
  state "Observe for 30 seconds" as H
  state "Slot B runs (confirmed)" as B

  [*] --> A
  A --> V: update received
  V --> A: invalid signature or old version
  V --> W: valid signature
  W --> A: power loss
  W --> T: restart
  T --> A: kernel or system changed, broken or frozen
  T --> H: system starts
  H --> A: service crashed or no answer
  H --> B: healthy

  classDef good fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef step fill:#f1f5f9,stroke:#64748b,color:#0f172a
  class A,B good
  class V,W,T,H step
```

## Logs and metrics

The journal always exists. Sending it is an option (`KLEX_TELEMETRY_URL`).

```mermaid
flowchart LR
  subgraph device["Device"]
    services["Services<br/>and kernel"] --> journal[("Journal<br/>/var/log")]
    metrics["Metrics<br/>CPU, RAM, disk,<br/>network, temperature"]
    journal --> fb["Fluent Bit<br/>buffers up to 64 MB"]
    metrics --> fb
    token[("Secrets<br/>/data/klex/secrets")] -- "only its token" --> fb
  end
  prov(["klex provision<br/>--secrets"]) -- "first start" --> token
  journal -- "SSH" --> cli(["klex logs"])
  fb -. "OTLP over HTTPS" .-> server["Server,<br/>e.g. OpenTelemetry"]

  classDef k fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef d fill:#fef9c3,stroke:#ca8a04,color:#0f172a
  classDef o fill:#f1f5f9,stroke:#64748b,color:#0f172a
  classDef frame fill:#ffffff,stroke:#94a3b8,color:#0f172a
  class fb,cli,prov k
  class journal,token d
  class services,metrics,server o
  class device frame
```

## Dev and prod

| | Dev | Prod |
|---|---|---|
| SSH | only with a key | only with a key |
| Console | without password | locked |
| Update certificate | optional | required |
| Watchdog | optional | required |
| Second copy of the U-Boot environment | warning | required |
| Key for the kernel | public test key | own key, required |
| U-Boot console | open | locked |
| Install older versions | allowed | rejected |
| Watchdog started by U-Boot | warning | warning |

## State and next steps

```mermaid
flowchart LR
  s1["Base, updates,<br/>fallback, klex, SBOM<br/>tested in QEMU"] --> s2["Hardening and<br/>verified boot<br/>tested in QEMU"]
  s2 --> s3["Raspberry Pi 4<br/>signatures, updates, fallback<br/>tested on the device"]
  s3 --> s4["Key in the chip,<br/>encrypt the data"]
  s4 --> s5["Container apps<br/>and ADK"]
  s5 --> s6["WASM"]

  classDef done fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef todo fill:#ffffff,stroke:#64748b,color:#0f172a,stroke-dasharray:5 4
  class s1,s2,s3 done
  class s4,s5,s6 todo
```
