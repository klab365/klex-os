# klex-sdk

Container image to pack and sign apps for devices with klex-os. App developers need only podman or
Docker, on macOS, Linux or in CI. No Yocto, no kas, no copy of klex-os.

It contains `rugix-bundler`, `openssl` and `skopeo`, no compilers.

```bash
alias klex-sdk='podman run --rm -v "$PWD:/src" ghcr.io/klab365/klex-sdk:edge'
```

With Docker on Linux, add `--user "$(id -u):$(id -g)"`, else the files belong to root.

## 1. Create the keys, once

For devices with a **dev build**, skip this step: they accept the key in `/keys` of this image. It is public,
everybody can sign with it. Prod builds refuse it and need own keys.

`app-ca.crt` goes to whoever builds the system, as `KLEX_APP_CERT`. Devices then accept apps of this CA.
Keep `app-ca.key` and `app-signer.key` secret, never commit them.

```bash
klex-sdk sh -euc '
  umask 077
  openssl ecparam -name prime256v1 -genkey -noout -out app-ca.key
  openssl req -x509 -new -sha256 -key app-ca.key -out app-ca.crt -days 10950 -subj "/CN=my app CA" \
    -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign
  openssl ecparam -name prime256v1 -genkey -noout -out app-signer.key
  printf "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=codeSigning\n" > /tmp/ext
  openssl req -new -sha256 -key app-signer.key -subj "/CN=my app signer" -out /tmp/csr
  openssl x509 -req -sha256 -in /tmp/csr -CA app-ca.crt -CAkey app-ca.key \
    -set_serial "0x$(openssl rand -hex 16)" -days 730 -extfile /tmp/ext -out app-signer.crt'
```

The certificate of the signer is valid for two years. Devices check it when an app is installed.

## 2. Pack and sign

`hello-go` is a static program for the device, e.g. built with
`CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -o hello-go .`, and `hello-go.service` its systemd service.
Examples in the repo of klex-os: `tests/apps/hello-go` (Go), `hello-rust` and `hello-cpp`.

```ini
[Unit]
Description=klex-os test app

[Service]
Type=notify
Environment=DATA_DIR=${DATA_DIR}
ExecStart=${GENERATION_DIR}/hello-go
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

- Rugix replaces `${GENERATION_DIR}` (the files of this version) and `${DATA_DIR}` (data, kept in updates).
- With `Type=notify`, the program has to send `READY=1` to `$NOTIFY_SOCKET` when it works. If it does not,
  the update is undone. With `Type=simple`, a crash right after the start is not noticed.

```bash
klex-sdk rugix-bundler apps pack binary --app hello-go --service hello-go.service hello-go ./hello-go-unsigned.rugixb
klex-sdk rugix-bundler signatures sign hello-go-unsigned.rugixb app-signer.crt app-signer.key ./hello-go.rugixb
klex-sdk rugix-bundler signatures verify hello-go.rugixb app-ca.crt
```

For a dev build, sign with the public key instead:

```console
$ klex-sdk rugix-bundler signatures sign hello-go-unsigned.rugixb /keys/dev-app-signer-INSECURE.crt /keys/dev-app-signer-INSECURE.key ./hello-go.rugixb
```

`rugix-bundler` needs a directory in the name of the output, so `./hello-go.rugixb` instead of `hello-go.rugixb`.

### Container apps

An app can also be a `docker-compose.yml`, if the system has `docker` in `KLEX_APP_RUNTIMES`. All images are
part of the bundle, the device needs no registry. Images from a registry are downloaded while packing. Own
images are passed as file:

```yaml
services:
  api:
    image: my-api
    x-rugix:
      image: { source: docker-archive, ref: api.tar }
    restart: unless-stopped     # else it does not run after a restart of the device
```

```console
$ podman build --platform linux/arm64 -t my-api api
$ podman save --format docker-archive -o api.tar my-api      # Docker: docker save -o api.tar my-api
$ klex-sdk rugix-bundler apps pack docker-compose --app my-app --platform linux/arm64 docker-compose.yml ./my-app-unsigned.rugixb
```

- Sign and install it like above. Example with nginx, Python and Postgres: `tests/apps/hello-compose`.
- Give every service a `healthcheck`. An update is undone if they do not get healthy.
- Keep data in `${RUGIX_APP_DATA_DIR}` or in a volume. Files next to the compose file need `--include`.
- Published ports are closed from outside until the product opens them in its firewall.

## 3. Install

```bash
ssh root@<device> rugix-ctrl apps install --root-cert /etc/rugix/app-root.crt - < hello-go.rugixb
```

Without `KLEX_APP_CERT` in the system, leave out `--root-cert`. Other commands on the device:
`rugix-ctrl apps list`, `info hello-go`, `logs hello-go`, `rollback hello-go` and `remove hello-go`.

## Versions

| Tag | Built from |
|---|---|
| `edge` | the branch `wrynose` |
| `0.1.0` and so on | a release, see [CHANGELOG.md](CHANGELOG.md). Use this in CI |

`.github/workflows/sdk.yml` builds, tests and pushes the image for arm64 and amd64. Releases are made by
release-please: it collects the changes in a pull request, merging it creates the version.

Test a local build: `podman build -t klex-sdk sdk && sdk/test.sh klex-sdk`
