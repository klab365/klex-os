# U-Boot options and boot command of klex-os. Required by the U-Boot recipe of every
# board, the build checks the result (lib/klex/bsp.py).
KLEX_INCLUDED = "1"

FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI += "file://klex-watchdog.cfg file://klex-boot.cmd.in"

DEPENDS += "dtc-native openssl-native u-boot-tools-native"

# Public part of KLEX_BOOT_KEY as device tree node, U-Boot only starts images
# signed with this key. The board has to get it into the control device tree.
KLEX_KEY_DTB = "${WORKDIR}/klex-key/klex-key.dtb"

python klex_uboot_config() {
    import klex.bsp
    import klex.fit
    with open(d.expand("${UNPACKDIR}/klex-boot.cmd.in")) as f:
        script = klex.bsp.boot_command(d, f.read())
    with open(d.expand("${UNPACKDIR}/klex-boot.cfg"), "w") as f:
        f.write(klex.bsp.uboot_config(d, script))

    # Only these variables are read from the stored environment
    header = d.expand("${S}/include/env_flags.h")
    with open(header) as f:
        text = f.read()
    empty = '#define CFG_ENV_FLAGS_LIST_STATIC ""'
    flags = '#define CFG_ENV_FLAGS_LIST_STATIC "%s"' % klex.bsp.UBOOT_ENV_FLAGS
    if flags not in text:
        if empty not in text:
            bb.fatal("klex-os: cannot protect the U-Boot environment, include/env_flags.h has changed")
        with open(header, "w") as f:
            f.write(text.replace(empty, flags))

    klex.fit.public_key_dtb(d.getVar("KLEX_BOOT_KEY"), d.getVar("KLEX_KEY_DTB"), d.expand("${WORKDIR}/klex-key"))
}
klex_uboot_config[vardeps] += "KLEX_BSP_UBOOT_INIT KLEX_BSP_UBOOT_WATCHDOG KLEX_BSP_PART KLEX_BSP_UBOOT_DISK \
    KLEX_BSP_CONSOLE KLEX_BSP_KERNEL_ARGS KLEX_BSP_FIT_ADDR KLEX_BSP_FDT KLEX_BUILD_TYPE"
do_configure[prefuncs] += "klex_uboot_config"

# Fragments in SRC_URI are taken from the layer, so generated options are added here
do_configure:append() {
    for config in ${B}/.config ${B}/*/.config; do
        [ -f "$config" ] || continue
        dir=$(dirname "$config")
        merge_config.sh -m -O "$dir" "$config" ${UNPACKDIR}/klex-boot.cfg
        oe_runmake -C ${S} O="$dir" olddefconfig
    done
}
do_configure[file-checksums] += "${KLEX_BOOT_KEY}:True"
