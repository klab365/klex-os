# Kernel options that klex-os needs. Required by the kernel recipe of every board,
# the build checks the result (lib/klex/bsp.py).
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI += "file://klex-verity.cfg file://klex-hardening.cfg"
SRC_URI += "${@'file://klex-hardening-prod.cfg' if d.getVar('KLEX_BUILD_TYPE') == 'prod' else ''}"

KLEX_INCLUDED = "1"
