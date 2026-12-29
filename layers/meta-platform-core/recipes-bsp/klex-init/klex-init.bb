SUMMARY = "Opens the system with dm-verity, the only program of the initramfs"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://klex-init.c"
S = "${UNPACKDIR}"

inherit nopackages deploy

do_compile() {
    ${CC} ${CFLAGS} ${LDFLAGS} -Wall -Wextra -Werror -static -o ${B}/klex-init ${S}/klex-init.c
    ${STRIP} ${B}/klex-init
}

do_install[noexec] = "1"

do_deploy() {
    install -m 0755 ${B}/klex-init ${DEPLOYDIR}/klex-init
}
addtask deploy after do_compile before do_build
