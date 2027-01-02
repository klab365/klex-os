# hello-compose

Test app with containers: nginx passes requests to Python, which counts them in Postgres.
What the parts are for is in [sdk/README.md](../../../sdk/README.md#container-apps).

```bash
podman build --platform linux/arm64 -t hello-compose-api api
rm -f api.tar; podman save --format docker-archive -o api.tar hello-compose-api
podman run --rm -v "$PWD:/src" klex-sdk rugix-bundler apps pack docker-compose --app hello-compose \
  --platform linux/arm64 --include web docker-compose.yml ./unsigned.rugixb
podman run --rm -v "$PWD:/src" klex-sdk rugix-bundler signatures sign unsigned.rugixb \
  /keys/dev-app-signer-INSECURE.crt /keys/dev-app-signer-INSECURE.key ./hello-compose.rugixb
ssh root@<device> rugix-ctrl apps install --root-cert /etc/rugix/app-root.crt - < hello-compose.rugixb
```

This uses the public key for dev builds.

It answers on port 8090 of the device. With `mise run qemu`, this is http://127.0.0.1:2225 on your computer.
