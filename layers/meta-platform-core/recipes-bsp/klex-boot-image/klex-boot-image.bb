SUMMARY = "Boot partition with the A/B boot script, generated from the KLEX_BSP_* values"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://boot.cmd.in"
S = "${UNPACKDIR}"
PACKAGE_ARCH = "${MACHINE_ARCH}"

inherit nopackages deploy

DEPENDS = "dosfstools-native mtools-native u-boot-tools-native"

do_install[noexec] = "1"

python do_compile() {
    fdt = d.getVar("KLEX_BSP_FDT")
    boot = "booti" if d.getVar("TARGET_ARCH") == "aarch64" else "bootz"
    if fdt == "firmware":
        cmd = "  %s ${kernel_addr_r} - ${fdt_addr}" % boot
    else:
        cmd = ("  if load %s:${klex_part} ${fdt_addr_r} boot/%s; then\n"
               "    %s ${kernel_addr_r} - ${fdt_addr_r}\n  fi" % (d.getVar("KLEX_BSP_UBOOT_DISK"), fdt, boot))

    with open(d.expand("${S}/boot.cmd.in")) as f:
        script = f.read()
    for key, value in {
        "MACHINE": d.getVar("MACHINE"),
        "INIT": d.getVar("KLEX_BSP_UBOOT_INIT"),
        "WATCHDOG": " ".join(d.getVar("KLEX_BSP_UBOOT_WATCHDOG").split()),
        "PART": d.getVar("KLEX_BSP_PART"),
        "DISK": d.getVar("KLEX_BSP_UBOOT_DISK"),
        "CONSOLE": d.getVar("KLEX_BSP_CONSOLE"),
        "ARGS": d.getVar("KLEX_BSP_KERNEL_ARGS"),
        "KERNEL": d.getVar("KERNEL_IMAGETYPE"),
        "BOOT": cmd,
    }.items():
        script = script.replace("@@%s@@" % key, value)
    with open(d.expand("${B}/boot.cmd"), "w") as f:
        f.write(script)
}
do_compile[vardeps] += "MACHINE KLEX_BSP_FDT KLEX_BSP_UBOOT_INIT KLEX_BSP_UBOOT_WATCHDOG KLEX_BSP_PART KLEX_BSP_UBOOT_DISK KLEX_BSP_CONSOLE KLEX_BSP_KERNEL_ARGS KERNEL_IMAGETYPE TARGET_ARCH"

do_deploy() {
    rm -rf ${B}/fat ${B}/klex-boot.vfat
    # The marker starts the Rugix bootstrapping at the first boot
    install -d ${B}/fat/.rugix
    touch ${B}/fat/.rugix/bootstrap
    mkimage -T script -d ${B}/boot.cmd ${B}/fat/boot.scr
    mkdosfs -n BOOT -C ${B}/klex-boot.vfat 65536
    mcopy -i ${B}/klex-boot.vfat -s ${B}/fat/boot.scr ${B}/fat/.rugix ::/
    install -m 0644 ${B}/klex-boot.vfat ${DEPLOYDIR}/klex-boot.vfat
    install -m 0644 ${B}/boot.cmd ${DEPLOYDIR}/klex-boot.cmd
}
addtask deploy after do_compile before do_build
