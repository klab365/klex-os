"""Boot flow rpi-tryboot: the firmware of the Raspberry Pi selects the slot.

The boot partition of a slot contains boot.img, a FAT image with everything that the
firmware loads (kernel, device trees, klex-init, arguments), and its signature boot.sig.
The firmware only checks the signature if secure boot is enabled in the SoC."""
import base64
import gzip
import hashlib
import os
import re

MIB = 1024 * 1024
# FAT32 needs at least 33 MiB
INNER_SIZE = 48 * MIB
# Selects boot.img, everything else is in it
OUTER_CONFIG = "boot_ramdisk=1\n"


def key_is_rsa2048(path):
    """The firmware supports no other keys. Compares the size, openssl is not available yet."""
    with open(path) as f:
        body = re.sub(r"-----[^-]+-----|\s", "", f.read())
    try:
        return 1100 < len(base64.b64decode(body)) < 1300
    except ValueError:
        return False


def boot_files(d):
    """(file in the deploy directory, path in boot.img)"""
    return [(e.split(";")[0], e.split(";")[-1]) for e in d.getVar("KLEX_BSP_BOOT_FILES").split()]


def config_txt():
    # boot.img is the same for both slots, so the firmware selects the arguments
    return """arm_64bit=1
kernel=kernel.img
initramfs initramfs.cpio followkernel
# The kernel is not one of Raspberry Pi OS
os_check=0
enable_uart=1
# The firmware starts the watchdog, systemd takes over
kernel_watchdog_timeout=60
[boot_partition=2]
cmdline=cmdline-a.txt
[boot_partition=3]
cmdline=cmdline-b.txt
[all]
"""


def cmdline(d, system):
    return " ".join(("root=%s%d console=%s panic=10 watchdog.open_timeout=60 %s" % (
        d.getVar("KLEX_BSP_PART"), system, d.getVar("KLEX_BSP_CONSOLE"), d.getVar("KLEX_BSP_KERNEL_ARGS"))).split()) + "\n"


