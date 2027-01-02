"""Checks the finished disk image and writes the board report."""
import glob
import os
import re
import subprocess

MIB = 1024 * 1024
BOOT_SIZE = 64 * MIB
# Behind the file system of the config partition, see klex-secrets
SECRETS_OFFSET = 15 * MIB
SECRETS_SIZE = MIB


def partition(wic, number):
    """(offset, size) of a GPT partition in bytes."""
    import struct
    with open(wic, "rb") as f:
        f.seek(512)
        header = f.read(92)
        table, = struct.unpack_from("<Q", header, 72)
        entry_size, = struct.unpack_from("<I", header, 84)
        f.seek(table * 512 + (number - 1) * entry_size)
        first, last = struct.unpack_from("<QQ", f.read(entry_size), 32)
    return first * 512, (last - first + 1) * 512


def secrets_place(wic):
    """Where klex provision puts the secrets of a device. None if there is no space."""
    start, size = partition(wic, 1)
    with open(wic, "rb") as f:
        f.seek(start)
        boot = f.read(512)
        sectors = int.from_bytes(boot[19:21], "little") or int.from_bytes(boot[32:36], "little")
        f.seek(start + SECRETS_OFFSET)
        empty = not f.read(SECRETS_SIZE).strip(b"\0")
    if size < SECRETS_OFFSET + SECRETS_SIZE or sectors * 512 > SECRETS_OFFSET or not empty:
        return None
    return {"offset": start + SECRETS_OFFSET, "size": SECRETS_SIZE}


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

    def kind(self, name):
        """directory, regular, symlink ... or None if it does not exist"""
        found = re.search(r"Type: (\w+)", run("debugfs", "-R", "stat %s" % name, self.path).decode(errors="replace"))
        return found.group(1) if found else None

    def names(self, directory):
        lines = run("debugfs", "-R", "ls -p %s" % directory, self.path).decode(errors="replace").splitlines()
        return [f[5] for f in (line.split("/") for line in lines) if len(f) > 5 and f[5] not in ("", ".", "..")]

    def has_kernel(self):
        return b"Image" in run("debugfs", "-R", "ls -p /boot", self.path)

    def used(self):
        header = run("dumpe2fs", "-h", self.path).decode(errors="replace")
        value = lambda key: int(re.search(r"^%s:\s+(\d+)" % key, header, re.M).group(1))
        return (value("Block count") - value("Free blocks")) * value("Block size")


# Yocto mounts a volatile overlay over them after Rugix has mounted the persistent directories
VOLATILE = ("/var/lib", "/var/cache", "/var/spool", "/srv")


def persist_errors(slot):
    """Persistent paths (/etc/rugix/state/*.toml) that do not work with a read-only system. Rugix stops
    at the first one: the confirmed system still starts, but without them, and every update is undone."""
    import tomllib
    errors = []
    for name in sorted(slot.names("/etc/rugix/state")):
        if not name.endswith(".toml"):
            continue
        for entry in tomllib.loads((slot.read("/etc/rugix/state/" + name) or b"").decode()).get("persist", []):
            path, kind = (entry["directory"], "directory") if "directory" in entry else (entry["file"], "regular")
            path = "/" + path.strip("/")
            if any((path + "/").startswith(v + "/") for v in VOLATILE):
                errors.append("%s in %s is hidden by a volatile overlay, use a directory in /data" % (path, name))
            elif slot.kind(path) != kind:
                errors.append("%s in %s does not exist in the image, its recipe has to create it" % (path, name))
    return errors


def newest(pattern):
    files = glob.glob(pattern)
    return max(files, key=os.path.getmtime) if files else None


