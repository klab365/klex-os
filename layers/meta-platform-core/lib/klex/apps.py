"""Runtimes for apps that are installed without an update of the system (KLEX_APP_RUNTIMES)."""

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
    return errors
