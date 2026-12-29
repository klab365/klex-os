FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI:append:qemuarm64 = " file://redundant-env.cfg file://0001-qemu-arm-add-the-klex-os-key-to-the-control-device-t.patch"

# QEMU passes the control device tree, so the key is compiled in and added to it
python klex_qemu_key() {
    with open(d.getVar("KLEX_KEY_DTB"), "rb") as f:
        data = f.read()
    with open(d.expand("${S}/board/emulation/qemu-arm/klex-key.h"), "w") as f:
        f.write("static const unsigned char klex_key_dtb[] __aligned(8) = {%s};\n" % ",".join(str(b) for b in data))
}
do_configure[prefuncs] += "klex_qemu_key"
