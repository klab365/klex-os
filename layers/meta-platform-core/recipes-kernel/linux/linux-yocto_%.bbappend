# A BSP with its own kernel recipe adds these files to its SRC_URI itself. The
# build checks the resulting configuration for every kernel.
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI += "file://klex-verity.cfg"