def verity_ok(system, initramfs):
    """Recalculates the root hash of the partition that is really in the image."""
    import shutil
    import tempfile
    import klex.verity
    verity = re.search(rb"(\d+) ([0-9a-f]{64}) ([0-9a-f]{64})\n", initramfs)
    if not verity:
        return False
    blocks, root, salt = int(verity[1]), verity[2].decode(), bytes.fromhex(verity[3].decode())
    with tempfile.NamedTemporaryFile(dir=os.path.dirname(system)) as copy:
        with open(system, "rb") as f:
            shutil.copyfileobj(f, copy)
        copy.flush()
        with open(system, "rb") as f:
            original = f.read()
        os.truncate(copy.name, blocks * klex.verity.BLOCK)
        if klex.verity.append_tree(copy.name, salt) != (blocks, root):
            return False
        # The tree in the image must be identical, too
        with open(copy.name, "rb") as f:
            expected = f.read()
        return original[:len(expected)] == expected


def create_slot(d):
    """system.img with dm-verity and the signed boot.img that belongs to it."""
    import gzip
    import hashlib
    import shutil
    import klex.fit
    import klex.verity

    out = d.getVar("KLEX_SLOT_DIR")
    deploy = d.getVar("DEPLOY_DIR_IMAGE")
    system = out + "/system.img"
    # Not IMAGE_NAME: its time stamp is newer if only this task runs again
    shutil.copyfile(d.expand("${IMGDEPLOYDIR}/${IMAGE_LINK_NAME}.ext4"), system)
    salt = hashlib.sha256(d.expand("${KLEX_PRODUCT_ID} ${KLEX_PRODUCT_VERSION} ${MACHINE}").encode()).digest()
    blocks, root = klex.verity.append_tree(system, salt)

    with open(deploy + "/klex-init", "rb") as f:
        init = f.read()
    klex.fit.cpio([("init", 0o100755, init),
                   ("verity", 0o100444, ("%d %s %s\n" % (blocks, root, salt.hex())).encode())], out + "/initramfs.cpio")
    with open(d.expand("${DEPLOY_DIR_IMAGE}/${KERNEL_IMAGETYPE}"), "rb") as f:
        kernel = f.read()
    if d.getVar("KLEX_BSP_BOOT_FLOW") == "rpi-tryboot":
        import klex.tryboot
        klex.tryboot.create(d, out, kernel)
        return
    with open(out + "/kernel.gz", "wb") as f:
        f.write(gzip.compress(kernel, 9, mtime=0))
    fdt = d.getVar("KLEX_BSP_FDT")
    key = d.getVar("KLEX_BOOT_KEY")
    arch = "arm64" if d.getVar("TARGET_ARCH") == "aarch64" else "arm"
    its = klex.fit.its(out + "/kernel.gz", d.getVar("KLEX_BSP_KERNEL_ADDR"), arch, klex.fit.key_bits(key),
                       out + "/initramfs.cpio", None if fdt == "firmware" else "%s/%s" % (deploy, fdt))
    klex.fit.sign(its, out + "/fitImage", key, out)

    klex.fit.run("mkdosfs", "-n", "BOOT", "-C", out + "/boot.img", str(BOOT_SIZE // 1024))
    klex.fit.run("mcopy", "-i", out + "/boot.img", out + "/fitImage", "::/")


def write_info(d):
    """<image>.klex.json: tells the klex command which files belong to the image."""
    import datetime
    import hashlib
    import json
    import shutil
    out = d.getVar("IMGDEPLOYDIR")
    link = d.getVar("IMAGE_LINK_NAME")
    wic = os.path.realpath("%s/%s.wic" % (out, link))
    h = hashlib.sha256()
    with open(wic, "rb") as f:
        for block in iter(lambda: f.read(MIB), b""):
            h.update(block)
    files = {"image.wic": link + ".wic", "update.unsigned.rugixb": link + ".rugixb",
             "update.unsigned.rugixb.hash": link + ".rugixb.hash", "board-report.txt": link + ".board-report.txt",
             "sbom.cdx.json": link + ".cyclonedx.bom.json", "vex.cdx.json": link + ".cyclonedx.vex.json", "rugix-bundler": link + ".rugix-bundler"}
    # klex release signs with it. It is a static program and runs in the kas container.
    shutil.copyfile(d.expand("${STAGING_BINDIR_NATIVE}/rugix-bundler"), "%s/%s.rugix-bundler" % (out, link))
    if d.getVar("KLEX_BSP_PROVISION"):
        files["provision.py"] = link + ".provision.py"
        shutil.copyfile(d.getVar("KLEX_BSP_PROVISION"), "%s/%s.provision.py" % (out, link))
        files.update({f: f for f in d.getVar("KLEX_BSP_PROVISION_FILES").split()})
    bootloader = None
    if d.getVar("KLEX_BSP_BOOTLOADER"):
        files["bootloader.img"] = d.getVar("KLEX_BSP_BOOTLOADER")
        with open(d.expand("${DEPLOY_DIR_IMAGE}/${KLEX_BSP_BOOTLOADER}"), "rb") as f:
            bootloader = {"sha256": hashlib.sha256(f.read()).hexdigest(),
                          "public_dev_key": d.getVar("KLEX_BOOT_KEY") == d.getVar("KLEX_DEV_BOOT_KEY")}
    info = {
        "product_id": d.getVar("KLEX_PRODUCT_ID"), "product_name": d.getVar("KLEX_PRODUCT_NAME"),
        "version": d.getVar("KLEX_PRODUCT_VERSION"), "build_type": d.getVar("KLEX_BUILD_TYPE"),
        "machine": d.getVar("MACHINE"), "klex_os_commit": d.getVar("KLEX_OS_COMMIT"), "sha256": h.hexdigest(),
        "secrets": secrets_place(wic), "bootloader": bootloader,
        "built": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "files": files,
    }
    with open(d.expand("%s/${IMAGE_NAME}.klex.json" % out), "w") as f:
        json.dump(info, f)
    path = "%s/%s.klex.json" % (out, link)
    if os.path.lexists(path):
        os.remove(path)
    os.symlink(d.expand("${IMAGE_NAME}.klex.json"), path)


def check_fit(d, boot, initramfs, result):
    # Verified boot: U-Boot contains the key, the boot image is signed with it and
    # contains the root hash of this system
    fit = run("mtype", "-i", boot, "::/fitImage")
    key = d.getVar("KLEX_BOOT_KEY")
    modulus = run("openssl", "rsa", "-in", key, "-noout", "-modulus").decode().strip().split("=")[-1]
    public = bytes.fromhex(modulus.zfill(len(modulus) + len(modulus) % 2))
    # The name of the binary depends on the board: u-boot.bin, u-boot.img, u-boot-dtb.bin ...
    binaries = sorted({os.path.realpath(f) for f in glob.glob(d.expand("${DEPLOY_DIR_IMAGE}/u-boot*"))})
    with_key = [f for f in binaries if public and public in open(f, "rb").read()]
    if with_key:
        key_info = "public dev key" if key == d.getVar("KLEX_DEV_BOOT_KEY") else os.path.basename(with_key[0])
    else:
        key_info = ("not found in %s. The BSP has to add KLEX_KEY_DTB to the control device tree of U-Boot, "
                    "example: meta-bsp-qemuarm64" % (", ".join(map(os.path.basename, binaries)) or "u-boot*"))
    result(bool(with_key), "U-Boot contains the key of the boot image", key_info)
    result(len(fit) > 0 and b"signature-1" in fit and initramfs in fit, "signed boot image with kernel and root hash",
           "%.1f of %d MiB" % (len(fit) / MIB, BOOT_SIZE // MIB))


def check(d):
    import bb
    results = []  # (state, title, detail)

    def result(ok, title, detail="", warn=False):
        results.append(("ok" if ok else "WARN" if warn else "FAIL", title, detail))

    tryboot = d.getVar("KLEX_BSP_BOOT_FLOW") == "rpi-tryboot"
    system_a = 4 if tryboot else 3
    config, boot, system = (newest(d.expand("${WORKDIR}/build-wic/*.direct.p%d" % n)) for n in (1, 2, system_a))
    if not (config and boot and system):
        bb.fatal("klex-os: the image needs the partitions config (1), boot A (2) and system A (%d)" % system_a)
    slot = Slot(system)

    files = run("mdir", "-i", config, "-b", "-a", "-/", "::/").decode(errors="replace").split()
    files = [f for f in files if not f.endswith("/")]
    result("::/.rugix/bootstrap" in files, "slot B and data are created at the first boot")
    expected = {"::/.rugix/bootstrap"} | ({"::/autoboot.txt"} if tryboot else set())
    expected |= {"::/" + e.split(";")[-1] for e in d.getVar("KLEX_BSP_CONFIG_FILES").split()}
    wrong = sorted(expected ^ set(files))
    result(not wrong, "nothing else in the config partition", " ".join(wrong))

    result(secrets_place(os.path.realpath(d.expand("${IMGDEPLOYDIR}/${IMAGE_LINK_NAME}.wic"))) is not None,
           "space for the secrets of klex provision")

    with open(d.expand("${KLEX_SLOT_DIR}/initramfs.cpio"), "rb") as f:
        initramfs = f.read()
    if tryboot:
        import klex.tryboot
        klex.tryboot.check(d, config, boot, initramfs, result)
    else:
        check_fit(d, boot, initramfs, result)
    result(verity_ok(system, initramfs), "system matches the signed root hash")

    # Slot
    result(slot.resolve("/usr/bin/rugix-ctrl") is not None and not slot.has_kernel(), "no second kernel in the system")
    for name in (*(() if tryboot else ("/usr/bin/fw_setenv", "/etc/fw_env.config")),
                 "/usr/bin/rugix-ctrl", "/usr/libexec/klex-update-check", "/etc/klex/firewall.nft", "/usr/lib/sysctl.d/90-klex.conf", "/etc/rugix/system.toml", "/etc/rugix/bootstrapping.toml", "/etc/rugix/state/klex.toml"):
        result(slot.resolve(name) is not None, "%s in the system" % name)

    errors = persist_errors(slot)
    result(not errors, "persistent paths can be mounted", "; ".join(errors))

    telemetry = d.getVar("KLEX_TELEMETRY_URL")
    if telemetry:
        missing = [n for n in ("/usr/bin/fluent-bit", "/usr/libexec/klex-telemetry", "/etc/klex/telemetry.yaml",
                               "/etc/ssl/certs/ca-certificates.crt") if slot.resolve(n) is None]
        result(not missing, "logs and metrics are sent", "missing: " + ", ".join(missing) if missing else telemetry)

    # SBOM: the parts outside of the rootfs are easily forgotten
    import json
    components = []
    # The directory contains the file and a link to it
    for path in {os.path.realpath(p) for p in glob.glob(d.expand("${CYCLONEDX_TMP_EXPORT_DIR}/*.bom.json"))}:
        with open(path) as f:
            components += json.load(f).get("components", [])
    purls = [c.get("purl") or "" for c in components]
    recipes = [d.getVar("PREFERRED_PROVIDER_" + r) or r for r in d.getVar("KLEX_SBOM_RECIPES").split()] + ["rugix-ctrl"]
    missing = [r for r in recipes if not any(re.match(r"pkg:yocto/([^@?]*/)?%s@" % re.escape(r), p) for p in purls)]
    result(bool(components) and not missing, "SBOM with " + ", ".join(recipes),
           "missing: " + ", ".join(missing) if missing else "%d components" % len(components))

    # Sizes
    number, unit = re.fullmatch(r"(\d+)([MG])iB", d.getVar("KLEX_SYSTEM_SIZE")).groups()
    limit = int(number) * MIB * (1024 if unit == "G" else 1)
    size, used = os.path.getsize(system), slot.used()
    result(size <= limit, "system fits into the slot", "%d of %d MiB" % (size // MIB, limit // MIB))
    result(used <= limit * 0.7, "reserve for later updates", "%d%% of the slot used" % (100 * used // limit), warn=True)

    # Settings that work, but are a risk
    prod = d.getVar("KLEX_BUILD_TYPE") == "prod"
    result(bool(d.getVar("KLEX_UPDATE_CERT")), "certificate for updates", d.getVar("KLEX_UPDATE_CERT") or "none", warn=not prod)
    if (d.getVar("KLEX_APP_RUNTIMES") or "").split():
        cert = d.getVar("KLEX_APP_CERT")
        public = cert == d.getVar("KLEX_DEV_APP_CERT")
        result(bool(cert) and not public, "own certificate for apps", "public dev certificate" if public
               else cert or "none, whoever signs apps can sign updates", warn=True)
    features = (d.getVar("IMAGE_FEATURES") or "").split()
    is_open = {"empty-root-password", "allow-empty-password", "allow-root-login", "serial-autologin-root"} & set(features)
    result(not is_open, "no console login without a password", ", ".join(sorted(is_open)), warn=not prod)
    keys = [k.split() for k in d.getVar("KLEX_PUB_KEY").split(";") if k.strip()]
    data = slot.read(d.expand("${ROOT_HOME}/.ssh/authorized_keys")) or b""
    result(all(k[1].encode() in data for k in keys), "SSH access with a key only",
           ", ".join(" ".join(k[2:]) or k[0] for k in keys))
    watchdog = d.getVar("KLEX_BSP_WATCHDOG")
    result(watchdog != "none", "watchdog", watchdog if watchdog != "none" else "none, a frozen kernel stays frozen", warn=not prod)
    if not tryboot:
        import klex.bsp
        config = d.expand("${DEPLOY_DIR_IMAGE}/klex-u-boot.config")
        early = klex.bsp.uboot_watchdog(d, klex.bsp.parse_config(config) if os.path.exists(config) else {})
        result(early is not None, "watchdog started by U-Boot", early or "no, a kernel that freezes early stays frozen", warn=True)
        result(";" in d.getVar("KLEX_BSP_UBOOT_ENV"), "redundant U-Boot environment",
               "" if ";" in d.getVar("KLEX_BSP_UBOOT_ENV") else "no, power loss while saving resets it to slot A", warn=True)

    provision = d.getVar("KLEX_BSP_PROVISION")
    if provision:
        # In an own process, the code of the board must not influence the build
        r = subprocess.run(["python3", "-B", "-m", "klexcli.board", provision], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           env={**os.environ, "PYTHONPATH": d.expand("${KLEX_LAYERDIR}/../../cli")})
        result(r.returncode == 0, "provision.py fulfills the contract", r.stdout.decode(errors="replace").strip())
    else:
        result(False, "provision.py of the board", "none, klex provision cannot load the image", warn=True)

    part = d.getVar("KLEX_BSP_PART")
    created = "   (created at the first boot)"
    slots = [("boot A", BOOT_SIZE, "   signed kernel"), ("system A", limit, ""), ("boot B", BOOT_SIZE, created), ("system B", limit, created)]
    if tryboot:
        slots = [slots[0], ("boot B", BOOT_SIZE, "   (empty)"), slots[1], slots[3]]
    slots = ["    %-16s %-10s %d MiB%s" % (part + str(n), name, size // MIB, text) for n, (name, size, text) in enumerate(slots, 2)]
    lines = [
        "klex-os board report",
        "",
        d.expand("  Product     ${KLEX_PRODUCT_NAME} ${KLEX_PRODUCT_VERSION} (${KLEX_PRODUCT_ID}, ${KLEX_BUILD_TYPE})"),
        d.expand("  Platform    ${DISTRO_NAME} ${DISTRO_VERSION} (${KLEX_OS_COMMIT})"),
        d.expand("  Board       ${MACHINE}, boot flow ${KLEX_BSP_BOOT_FLOW}, console ${KLEX_BSP_CONSOLE}"),
        *([] if tryboot else [d.expand("  U-Boot env  ${KLEX_BSP_UBOOT_ENV}")]),
        "",
        "  Partitions",
        "    %-16s config     16 MiB" % (part + "1"),
        *slots,
        "    %-16s data       rest       (created at the first boot)" % (part + "6"),
        "",
        "  Minimum disk size: %d MiB plus data" % ((16 + 2 * BOOT_SIZE // MIB) + 2 * limit // MIB + 8),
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

    write_info(d)

    bb.plain(report)
    failed = [t for s, t, x in results if s == "FAIL"]
    if failed:
        bb.fatal("klex-os: the image check failed: " + ", ".join(failed))
