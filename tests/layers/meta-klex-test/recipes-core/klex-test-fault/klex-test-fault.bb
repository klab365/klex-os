SUMMARY = "Breaks an update that is not confirmed yet, for tests/qemu.sh"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://klex-test-fault.sh file://klex-test-fault.service"
S = "${UNPACKDIR}"

inherit allarch systemd

SYSTEMD_SERVICE:${PN} = "klex-test-fault.service"

do_install() {
    install -D -m 0755 ${S}/klex-test-fault.sh ${D}${libexecdir}/klex-test-fault
    install -D -m 0644 ${S}/klex-test-fault.service ${D}${systemd_system_unitdir}/klex-test-fault.service
}
