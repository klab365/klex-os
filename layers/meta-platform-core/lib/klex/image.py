"""Checks the finished disk image and writes the board report."""
import glob
import os
import re
import subprocess

MIB = 1024 * 1024


def run(*cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout


class Slot:
    """Read access to the ext4 file system of the slot without mounting it."""

    def __init__(self, path):
        self.path = path

    def resolve(self, name):
        for _ in range(5):
            stat = run("debugfs", "-R", "stat %s" % name, self.path).decode(errors="replace")
            if "Type: symlink" not in stat:
                return name if "Type: regular" in stat else None
            target = re.search(r'Fast link dest: "(.*)"', stat)
            if not target:
                return None
            name = os.path.normpath(os.path.join(os.path.dirname(name), target.group(1)))
        return None

    def read(self, name):
        real = self.resolve(name)
        return run("debugfs", "-R", "cat %s" % real, self.path) if real else None

    def used(self):
        header = run("dumpe2fs", "-h", self.path).decode(errors="replace")
        value = lambda key: int(re.search(r"^%s:\s+(\d+)" % key, header, re.M).group(1))
        return (value("Block count") - value("Free blocks")) * value("Block size")


def newest(pattern):
    files = glob.glob(pattern)
    return max(files, key=os.path.getmtime) if files else None


def check(d):
    import bb
    results = []  # (state, title, detail)

    def result(ok, title, detail="", warn=False):
        results.append(("ok" if ok else "WARN" if warn else "FAIL", title, detail))

    boot = newest(d.expand("${WORKDIR}/build-wic/*.direct.p1"))
    system = newest(d.expand("${WORKDIR}/build-wic/*.direct.p2"))
    if not boot or not system:
        bb.fatal("klex-os: the image does not have a boot partition (1) and a slot A (2)")
    slot = Slot(system)

    # Boot partition
    files = run("mdir", "-i", boot, "-b", "-a", "-/", "::/").decode(errors="replace").split()
    result("::/boot.scr" in files, "boot script in the boot partition")
    result("::/.rugix/bootstrap" in files, "slot B and data are created at the first boot")
    kernel = d.getVar("KERNEL_IMAGETYPE")
    stray = any(os.path.basename(f) == kernel for f in files)
    result(not stray, "no kernel in the boot partition", "it would not be rolled back" if stray else "")

    # Slot
    data = slot.read("/boot/" + kernel)
    good = bool(data) and (d.getVar("TARGET_ARCH") != "aarch64" or data[56:60] == b"ARM\x64")
    result(good, "kernel /boot/%s in the slot" % kernel, "%.1f MiB" % (len(data) / MIB) if data else "missing")
    fdt = d.getVar("KLEX_BSP_FDT")
    if fdt != "firmware":
        data = slot.read("/boot/" + fdt)
        result(bool(data) and data[:4] == b"\xd0\x0d\xfe\xed", "device tree /boot/%s in the slot" % fdt)
    for name in ("/usr/bin/rugix-ctrl", "/usr/bin/fw_setenv", "/etc/fw_env.config", "/etc/rugix/system.toml",
                 "/etc/rugix/bootstrapping.toml", "/etc/rugix/state/klex.toml"):
        result(slot.resolve(name) is not None, "%s in the slot" % name)

    # Sizes
    number, unit = re.fullmatch(r"(\d+)([MG])iB", d.getVar("KLEX_SYSTEM_SIZE")).groups()
    limit = int(number) * MIB * (1024 if unit == "G" else 1)
    size, used = os.path.getsize(system), slot.used()
    result(size <= limit, "system fits into the slot", "%d of %d MiB" % (size // MIB, limit // MIB))
    result(used <= limit * 0.7, "reserve for later updates", "%d%% of the slot used" % (100 * used // limit), warn=True)

    # Settings that work, but are a risk
    prod = d.getVar("KLEX_BUILD_TYPE") == "prod"
    result(bool(d.getVar("KLEX_UPDATE_CERT")), "certificate for updates", d.getVar("KLEX_UPDATE_CERT") or "none", warn=not prod)
    features = (d.getVar("IMAGE_FEATURES") or "").split()
    is_open = {"empty-root-password", "allow-empty-password", "allow-root-login", "serial-autologin-root"} & set(features)
    result(not is_open, "no console login without a password", ", ".join(sorted(is_open)), warn=not prod)
    keys = [k.split() for k in d.getVar("KLEX_PUB_KEY").split(";") if k.strip()]
    data = slot.read(d.expand("${ROOT_HOME}/.ssh/authorized_keys")) or b""
    result(all(k[1].encode() in data for k in keys), "SSH access with a key only",
           ", ".join(" ".join(k[2:]) or k[0] for k in keys))
    watchdog = d.getVar("KLEX_BSP_WATCHDOG")
    result(watchdog != "none", "watchdog", watchdog if watchdog != "none" else "none, a frozen kernel stays frozen", warn=not prod)
    import klex.bsp
    config = d.expand("${DEPLOY_DIR_IMAGE}/klex-u-boot.config")
    early = klex.bsp.uboot_watchdog(d, klex.bsp.parse_config(config) if os.path.exists(config) else {})
    result(early is not None, "watchdog started by U-Boot", early or "no, a kernel that freezes early stays frozen", warn=True)
    result(";" in d.getVar("KLEX_BSP_UBOOT_ENV"), "redundant U-Boot environment",
           "" if ";" in d.getVar("KLEX_BSP_UBOOT_ENV") else "no, power loss while saving resets it to slot A", warn=True)

    part = d.getVar("KLEX_BSP_PART")
    lines = [
        "klex-os board report",
        "",
        d.expand("  Product     ${KLEX_PRODUCT_NAME} ${KLEX_PRODUCT_VERSION} (${KLEX_PRODUCT_ID}, ${KLEX_BUILD_TYPE})"),
        d.expand("  Platform    ${DISTRO_NAME} ${DISTRO_VERSION} (${KLEX_OS_COMMIT})"),
        d.expand("  Board       ${MACHINE}, boot flow ${KLEX_BSP_BOOT_FLOW}, console ${KLEX_BSP_CONSOLE}"),
        d.expand("  U-Boot env  ${KLEX_BSP_UBOOT_ENV}"),
        "",
        "  Partitions",
        "    %-16s boot       64 MiB" % (part + "1"),
        "    %-16s slot A     %d MiB" % (part + "2", limit // MIB),
        "    %-16s slot B     %d MiB   (created at the first boot)" % (part + "3", limit // MIB),
        "    %-16s data       rest       (created at the first boot)" % (part + "4"),
        "",
        "  Minimum disk size: %d MiB plus data" % (64 + 2 * limit // MIB + 8),
        "",
        "  Checks",
    ]
    lines += ["    %-4s  %s%s" % (s, t, ": " + x if x else "") for s, t, x in results]
    lines += ["", "  Still to test on the device: update, rollback, broken kernel, power loss."]
    report = "\n".join(lines) + "\n"

    path = d.expand("${IMGDEPLOYDIR}/${IMAGE_NAME}.board-report.txt")
    with open(path, "w") as f:
        f.write(report)
    link = d.expand("${IMGDEPLOYDIR}/${IMAGE_LINK_NAME}.board-report.txt")
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(os.path.basename(path), link)

    bb.plain(report)
    failed = [t for s, t, x in results if s == "FAIL"]
    if failed:
        bb.fatal("klex-os: the image check failed: " + ", ".join(failed))