def create(d, out, kernel):
    """boot.img of the slot, and an empty one for slot B of the factory image."""
    from klex.fit import run
    from klex.image import BOOT_SIZE
    deploy = d.getVar("DEPLOY_DIR_IMAGE")
    tree = out + "/tryboot"
    os.makedirs(tree)
    content = {"kernel.img": gzip.compress(kernel, 9, mtime=0), "config.txt": config_txt().encode(),
               "cmdline-a.txt": cmdline(d, 4).encode(), "cmdline-b.txt": cmdline(d, 5).encode()}
    with open(out + "/initramfs.cpio", "rb") as f:
        content["initramfs.cpio"] = f.read()
    for source, name in boot_files(d):
        with open(os.path.join(deploy, source), "rb") as f:
            content[name] = f.read()

    inner = tree + "/boot.img"
    run("mkdosfs", "-F", "32", "-s", "1", "-n", "BOOT", "-C", inner, str(INNER_SIZE // 1024))
    for directory in sorted({os.path.dirname(n) for n in content} - {""}):
        run("mmd", "-i", inner, "::/" + directory)
    for name, data in content.items():
        with open(tree + "/file", "wb") as f:
            f.write(data)
        run("mcopy", "-i", inner, tree + "/file", "::/" + name)

    # Same format as rpi-eeprom-digest
    with open(inner, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    run("openssl", "dgst", "-sha256", "-sign", d.getVar("KLEX_BOOT_KEY"), "-out", tree + "/signature", inner)
    with open(tree + "/signature", "rb") as f:
        signature = f.read()
    with open(tree + "/boot.sig", "w") as f:
        f.write("%s\nts: %s\nrsa2048: %s\n" % (digest, d.getVar("SOURCE_DATE_EPOCH") or "0", signature.hex()))
    with open(tree + "/config.txt", "w") as f:
        f.write(OUTER_CONFIG)

    run("mkdosfs", "-n", "BOOT", "-C", out + "/boot.img", str(BOOT_SIZE // 1024))
    run("mcopy", "-i", out + "/boot.img", tree + "/config.txt", inner, tree + "/boot.sig", "::/")
    # The partition has to exist, so that system A gets its number
    run("mkdosfs", "-n", "BOOT", "-C", out + "/boot-b.img", str(BOOT_SIZE // 1024))


def check(d, config, boot, initramfs, result):
    """Checks the boot partition that is really in the image."""
    import subprocess
    import tempfile
    from klex.image import run
    with tempfile.TemporaryDirectory(dir=d.getVar("WORKDIR")) as tmp:
        inner, public, signature = (os.path.join(tmp, n) for n in ("boot.img", "public.pem", "signature"))
        data = run("mtype", "-i", boot, "::/boot.img")
        with open(inner, "wb") as f:
            f.write(data)
        subprocess.run(["openssl", "rsa", "-in", d.getVar("KLEX_BOOT_KEY"), "-pubout", "-out", public], stderr=subprocess.DEVNULL)
        lines = run("mtype", "-i", boot, "::/boot.sig").decode(errors="replace").split("\n")
        match = re.search(r"^rsa2048: ([0-9a-f]{512})$", "\n".join(lines), re.M)
        with open(signature, "wb") as f:
            f.write(bytes.fromhex(match[1]) if match else b"")
        verified = b"Verified OK" in run("openssl", "dgst", "-sha256", "-verify", public, "-signature", signature, inner)
        result(verified and lines[0] == hashlib.sha256(data).hexdigest(), "boot.img is signed with the boot key")
        result(run("mtype", "-i", boot, "::/config.txt").decode() == OUTER_CONFIG, "the firmware loads boot.img")
        names = run("mdir", "-i", inner, "-b", "-a", "-/", "::/").decode(errors="replace").split()
        missing = [n for n in ["kernel.img", "initramfs.cpio", "config.txt", "cmdline-a.txt", "cmdline-b.txt"]
                   + [n for _, n in boot_files(d)] if "::/" + n not in names]
        result(not missing and run("mtype", "-i", inner, "::/initramfs.cpio") == initramfs,
               "boot.img with kernel, device trees and root hash", "missing: " + ", ".join(missing) if missing else "")
    check_bootloader(d, config, result)


def check_bootloader(d, partition, result):
    """The bootloader in the EEPROM needs the public key to check boot.img."""
    from klex.image import run
    title = "bootloader that checks the signature"
    if not d.getVar("KLEX_BSP_BOOTLOADER"):
        result(False, title, "not available for this board yet, a changed kernel is started", warn=True)
        return
    modulus = run("openssl", "rsa", "-in", d.getVar("KLEX_BOOT_KEY"), "-noout", "-modulus").decode().strip().split("=")[-1]
    # The bootloader has the key in little endian
    key = bytes.fromhex(modulus.zfill(512))[::-1]
    card = d.expand("${DEPLOY_DIR_IMAGE}/${KLEX_BSP_BOOTLOADER}")
    with open(card, "rb") as f:
        data = f.read()
    first = [e.split(";")[-1] for e in d.getVar("KLEX_BSP_CONFIG_FILES").split() if e.endswith("pieeprom.upd")]
    if first:
        image = run("mtype", "-i", partition, "::/" + first[0])
        digest = run("mtype", "-i", partition, "::/pieeprom.sig").decode(errors="replace").split("\n")[0]
        result(key in image and digest == hashlib.sha256(image).hexdigest() and image in data,
               "the first start loads the same bootloader")
    result(len(modulus) > 500 and key in data and b"SIGNED_BOOT=1" in data, title,
           "loaded at the first start" if first else "load it once with klex provision --bootloader")
    # Options like program_pubkey=1 cannot be undone, so nothing else is allowed
    config = run("mtype", "-i", card + "@@1M", "::/config.txt")
    result(config == b"uart_2ndstage=1\n", "the bootloader card burns nothing into the chip")
