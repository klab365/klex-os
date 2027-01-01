# Stops the build right at the start if the product or the board is not fully
# described. Reports all mistakes at once.

def klex_product_errors(d):
    import os, re

    errors = []

    def check(var, pattern, hint, maxlen=None):
        value = d.getVar(var) or ""
        if not value:
            errors.append("%s is not set (%s)" % (var, hint))
        elif not re.fullmatch(pattern, value) or (maxlen and len(value) > maxlen):
            errors.append('%s = "%s" is invalid (%s)' % (var, value, hint))

    label = r"[a-z]([a-z0-9-]*[a-z0-9])?"
    label_hint = "lower-case letters, digits and hyphens, starts with a letter, max. 50 characters"
    check("KLEX_PRODUCT_ID", label, label_hint, 50)
    check("KLEX_PRODUCT_NAME", r"[\w .,()+-]+", "display name, letters, digits, spaces and .,()+-")
    check("KLEX_PRODUCT_VERSION", r"\d+\.\d+\.\d+([.+-][0-9a-z.+-]+)?", "e.g. 1.0.0")
    # Defaults to KLEX_PRODUCT_ID, do not report the same mistake twice
    if d.getVar("KLEX_PRODUCT_ID") and d.getVar("KLEX_HOSTNAME_PREFIX") != d.getVar("KLEX_PRODUCT_ID"):
        check("KLEX_HOSTNAME_PREFIX", label, label_hint, 50)
    check("KLEX_BUILD_TYPE", "dev|prod", "dev or prod")

    cert = d.getVar("KLEX_UPDATE_CERT") or ""
    if cert and not os.path.isfile(cert):
        errors.append('KLEX_UPDATE_CERT = "%s" does not exist' % cert)
    elif not cert and d.getVar("KLEX_BUILD_TYPE") == "prod":
        errors.append("KLEX_UPDATE_CERT is not set (required for prod builds, "
                      "for a dev build include kas/flavour/dev.yml)")

    key = d.getVar("KLEX_BOOT_KEY") or ""
    if not os.path.isfile(key):
        errors.append('KLEX_BOOT_KEY = "%s" does not exist' % key)
    elif d.getVar("KLEX_BUILD_TYPE") == "prod":
        with open(key) as own, open(d.getVar("KLEX_DEV_BOOT_KEY")) as dev:
            if own.read().split() == dev.read().split():
                errors.append("KLEX_BOOT_KEY is not set, prod builds need their own key (the default key is public)")

    keys = [k.strip() for k in (d.getVar("KLEX_PUB_KEY") or "").split(";") if k.strip()]
    if not keys:
        errors.append("KLEX_PUB_KEY is not set (public SSH key, put it into .env, see .env.example)")
    for key in keys:
        # Never print the value, it could be a private key by mistake
        if not re.fullmatch(r"(ssh-(ed25519|rsa)|ecdsa-sha2-\S+|sk-\S+) AAAA[A-Za-z0-9+/]+=*( [^\n]*)?", key):
            errors.append("KLEX_PUB_KEY is not a public SSH key (expected: ssh-ed25519 AAAA... comment)")

    import klex.apps, klex.telemetry
    return errors + klex.telemetry.config_errors(d) + klex.apps.config_errors(d)

python klex_config_check() {
    import klex.bsp
    message = ""
    errors = klex_product_errors(d)
    if errors:
        message += "\nProduct, set in local_conf_header of your kas file:\n  - " + "\n  - ".join(errors)
    errors = klex.bsp.config_errors(d)
    if errors:
        message += ("\nBoard %s, set in its kas/bsp file, example: kas/bsp/qemuarm64.yml:\n  - "
                    % d.getVar("MACHINE") + "\n  - ".join(errors))
    if message:
        bb.fatal("klex-os: the configuration is incomplete." + message)
}
addhandler klex_config_check
klex_config_check[eventmask] = "bb.event.ConfigParsed"
