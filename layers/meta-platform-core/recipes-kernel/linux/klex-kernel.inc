# Kernel options that klex-os needs. Required by the kernel recipe of every board,
# the build checks the result (lib/klex/bsp.py).
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI += "file://klex-verity.cfg file://klex-hardening.cfg"
SRC_URI += "${@'file://klex-hardening-prod.cfg' if d.getVar('KLEX_BUILD_TYPE') == 'prod' else ''}"
SRC_URI += "${@'file://klex-docker.cfg' if 'docker' in d.getVar('KLEX_APP_RUNTIMES').split() else ''}"

# The options of meta-virtualization are not used: they build modules and are different on every kernel
SKIP_META_VIRT_KERNEL_INCLUDE = "1"
META_VIRT_KERNEL_CHECK_WARNING_INHIBIT = "1"

KLEX_INCLUDED = "1"
