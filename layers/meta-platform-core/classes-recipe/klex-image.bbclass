# Base class of all klex-os images. Everything every image must have goes here.
inherit core-image

# Dev and prod images must not be mixed up, so it is part of the file name
IMAGE_BASENAME = "${PN}-${KLEX_BUILD_TYPE}"

# The rootfs is never changed on the device, persistent data belongs in /data.
IMAGE_FEATURES += "read-only-rootfs"

# SSH access with KLEX_PUB_KEY only
IMAGE_FEATURES += "ssh-server-dropbear"

CORE_IMAGE_EXTRA_INSTALL += "klex-board klex-hostname klex-rugix-conf klex-ssh-keys os-release tzdata-core"

WKS_FILE_DEPENDS:append = " klex-boot-image"
do_image_complete[depends] += "virtual/bootloader:do_deploy"

# Checks the finished image and writes the board report
do_klex_check_image[depends] += "e2fsprogs-native:do_populate_sysroot mtools-native:do_populate_sysroot virtual/bootloader:do_deploy"
python do_klex_check_image() {
    import klex.image
    klex.image.check(d)
}
addtask klex_check_image after do_image_wic before do_image_complete
