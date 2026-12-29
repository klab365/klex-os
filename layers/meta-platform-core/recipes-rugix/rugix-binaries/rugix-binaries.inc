# Official static release binaries instead of building from source. Replaces the
# recipe of the same name in meta-rugix-core (higher layer priority) and avoids
# building Rust and LLVM.
LICENSE = "Apache-2.0"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/Apache-2.0;md5=89aea4e17d99a7cacdbeed46a0096b10"

RUGIX_ARCH = "${HOST_ARCH}"
SRC_URI = "https://github.com/rugix/rugix/releases/download/v${PV}/binaries-${RUGIX_ARCH}-unknown-linux-musl.tar;name=${RUGIX_ARCH};subdir=rugix-${RUGIX_ARCH}"
SRC_URI[aarch64.sha256sum] = "8759c8f0d27667d31b6f7baa6801489c88185cd150a27c93bedbef311420f7e0"
SRC_URI[x86_64.sha256sum] = "a5a4d8b82e24f42ceff4645d7d2b61e59e680b736b6d2bfcc950a81821357d40"

S = "${UNPACKDIR}/rugix-${RUGIX_ARCH}"

INHIBIT_PACKAGE_STRIP = "1"
INHIBIT_PACKAGE_DEBUG_SPLIT = "1"
INHIBIT_SYSROOT_STRIP = "1"

do_configure[noexec] = "1"
do_compile[noexec] = "1"

do_install() {
    install -d ${D}${bindir}
    install -m 0755 $(find ${S} -type f -name ${RUGIX_BINARY}) ${D}${bindir}/${RUGIX_BINARY}
}
