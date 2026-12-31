require recipes-kernel/linux/klex-kernel.inc

FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI:append:rpi = " file://raspberrypi.cfg"
