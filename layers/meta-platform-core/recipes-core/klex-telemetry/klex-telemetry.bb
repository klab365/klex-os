SUMMARY = "Sends logs and metrics to a server, see KLEX_TELEMETRY_URL"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://klex-telemetry.sh file://klex-telemetry.service file://klex-telemetry.conf \
    file://telemetry.yaml file://10-system.yaml"
S = "${UNPACKDIR}"

inherit allarch systemd useradd

SYSTEMD_SERVICE:${PN} = "klex-telemetry.service"
USERADD_PACKAGES = "${PN}"
USERADD_PARAM:${PN} = "--system --no-create-home --home-dir / --shell /sbin/nologin --user-group klex-telemetry"

def klex_telemetry_part(d, index):
    import klex.telemetry
    return str((klex.telemetry.parse(d.getVar("KLEX_TELEMETRY_URL") or "") or ("", "", ""))[index])

TELEMETRY_HOST = "${@klex_telemetry_part(d, 0)}"
TELEMETRY_PORT = "${@klex_telemetry_part(d, 1)}"
TELEMETRY_PATH = "${@klex_telemetry_part(d, 2)}"

do_install() {
    if [ -z "${TELEMETRY_HOST}" ]; then
        bbfatal "klex-telemetry needs KLEX_TELEMETRY_URL"
    fi
    install -d ${D}${sysconfdir}/klex/telemetry.d ${D}${libexecdir} ${D}${systemd_system_unitdir}
    sed -e 's#@HOST@#${TELEMETRY_HOST}#' -e 's#@PORT@#${TELEMETRY_PORT}#' -e 's#@PATH@#${TELEMETRY_PATH}#' \
        ${S}/telemetry.yaml > ${D}${sysconfdir}/klex/telemetry.yaml
    install -m 0644 ${S}/10-system.yaml ${D}${sysconfdir}/klex/telemetry.d/
    install -D -m 0644 ${S}/klex-telemetry.conf ${D}${nonarch_libdir}/tmpfiles.d/klex-telemetry.conf
    install -m 0755 ${S}/klex-telemetry.sh ${D}${libexecdir}/klex-telemetry
    sed 's#@LIBEXECDIR@#${libexecdir}#' ${S}/klex-telemetry.service > ${D}${systemd_system_unitdir}/klex-telemetry.service
}

FILES:${PN} += "${nonarch_libdir}/tmpfiles.d"
RDEPENDS:${PN} = "fluentbit ca-certificates"
