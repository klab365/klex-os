FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

# mtd: flash with the U-Boot environment, watchdog: "-device i6300esb" of QEMU
SRC_URI:append:qemuarm64 = " file://mtd.cfg file://watchdog.cfg"
