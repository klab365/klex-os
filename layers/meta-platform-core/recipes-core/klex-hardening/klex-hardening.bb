SUMMARY = "Firewall, sysctl settings and restricted mounts"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://firewall.nft file://klex-firewall.service file://klex-mounts.service file://90-klex.conf"
S = "${UNPACKDIR}"

inherit allarch systemd

SYSTEMD_SERVICE:${PN} = "klex-firewall.service klex-mounts.service"

do_install() {
    install -d ${D}${sysconfdir}/klex/firewall.d ${D}${systemd_system_unitdir}
    install -m 0644 ${S}/firewall.nft ${D}${sysconfdir}/klex/
    install -D -m 0644 ${S}/90-klex.conf ${D}${nonarch_libdir}/sysctl.d/90-klex.conf
    sed 's#@SBINDIR@#${sbindir}#' ${S}/klex-firewall.service > ${D}${systemd_system_unitdir}/klex-firewall.service
    install -m 0644 ${S}/klex-mounts.service ${D}${systemd_system_unitdir}/

    # LLMNR is never needed. mDNS finds the device as <hostname>.local, only in dev.
    install -d ${D}${systemd_unitdir}/resolved.conf.d
    if [ "${KLEX_BUILD_TYPE}" = "dev" ]; then
        printf '[Resolve]\nLLMNR=no\nMulticastDNS=yes\n' > ${D}${systemd_unitdir}/resolved.conf.d/10-klex.conf
        echo 'udp dport 5353 accept' > ${D}${sysconfdir}/klex/firewall.d/10-dev-mdns.nft
    else
        printf '[Resolve]\nLLMNR=no\nMulticastDNS=no\n' > ${D}${systemd_unitdir}/resolved.conf.d/10-klex.conf
    fi
}

FILES:${PN} += "${nonarch_libdir}/sysctl.d ${systemd_unitdir}/resolved.conf.d"
RDEPENDS:${PN} = "nftables util-linux-mount"
