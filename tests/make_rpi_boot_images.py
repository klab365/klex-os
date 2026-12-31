"""Broken boot partitions for tests/rpi.sh. Runs in the kas image with the tools and the
last image of the build: make_rpi_boot_images.py <slot dir> <key> <other key> <out>"""
import gzip
import hashlib
import shutil
import subprocess
import sys

slot, key, other, out = sys.argv[1:]


def run(*command):
    subprocess.run(command, check=True)


def image(name, sign_key, kernel=None):
    target, inner = "/tmp/%s.img" % name, "/tmp/%s-boot.img" % name
    shutil.copyfile(slot + "/boot.img", target)
    run("mcopy", "-n", "-i", target, "::/boot.img", inner)
    if kernel:
        with open("/tmp/kernel", "wb") as f:
            f.write(kernel)
        run("mcopy", "-o", "-i", inner, "/tmp/kernel", "::/kernel.img")
    with open(inner, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    signature = b""
    if sign_key:
        signature = subprocess.run(["openssl", "dgst", "-sha256", "-sign", sign_key, inner], check=True, stdout=subprocess.PIPE).stdout
    with open("/tmp/boot.sig", "w") as f:
        f.write("%s\nts: 0\n" % digest + ("rsa2048: %s\n" % signature.hex() if signature else ""))
    run("mcopy", "-o", "-i", target, inner, "::/boot.img")
    run("mcopy", "-o", "-i", target, "/tmp/boot.sig", "::/boot.sig")
    with open(target, "rb") as f, gzip.open("%s/%s.img.gz" % (out, name), "wb", 6) as z:
        shutil.copyfileobj(f, z)


# Valid header (4 KiB pages, may be loaded anywhere) and a single instruction: jump to itself
image("frozen", key, (b"\x00\x00\x00\x14" + bytes(12) + (4096).to_bytes(8, "little") + (0xa).to_bytes(8, "little")
                      + bytes(24) + b"ARM\x64").ljust(4096, b"\0"))
image("wrong-key", other)
image("unsigned", None)
