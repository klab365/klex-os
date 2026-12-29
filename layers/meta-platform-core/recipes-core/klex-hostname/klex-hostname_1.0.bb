SUMMARY = "Sets the hostname to <prefix>-<device suffix> at boot"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://klex-hostname.sh file://klex-hostname.service"
S = "${UNPACKDIR}"

inherit allarch systemd

SYSTEMD_SERVICE:${PN} = "klex-hostname.service"

do_install() {
    install -d ${D}${libexecdir} ${D}${systemd_system_unitdir}
    install -m 0755 ${S}/klex-hostname.sh ${D}${libexecdir}/klex-hostname
    install -m 0644 ${S}/klex-hostname.service ${D}${systemd_system_unitdir}/
    sed -i 's#@LIBEXECDIR@#${libexecdir}#' ${D}${systemd_system_unitdir}/klex-hostname.service
}
