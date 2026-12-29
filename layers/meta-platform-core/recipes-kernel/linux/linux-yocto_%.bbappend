# A BSP with its own kernel recipe adds these files to its SRC_URI itself. The
# build checks the resulting configuration for every kernel.
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI += "file://klex-verity.cfg file://klex-hardening.cfg"
SRC_URI += "${@'file://klex-hardening-prod.cfg' if d.getVar('KLEX_BUILD_TYPE') == 'prod' else ''}"

# Optional features of linux-yocto are applied after the files above and would
# turn the firewall back into modules
KERNEL_EXTRA_FEATURES = ""
