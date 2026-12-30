SUMMARY = "Rugix configuration that is identical on all boards"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://klex-boot-confirm.sh file://klex-boot-confirm.service file://klex.toml file://klex-update-check.sh"
S = "${UNPACKDIR}"

inherit allarch systemd

SYSTEMD_SERVICE:${PN} = "klex-boot-confirm.service"

do_install() {
    install -d ${D}${sysconfdir}/rugix/state ${D}${libexecdir} ${D}${systemd_system_unitdir} ${D}/data

    # No writable overlay over the rootfs, only the paths in klex.toml are persistent
    echo 'overlay = "disabled"' > ${D}${sysconfdir}/rugix/state.toml
    install -m 0644 ${S}/klex.toml ${D}${sysconfdir}/rugix/state/

    # Secrets of this device, services get single ones with LoadCredential
    install -d ${D}${nonarch_libdir}/tmpfiles.d
    echo 'd /data/klex/secrets 0700 root root' > ${D}${nonarch_libdir}/tmpfiles.d/klex-secrets.conf

    install -d ${D}${systemd_unitdir}/journald.conf.d
    # The rate limit is per service, so that a broken one does not push out all other logs
    printf '[Journal]\nStorage=persistent\nSystemMaxUse=${KLEX_LOG_SIZE}\nForwardToSyslog=no\nRateLimitIntervalSec=30s\nRateLimitBurst=2000\n' \
        > ${D}${systemd_unitdir}/journald.conf.d/10-klex.conf

    if [ -n "${KLEX_UPDATE_CERT}" ]; then
        install -m 0644 "${KLEX_UPDATE_CERT}" ${D}${sysconfdir}/rugix/update-root.crt
        printf '[signatures]\nroots = ["${sysconfdir}/rugix/update-root.crt"]\n' > ${D}${sysconfdir}/rugix/ctrl.toml
    fi

    install -m 0755 ${S}/klex-update-check.sh ${D}${libexecdir}/klex-update-check
    install -m 0755 ${S}/klex-boot-confirm.sh ${D}${libexecdir}/klex-boot-confirm
    sed 's#@LIBEXECDIR@#${libexecdir}#' ${S}/klex-boot-confirm.service > ${D}${systemd_system_unitdir}/klex-boot-confirm.service
}
do_install[file-checksums] += "${@'${KLEX_UPDATE_CERT}:True' if d.getVar('KLEX_UPDATE_CERT') else ''}"

FILES:${PN} += "/data ${nonarch_libdir}/tmpfiles.d ${systemd_unitdir}/journald.conf.d"
RDEPENDS:${PN} = "rugix-ctrl"
