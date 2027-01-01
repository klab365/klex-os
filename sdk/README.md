# klex-sdk

Container image to pack and sign apps for devices with klex-os. App developers need only podman or
Docker, on macOS, Linux or in CI. No Yocto, no kas, no copy of klex-os.

It contains `rugix-bundler` and `openssl`. Compilers for C and C++ are planned.

```bash
alias klex-sdk='podman run --rm -v "$PWD:/src" ghcr.io/klab365/klex-sdk:edge'
```

With Docker on Linux, add `--user "$(id -u):$(id -g)"`, else the files belong to root.

## 1. Create the keys, once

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

`hello` is a static program for the device, `hello.service` its systemd service. Example:
[tests/apps/hello](../tests/apps/hello).

```bash
klex-sdk rugix-bundler apps pack binary --app hello --service hello.service hello ./hello-unsigned.rugixb
klex-sdk rugix-bundler signatures sign hello-unsigned.rugixb app-signer.crt app-signer.key ./hello.rugixb
klex-sdk rugix-bundler signatures verify hello.rugixb app-ca.crt
```

`rugix-bundler` needs a directory in the name of the output, so `./hello.rugixb` instead of `hello.rugixb`.

## 3. Install

```bash
ssh root@<device> rugix-ctrl apps install --root-cert /etc/rugix/app-root.crt - < hello.rugixb
```

More about apps on the device: [README of klex-os](../README.md#apps).

## Versions

| Tag | Built from |
|---|---|
| `edge` | the branch `wrynose` |
| `0.1.0` | the git tag `sdk-v0.1.0` |

`.github/workflows/sdk.yml` builds, tests and pushes the image for arm64 and amd64.
Test a local build: `podman build -t klex-sdk sdk && sdk/test.sh klex-sdk`
