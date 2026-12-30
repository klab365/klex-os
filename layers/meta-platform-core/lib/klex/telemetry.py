"""Address of the server for logs and metrics (KLEX_TELEMETRY_URL)."""
import re

HINT = "https://<host name>[:port][/path], e.g. https://otel.example.com"


def parse(url):
    """(host, port, path) or None if the address is not usable."""
    m = re.fullmatch(r"https://([a-z0-9]([a-z0-9.-]*[a-z0-9])?)(?::(\d{1,5}))?((?:/[\w.~-]+)*)/?", url)
    # The name in the certificate is compared with the host, this does not work with IP addresses
    if not m or re.fullmatch(r"[\d.]+", m[1]) or not 0 < int(m[3] or 443) < 65536:
        return None
    return m[1], int(m[3] or 443), m[4]


def config_errors(d):
    url = d.getVar("KLEX_TELEMETRY_URL") or ""
    errors = []
    if url and not parse(url):
        errors.append('KLEX_TELEMETRY_URL = "%s" is invalid (%s). It must be https and a name, not an IP address' % (url, HINT))
    if not re.fullmatch(r"[1-9]\d*M", d.getVar("KLEX_LOG_SIZE") or ""):
        errors.append('KLEX_LOG_SIZE = "%s" is invalid (size in megabytes, e.g. 64M)' % (d.getVar("KLEX_LOG_SIZE") or ""))
    return errors
