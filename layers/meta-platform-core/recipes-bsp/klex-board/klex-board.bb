SUMMARY = "Board configuration generated from the KLEX_BSP_* values"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://system.toml file://bootstrapping.toml.in"
S = "${UNPACKDIR}"
PACKAGE_ARCH = "${MACHINE_ARCH}"

do_install() {
    install -d ${D}${sysconfdir}/rugix
    install -m 0644 ${S}/system.toml ${D}${sysconfdir}/rugix/
    sed 's/@@SIZE@@/${KLEX_SYSTEM_SIZE}/' ${S}/bootstrapping.toml.in > ${D}${sysconfdir}/rugix/bootstrapping.toml

    # A redundant environment has a second entry, separated by ";"
    echo "${KLEX_BSP_UBOOT_ENV}" | tr ';' '\n' | sed 's/^ *//' > ${D}${sysconfdir}/fw_env.config

    if [ "${KLEX_BSP_WATCHDOG}" != "none" ]; then
        install -d ${D}${systemd_unitdir}/system.conf.d
        printf '[Manager]\nWatchdogDevice=%s\nRuntimeWatchdogSec=30\nRebootWatchdogSec=2min\n' "${KLEX_BSP_WATCHDOG}" \
            > ${D}${systemd_unitdir}/system.conf.d/10-klex-watchdog.conf
    fi
}

FILES:${PN} += "${systemd_unitdir}/system.conf.d"

RDEPENDS:${PN} = "e2fsprogs-mke2fs kernel-image u-boot-default-env u-boot-fw-utils util-linux-sfdisk"
RDEPENDS:${PN} += "${@'' if d.getVar('KLEX_BSP_FDT') == 'firmware' else 'kernel-devicetree'}"
