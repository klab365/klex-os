FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI += "file://klex-config.toml"

do_install:append() {
    install -D -m 0644 ${UNPACKDIR}/klex-config.toml ${D}${sysconfdir}/containerd/config.toml
}
