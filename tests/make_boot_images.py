"""Broken boot images for tests/qemu.sh. Runs in the kas image with the tools and
the last image of the build: make_boot_images.py <slot dir> <key> <other key> <out>"""
import os
import shutil
import sys

sys.path.insert(0, "/repo/layers/meta-platform-core/lib")
import klex.fit as fit  # noqa: E402

slot, key, other, out = sys.argv[1:]
LOAD = "0x40400000"
BITS = fit.key_bits(key)


def image(name, its, sign_key):
    work = "/tmp/" + name
    os.makedirs(work)
    if sign_key:
        fit.sign(its, work + "/fitImage", sign_key, work)
    else:
        with open(work + "/fit.its", "w") as f:
            f.write(its)
        fit.run("mkimage", "-f", work + "/fit.its", work + "/fitImage")
    target = "%s/%s.img" % (out, name)
    shutil.copyfile(slot + "/boot.img", target)
    fit.run("mcopy", "-o", "-i", target, work + "/fitImage", "::/fitImage")


good = fit.its(slot + "/kernel.gz", LOAD, "arm64", BITS, slot + "/initramfs.cpio")
image("wrong-key", good, other)
start = good.index("            signature-1 {")
image("unsigned", good[:start] + good[good.index("};", start) + 2:], None)

# Valid header (4 KiB pages, may be loaded anywhere) and a single instruction: jump to itself
with open("/tmp/frozen-kernel", "wb") as f:
    f.write((b"\x00\x00\x00\x14" + bytes(12) + (4096).to_bytes(8, "little") + (0xa).to_bytes(8, "little")
             + bytes(24) + b"ARM\x64").ljust(4096, b"\0"))
image("frozen", fit.its("/tmp/frozen-kernel", LOAD, "arm64", BITS, slot + "/initramfs.cpio"), key)
