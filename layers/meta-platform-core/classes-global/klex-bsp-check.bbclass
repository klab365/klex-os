# Checks the kernel and U-Boot configuration of the board before they are
# compiled. The KLEX_BSP_* values are checked by klex-config-check, the finished
# image by klex-image. The rules are in lib/klex.

python do_klex_check_kernel() {
    import klex.bsp
    klex.bsp.check_kernel(d)
}
do_klex_check_kernel[vardeps] += "KLEX_BSP_BOOT_FLOW KLEX_BSP_DISK KLEX_BSP_UBOOT_ENV KLEX_BSP_WATCHDOG"

python do_klex_check_uboot() {
    import klex.bsp
    klex.bsp.check_uboot(d)
}
do_klex_check_uboot[vardeps] += "KLEX_BSP_UBOOT_ENV"

python () {
    if bb.data.inherits_class("kernel", d) and "virtual/kernel" in (d.getVar("PROVIDES") or "").split():
        bb.build.addtask("do_klex_check_kernel", "do_compile", "do_configure", d)
    elif "virtual/bootloader" in (d.getVar("PROVIDES") or "").split() and d.getVar("KLEX_BSP_BOOT_FLOW") == "uboot":
        bb.build.addtask("do_klex_check_uboot", "do_compile", "do_configure", d)
        # For the board report
        d.appendVar("do_deploy", """
    for c in ${B}/.config ${B}/*/.config; do
        if [ -f "$c" ]; then install -m 0644 "$c" ${DEPLOYDIR}/klex-u-boot.config; fi
    done
""")
}
