SUMMARY = "Starts the installed Rugix apps, see KLEX_APP_RUNTIMES"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://klex-apps-restore.service file://klex-apps-recover.service"
S = "${UNPACKDIR}"

inherit allarch systemd

SYSTEMD_SERVICE:${PN} = "klex-apps-restore.service klex-apps-recover.service"

do_install() {
    install -d ${D}${sysconfdir}/rugix ${D}${systemd_system_unitdir}
    echo 'service-manager = "systemd"' > ${D}${sysconfdir}/rugix/apps.toml
    if [ -n "${KLEX_APP_CERT}" ]; then
        install -m 0644 "${KLEX_APP_CERT}" ${D}${sysconfdir}/rugix/app-root.crt
    fi
    for unit in restore recover; do
        sed 's#@BINDIR@#${bindir}#' ${S}/klex-apps-$unit.service > ${D}${systemd_system_unitdir}/klex-apps-$unit.service
    done
}
do_install[file-checksums] += "${@'${KLEX_APP_CERT}:True' if d.getVar('KLEX_APP_CERT') else ''}"

RDEPENDS:${PN} = "rugix-ctrl"
