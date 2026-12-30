SUMMARY = "Takes over the secrets of the device from klex provision at the first start"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://klex-secrets.sh file://klex-secrets.service"
S = "${UNPACKDIR}"
PACKAGE_ARCH = "${MACHINE_ARCH}"

inherit systemd

SYSTEMD_SERVICE:${PN} = "klex-secrets.service"

do_install() {
    install -d ${D}${libexecdir} ${D}${systemd_system_unitdir} ${D}${nonarch_libdir}/tmpfiles.d
    sed 's#@PART@#${KLEX_BSP_PART}1#' ${S}/klex-secrets.sh > ${D}${libexecdir}/klex-secrets
    chmod 0755 ${D}${libexecdir}/klex-secrets
    sed 's#@LIBEXECDIR@#${libexecdir}#' ${S}/klex-secrets.service > ${D}${systemd_system_unitdir}/klex-secrets.service
    # Services get single secrets with LoadCredential
    echo 'd /data/klex/secrets 0700 root root' > ${D}${nonarch_libdir}/tmpfiles.d/klex-secrets.conf
}

FILES:${PN} += "${nonarch_libdir}/tmpfiles.d"
