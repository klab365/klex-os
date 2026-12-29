FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI += "file://10-klex.conf"

do_install:append() {
    # The host key must stay the same, so it belongs to the persistent data
    echo 'DROPBEAR_RSAKEY_DIR=/data/klex/ssh' >> ${D}${sysconfdir}/default/dropbear
    install -D -m 0644 ${UNPACKDIR}/10-klex.conf ${D}${systemd_system_unitdir}/dropbearkey.service.d/10-klex.conf

    # Root with a key, never with a password
    sed -i '/DROPBEAR_EXTRA_ARGS=/d;/^# Disallow root/d' ${D}${sysconfdir}/default/dropbear
    echo 'DROPBEAR_EXTRA_ARGS="-s"' >> ${D}${sysconfdir}/default/dropbear
}

FILES:${PN} += "${systemd_system_unitdir}/dropbearkey.service.d"
