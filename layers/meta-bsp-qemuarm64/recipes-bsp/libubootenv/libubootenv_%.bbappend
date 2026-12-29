FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI:append:qemuarm64 = " file://0001-write-whole-flash-word.patch"
PACKAGE_ARCH:qemuarm64 = "${MACHINE_ARCH}"
