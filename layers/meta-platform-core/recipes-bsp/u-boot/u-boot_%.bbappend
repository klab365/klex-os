# A BSP with its own U-Boot recipe adds this file to its SRC_URI itself
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI += "file://klex-watchdog.cfg"
