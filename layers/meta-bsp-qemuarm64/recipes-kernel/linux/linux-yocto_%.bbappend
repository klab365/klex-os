FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

# mtd: flash with the U-Boot environment, watchdog: "-device i6300esb" of QEMU
SRC_URI:append:qemuarm64 = " file://mtd.cfg file://watchdog.cfg"

# The name of the board in the kernel configuration of Yocto
KMACHINE:qemuarm64 = "qemuarm64"
