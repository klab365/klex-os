SUMMARY = "Public key for SSH access, see KLEX_PUB_KEY"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

S = "${UNPACKDIR}"

inherit allarch

python do_compile() {
    with open(d.expand("${B}/authorized_keys"), "w") as f:
        for key in d.getVar("KLEX_PUB_KEY").split(";"):
            if key.strip():
                f.write(key.strip() + "\n")
}
do_compile[vardeps] += "KLEX_PUB_KEY"

do_install() {
    install -d -m 0700 ${D}${ROOT_HOME} ${D}${ROOT_HOME}/.ssh
    install -m 0600 ${B}/authorized_keys ${D}${ROOT_HOME}/.ssh/authorized_keys
}

FILES:${PN} = "${ROOT_HOME}"
