"""Apps that are installed without an update of the system (KLEX_APP_RUNTIMES, KLEX_APP_CERT)."""
import os

# Runtime -> RUGIX_FEATURES of meta-rugix, which does the work. Products only know KLEX_ names.
RUNTIMES = {"binary": "apps", "docker": "apps-docker-compose"}
# Known names with the reason why they are refused
REFUSED = {
    "podman": "rugix-ctrl always calls docker",
}


def runtimes(d):
    return (d.getVar("KLEX_APP_RUNTIMES") or "").split()


def rugix_features(d):
    return " ".join(sorted({RUNTIMES[r] for r in runtimes(d) if r in RUNTIMES}))


def config_errors(d):
    return ['KLEX_APP_RUNTIMES: "%s" is not possible: %s. Supported: %s'
            % (r, REFUSED.get(r, "unknown, several are separated by spaces"), ", ".join(RUNTIMES))
            for r in runtimes(d) if r not in RUNTIMES] + layer_errors(d) + cert_errors(d)


def layer_errors(d):
    if "docker" in runtimes(d) and "virtualization-layer" not in (d.getVar("BBFILE_COLLECTIONS") or "").split():
        return ['KLEX_APP_RUNTIMES: "docker" needs the layer meta-virtualization. Add kas/apps-docker.yml of klex-os to '
                'the includes of your kas file']
    return []


def cert_errors(d):
    path = d.getVar("KLEX_APP_CERT") or ""
    if not path:
        return []
    if not runtimes(d):
        return ["KLEX_APP_CERT is set, but KLEX_APP_RUNTIMES is empty. Set the runtime or remove the certificate"]
    if not os.path.isfile(path):
        return ['KLEX_APP_CERT = "%s" does not exist' % path]
    with open(path, errors="replace") as f:
        text = f.read()
    # Never print the content, it could be a private key by mistake
    if "PRIVATE KEY" in text or text.count("-----BEGIN CERTIFICATE-----") != 1:
        return ["KLEX_APP_CERT must contain exactly one certificate (PEM) and no private key"]
    if d.getVar("KLEX_BUILD_TYPE") == "prod":
        with open(d.getVar("KLEX_DEV_APP_CERT")) as f:
            if f.read().split() == text.split():
                return ["KLEX_APP_CERT is the public dev certificate, everybody can sign apps for it. Prod builds need an own one"]
    update = d.getVar("KLEX_UPDATE_CERT") or ""
    if os.path.isfile(update):
        with open(update, errors="replace") as f:
            if f.read().split() == text.split():
                return ["KLEX_APP_CERT is the same as KLEX_UPDATE_CERT. Create an own CA for apps or remove it"]
    return []
