SUMMARY = "Ports that the example product opens"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

inherit allarch

do_install() {
    install -d ${D}${sysconfdir}/klex/firewall.d
    # The app tests/apps/hello-compose
    echo 'tcp dport 8090 accept' > ${D}${sysconfdir}/klex/firewall.d/50-example.nft
}
