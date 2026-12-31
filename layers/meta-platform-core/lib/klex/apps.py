"""Runtimes for apps that are installed without an update of the system (KLEX_APP_RUNTIMES)."""
import os

SUPPORTED = ("binary",)
# Known names with the reason why they are refused
REFUSED = {
    "docker": "it is planned, but not implemented yet",
    "podman": "rugix-ctrl always calls docker",
}


def config_errors(d):
    errors = []
    for name in (d.getVar("KLEX_APP_RUNTIMES") or "").split():
        if name in SUPPORTED:
            continue
        reason = REFUSED.get(name, "unknown, several are separated by spaces")
        errors.append('KLEX_APP_RUNTIMES: "%s" is not possible: %s. Supported: %s' % (name, reason, ", ".join(SUPPORTED)))
    return errors + cert_errors(d)


def cert_errors(d):
    path = d.getVar("KLEX_APP_CERT") or ""
    if not path:
        return []
    if not (d.getVar("KLEX_APP_RUNTIMES") or "").split():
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
