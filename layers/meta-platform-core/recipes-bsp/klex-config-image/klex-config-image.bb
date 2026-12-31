SUMMARY = "Config partition of Rugix, starts the bootstrapping at the first boot"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

PACKAGE_ARCH = "${MACHINE_ARCH}"

inherit nopackages deploy

DEPENDS = "dosfstools-native mtools-native"

do_deploy[depends] += "${@' '.join(r + ':do_deploy' for r in d.getVar('KLEX_BSP_BOOT_RECIPES').split()) if d.getVar('KLEX_BSP_CONFIG_FILES') else ''}"

do_compile[noexec] = "1"
do_install[noexec] = "1"

do_deploy() {
    rm -rf ${B}/fat ${B}/klex-config.vfat
    install -d ${B}/fat/.rugix
    touch ${B}/fat/.rugix/bootstrap
    # The partition has 16 MiB, the last one is for klex-secrets
    mkdosfs -n CONFIG -C ${B}/klex-config.vfat 15360
    mcopy -i ${B}/klex-config.vfat -s ${B}/fat/.rugix ::/
    if [ "${KLEX_BSP_BOOT_FLOW}" = "rpi-tryboot" ]; then
        # Same content as Rugix writes for slot A
        printf '[all]\ntryboot_a_b=1\nboot_partition=2\n[tryboot]\nboot_partition=3' > ${B}/fat/autoboot.txt
        mcopy -i ${B}/klex-config.vfat ${B}/fat/autoboot.txt ::/
        for entry in ${@' '.join("'%s'" % e for e in d.getVar('KLEX_BSP_CONFIG_FILES').split())}; do
            mcopy -i ${B}/klex-config.vfat "${DEPLOY_DIR_IMAGE}/${entry%%;*}" "::/${entry#*;}"
        done
    fi
    install -m 0644 ${B}/klex-config.vfat ${DEPLOYDIR}/klex-config.vfat
}
addtask deploy after do_compile before do_build
