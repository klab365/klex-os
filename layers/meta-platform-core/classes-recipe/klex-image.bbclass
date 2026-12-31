# Base class of all klex-os images. Everything every image must have goes here.
inherit core-image

# Dev and prod images must not be mixed up, so it is part of the file name
IMAGE_BASENAME = "${PN}-${KLEX_BUILD_TYPE}"

# The rootfs is never changed on the device, persistent data belongs in /data.
IMAGE_FEATURES += "read-only-rootfs"
IMAGE_ROOTFS_EXTRA_SPACE = "0"
IMAGE_OVERHEAD_FACTOR = "1.05"
EXTRA_IMAGECMD:ext4 = "-b 4096 -i 8192 -O ^has_journal"

# SSH access with KLEX_PUB_KEY only
IMAGE_FEATURES += "ssh-server-dropbear"

CORE_IMAGE_EXTRA_INSTALL += "klex-board klex-hardening klex-hostname klex-rugix-conf klex-secrets klex-ssh-keys os-release tzdata-core"
CORE_IMAGE_EXTRA_INSTALL += "${@'klex-telemetry' if d.getVar('KLEX_TELEMETRY_URL') else ''}"
CORE_IMAGE_EXTRA_INSTALL += "${@'klex-apps' if d.getVar('KLEX_APP_RUNTIMES').split() else ''}"

# The kernel is in the signed boot image, not in the rootfs
PACKAGE_EXCLUDE += "kernel-image-*"

# --- Slot images -------------------------------------------------------------
# system.img  rootfs with the dm-verity hash tree behind it
# boot.img    FAT with fitImage: kernel, klex-init and the root hash of
#             system.img, signed with KLEX_BOOT_KEY and verified by U-Boot.
#             For rpi-tryboot see lib/klex/tryboot.py.
KLEX_SLOT_DIR = "${WORKDIR}/klex-slot"

do_klex_slot[depends] += "virtual/kernel:do_deploy klex-init:do_deploy u-boot-tools-native:do_populate_sysroot \
    dtc-native:do_populate_sysroot openssl-native:do_populate_sysroot dosfstools-native:do_populate_sysroot \
    mtools-native:do_populate_sysroot"
do_klex_slot[depends] += "${@' '.join(r + ':do_deploy' for r in d.getVar('KLEX_BSP_BOOT_RECIPES').split())}"
do_klex_slot[cleandirs] = "${KLEX_SLOT_DIR}"
do_klex_slot[file-checksums] += "${KLEX_BOOT_KEY}:True"
do_klex_slot[vardeps] += "KLEX_PRODUCT_ID KLEX_PRODUCT_VERSION KLEX_BSP_KERNEL_ADDR KLEX_BSP_FDT KERNEL_IMAGETYPE \
    KLEX_BSP_BOOT_FLOW KLEX_BSP_BOOT_FILES KLEX_BSP_PART KLEX_BSP_CONSOLE KLEX_BSP_KERNEL_ARGS"
python do_klex_slot() {
    import klex.image
    klex.image.create_slot(d)
}
addtask klex_slot after do_image_ext4 before do_image_wic

WKS_FILE_DEPENDS:append = " klex-config-image"
# With rpi-tryboot, the bootloader is in the EEPROM of the board
KLEX_BOOTLOADER = "${@'virtual/bootloader' if d.getVar('KLEX_BSP_BOOT_FLOW') == 'uboot' else ''}"
do_image_wic[depends] += "${@'virtual/bootloader:do_deploy' if d.getVar('KLEX_BOOTLOADER') else ''}"

# Replaces the command of meta-rugix: adds the check of product and version, which
# runs on the device before anything is written (klex-update-check).
IMAGE_CMD:rugixb:klex () {
    bundle="${WORKDIR}/build-rugixb"
    rm -rf "$bundle"
    install -d "$bundle/payloads"
    echo "${KLEX_PRODUCT_ID} ${KLEX_PRODUCT_VERSION}" > "$bundle/payloads/version"
    ln "${KLEX_SLOT_DIR}/boot.img" "$bundle/payloads/boot.img"
    ln "${KLEX_SLOT_DIR}/system.img" "$bundle/payloads/system.img"
    cat > "$bundle/rugix-bundle.toml" << 'TOML'
update-type = "full"
hash-algorithm = "sha512-256"

[[payloads]]
filename = "version"
[payloads.delivery]
type = "execute"
handler = ["/usr/libexec/klex-update-check"]
[payloads.block-encoding]
hash-algorithm = "sha512-256"
chunker = "casync-64"
TOML
    for slot in boot system; do
        cat >> "$bundle/rugix-bundle.toml" << TOML

[[payloads]]
filename = "$slot.img"
[payloads.delivery]
type = "slot"
slot = "$slot"
[payloads.block-encoding]
hash-algorithm = "sha512-256"
chunker = "casync-64"
compression = { type = "xz", level = 6 }
deduplication = true
TOML
    done
    PSEUDO_UNLOAD=1 rugix-bundler bundle "$bundle" "${IMGDEPLOYDIR}/${IMAGE_NAME}.rugixb"
}

# These are on the device, but not in the rootfs. Without this they are missing in the SBOM.
KLEX_SBOM_RECIPES = "virtual/kernel ${KLEX_BOOTLOADER} ${KLEX_BSP_BOOT_RECIPES} klex-init"
CYCLONEDX_EXTRA_RUNTIME_RECIPES += "${KLEX_SBOM_RECIPES}"
do_rootfs[depends] += "${@' '.join(r + ':do_populate_cyclonedx' for r in d.getVar('KLEX_SBOM_RECIPES').split())}"

# Checks the finished image and writes the board report
do_klex_check_image[depends] += "e2fsprogs-native:do_populate_sysroot mtools-native:do_populate_sysroot openssl-native:do_populate_sysroot \
    ${@'virtual/bootloader:do_deploy' if d.getVar('KLEX_BOOTLOADER') else ''}"
# Not a shipped file, but the check has to run again if the contract changes
do_klex_check_image[file-checksums] += "${KLEX_LAYERDIR}/../../cli/klexcli/board.py:True"
do_klex_check_image[file-checksums] += "${@'${KLEX_BSP_PROVISION}:True' if d.getVar('KLEX_BSP_PROVISION') else ''}"
python do_klex_check_image() {
    import klex.image
    klex.image.check(d)
}
addtask klex_check_image after do_image_wic before do_image_complete
