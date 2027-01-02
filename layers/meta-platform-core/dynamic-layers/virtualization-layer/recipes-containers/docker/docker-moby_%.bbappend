# Docker for KLEX_APP_RUNTIMES, only used together with kas/apps-docker.yml
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI += "file://daemon.json file://forward.nft file://nat.nft file://80-klex-docker.conf"

# The data is in /run/rugix/state, the reason is in klex-config.toml of containerd
# containerd-snapshotter is off: it keeps every layer packed and unpacked, which needs almost twice
# the space. Changing it on delivered devices would lose the volumes and images.
# The build of Docker adds the log driver journald if it finds libsystemd
DEPENDS:append:class-target = " systemd"

do_install:append() {
    install -d ${D}${sysconfdir}/docker ${D}${sysconfdir}/klex/forward.d ${D}${sysconfdir}/klex/tables.d
    install -m 0644 ${UNPACKDIR}/daemon.json ${D}${sysconfdir}/docker/
    install -m 0644 ${UNPACKDIR}/forward.nft ${D}${sysconfdir}/klex/forward.d/10-docker.nft
    install -m 0644 ${UNPACKDIR}/nat.nft ${D}${sysconfdir}/klex/tables.d/10-docker.nft
    install -D -m 0644 ${UNPACKDIR}/80-klex-docker.conf ${D}${nonarch_libdir}/sysctl.d/80-klex-docker.conf

    # Apps also have to start without a network. Waiting for it ends as failed unit, which
    # undoes an update.
    sed -i -e 's/network-online.target *//' -e '/^Wants=$/d' ${D}${systemd_system_unitdir}/docker.service
    if grep -q network-online ${D}${systemd_system_unitdir}/docker.service; then
        bbfatal "docker.service still waits for the network"
    fi
}

FILES:${PN} += "${sysconfdir}/klex ${nonarch_libdir}/sysctl.d"
