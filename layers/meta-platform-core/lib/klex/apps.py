"""Apps that are installed without an update of the system (KLEX_APP_RUNTIMES, KLEX_APP_CERT)."""
import os

# Runtime -> RUGIX_FEATURES of meta-rugix, which does the work. Products only know KLEX_ names.
RUNTIMES = {"binary": "apps"}
# Known names with the reason why they are refused
REFUSED = {
    "docker": "it is planned, but not tested yet",
    "podman": "rugix-ctrl always calls docker",
}


def runtimes(d):
    return (d.getVar("KLEX_APP_RUNTIMES") or "").split()


def rugix_features(d):
    return " ".join(sorted({RUNTIMES[r] for r in runtimes(d) if r in RUNTIMES}))


def config_errors(d):
    return ['KLEX_APP_RUNTIMES: "%s" is not possible: %s. Supported: %s'
            % (r, REFUSED.get(r, "unknown, several are separated by spaces"), ", ".join(RUNTIMES))
            for r in runtimes(d) if r not in RUNTIMES] + cert_errors(d)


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
    update = d.getVar("KLEX_UPDATE_CERT") or ""
    if os.path.isfile(update):
        with open(update, errors="replace") as f:
            if f.read().split() == text.split():
                return ["KLEX_APP_CERT is the same as KLEX_UPDATE_CERT. Create an own CA for apps or remove it"]
    return []
