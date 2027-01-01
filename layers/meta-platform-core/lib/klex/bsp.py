"""Rules for the board values, the kernel and the U-Boot configuration."""
import glob
import os
import re

# decimal, writable: the only variables that are read from the stored environment.
# bootargs is always set before it is used.
UBOOT_ENV_FLAGS = "rugix_bootpart:dw,rugix_boot_spare:dw,bootargs:sw"

RULES = {
    "KLEX_BSP_BOOT_FLOW": (r"uboot|rpi-tryboot", "supported: uboot, rpi-tryboot"),
    "KLEX_BSP_DISK": (r"[a-z]+[a-z0-9]*", "disk as named by Linux without /dev, e.g. mmcblk0 or vda"),
    "KLEX_BSP_UBOOT_DISK": (r"[a-z]+ \d+", "disk as named by U-Boot, e.g. mmc 0"),
    "KLEX_BSP_UBOOT_ENV": (r"/dev/\S+ 0x[0-9a-fA-F]+ 0x[0-9a-fA-F]+( 0x[0-9a-fA-F]+)?(; */dev/\S+ 0x[0-9a-fA-F]+ 0x[0-9a-fA-F]+( 0x[0-9a-fA-F]+)?)?",
                           "device, offset and size, e.g. /dev/mmcblk0 0x100000 0x20000"),
    "KLEX_BSP_CONSOLE": (r"tty\w+(,\d+\w*)?", "e.g. ttyS0,115200"),
    "KLEX_BSP_FIT_ADDR": (r"0x[0-9a-fA-F]+", "RAM address for the boot image"),
    "KLEX_BSP_KERNEL_ADDR": (r"0x[0-9a-fA-F]+", "RAM address of the kernel"),
    "KLEX_BSP_FDT": (r"firmware|[\w.+-]+\.dtb", "firmware or a .dtb file name"),
    "KLEX_BSP_WATCHDOG": (r"none|/dev/watchdog\d*", "/dev/watchdog0 or none"),
}


# Only for the boot flow uboot
UBOOT_RULES = ("KLEX_BSP_UBOOT_DISK", "KLEX_BSP_UBOOT_ENV", "KLEX_BSP_FIT_ADDR", "KLEX_BSP_KERNEL_ADDR", "KLEX_BSP_FDT")


def can_uboot(d):
    if not (d.getVar("UBOOT_MACHINE") or d.getVar("UBOOT_CONFIG")):
        return "the machine has no U-Boot configuration (UBOOT_MACHINE or UBOOT_CONFIG)"
    # What this U-Boot can do is checked by check_uboot() before it is compiled


def can_tryboot(d):
    import klex.tryboot
    if "rpi" not in (d.getVar("OVERRIDES") or "").split(":"):
        return "only the firmware of the Raspberry Pi has tryboot"
    if not (d.getVar("KLEX_BSP_BOOT_FILES") or "").strip():
        return "KLEX_BSP_BOOT_FILES is not set, the firmware needs at least the device tree"
    key = d.getVar("KLEX_BOOT_KEY") or ""
    if os.path.isfile(key) and not klex.tryboot.key_is_rsa2048(key):
        return "KLEX_BOOT_KEY must be an RSA key with 2048 bits, the firmware supports no other"


# Every boot flow checks whether the board is able to do it. The functions return
# the reason if it is not. A new boot flow is added here.
BOOT_FLOWS = {"uboot": can_uboot, "rpi-tryboot": can_tryboot}


def boot_command(d, template):
    """The boot script as one line for CONFIG_BOOTCOMMAND."""
    fit = d.getVar("KLEX_BSP_FIT_ADDR")
    # The initramfs is always taken from the signed image
    bootm = "bootm %s" % fit
    if d.getVar("KLEX_BSP_FDT") == "firmware":
        bootm = "bootm %s %s ${fdt_addr}" % (fit, fit)
    for key, value in {
        "INIT": d.getVar("KLEX_BSP_UBOOT_INIT"),
        "PART": d.getVar("KLEX_BSP_PART"),
        "DISK": d.getVar("KLEX_BSP_UBOOT_DISK"),
        "CONSOLE": d.getVar("KLEX_BSP_CONSOLE"),
        "ARGS": d.getVar("KLEX_BSP_KERNEL_ARGS"),
        "WATCHDOG": d.getVar("KLEX_BSP_UBOOT_WATCHDOG"),
        "FITADDR": fit,
        "BOOTM": bootm,
    }.items():
        template = template.replace("@@%s@@" % key, " ".join((value or "").split()))
    line = ""
    for part in (p.strip() for p in template.splitlines()):
        if part and not part.startswith("#"):
            line += part + (" " if part.endswith("then") or part == "else" else "; ")
    return line.strip()


def uboot_config(d, script):
    options = [
        "CONFIG_USE_BOOTCOMMAND=y",
        'CONFIG_BOOTCOMMAND="%s"' % script.replace("\\", "\\\\").replace('"', '\\"'),
        "CONFIG_FIT=y",
        "CONFIG_FIT_SIGNATURE=y",
        "CONFIG_CMD_BOOTM=y",
        "# CONFIG_LEGACY_IMAGE_FORMAT is not set",
        "CONFIG_ENV_WRITEABLE_LIST=y",
    ]
    if d.getVar("KLEX_BUILD_TYPE") == "prod":
        # No way to the prompt: no waiting for a key, and no Ctrl-C while the boot
        # script runs (only blocked together with AUTOBOOT_KEYED)
        options += ["CONFIG_BOOTDELAY=-2", "CONFIG_AUTOBOOT_KEYED=y", "# CONFIG_AUTOBOOT_KEYED_CTRLC is not set"]
    else:
        options += ["CONFIG_BOOTDELAY=2"]
    return "\n".join(options) + "\n"


def config_errors(d):
    errors = []
    flow = d.getVar("KLEX_BSP_BOOT_FLOW")
    for var, (pattern, hint) in RULES.items():
        if flow == "rpi-tryboot" and var in UBOOT_RULES:
            continue
        value = d.getVar(var) or ""
        if not value:
            errors.append("%s is not set (%s)" % (var, hint))
        elif not re.fullmatch(pattern, value):
            errors.append('%s = "%s" is invalid (%s)' % (var, value, hint))
    reason = BOOT_FLOWS[flow](d) if flow in BOOT_FLOWS else None
    if reason:
        errors.append('KLEX_BSP_BOOT_FLOW = "%s" is not possible on %s: %s' % (flow, d.getVar("MACHINE"), reason))
    if d.getVar("KLEX_BSP_WATCHDOG") == "none" and d.getVar("KLEX_BUILD_TYPE") == "prod":
        errors.append("KLEX_BSP_WATCHDOG = \"none\" is only allowed in dev builds, a frozen device would stay frozen")
    if flow == "uboot" and ";" not in (d.getVar("KLEX_BSP_UBOOT_ENV") or "") and d.getVar("KLEX_BUILD_TYPE") == "prod":
        errors.append("KLEX_BSP_UBOOT_ENV needs a second copy in prod builds, a power loss while saving "
                      "would reset the device to slot A")
    provision = d.getVar("KLEX_BSP_PROVISION") or ""
    if provision and not os.path.isfile(provision):
        errors.append('KLEX_BSP_PROVISION = "%s" does not exist' % provision)
    if not re.fullmatch(r"[1-9]\d*[MG]iB", d.getVar("KLEX_SYSTEM_SIZE") or ""):
        errors.append("KLEX_SYSTEM_SIZE must be a size like 512MiB or 1GiB")
    return errors


def serial_console(d):
    """KLEX_BSP_CONSOLE in the format of SERIAL_CONSOLES: ttyS0,115200n8 -> 115200;ttyS0"""
    tty, _, options = (d.getVar("KLEX_BSP_CONSOLE") or "").partition(",")
    speed = re.match(r"\d+", options)
    return "%s;%s" % (speed.group(0) if speed else "115200", tty)


def platform_commit(d):
    import oe.buildcfg
    path = d.getVar("KLEX_LAYERDIR")
    commit = oe.buildcfg.get_metadata_git_revision(path)
    return commit[:12] + ("-dirty" if oe.buildcfg.is_layer_modified(path) else "")


def parse_config(path):
    with open(path) as f:
        return dict(re.findall(r"^CONFIG_(\w+)=(.*)$", f.read(), re.M))


def uboot_watchdog(d, config):
    """How U-Boot starts the watchdog, None if it does not."""
    drivers = [o for o, v in config.items() if v == "y" and re.match(r"WDT_|\w+_WATCHDOG$", o)
               and o != "HW_WATCHDOG" and "SANDBOX" not in o]
    if drivers and all(config.get(o) == "y" for o in ("WDT", "WATCHDOG", "WATCHDOG_AUTOSTART")):
        return "driver " + ", ".join(drivers)
    return "commands of the board" if (d.getVar("KLEX_BSP_UBOOT_WATCHDOG") or "").strip() else None


def read_config(d):
    """Options of all .config files in ${B}, U-Boot can build several variants."""
    configs = {}
    for path in glob.glob(d.expand("${B}/.config")) + glob.glob(d.expand("${B}/*/.config")):
        configs[path] = parse_config(path)
    return configs


def fail(d, what, errors):
    import bb
    if not errors:
        return
    pn = d.getVar("PN")
    include = {"kernel": "recipes-kernel/linux/klex-kernel.inc", "U-Boot": "recipes-bsp/u-boot/klex-u-boot.inc"}[what]
    if d.getVar("KLEX_INCLUDED") == "1":
        hint = ("The options of klex-os are included, but something overrides them or the source does not know them. "
                "Add a .cfg file to %s in the BSP layer or remove what overrides them." % pn)
    else:
        hint = ("The recipe %s does not include the options of klex-os. Add this file to the BSP layer:\n"
                "      %s/%s_%%.bbappend\n"
                "  with this line:\n"
                "      require %s" % (pn, include.rsplit("/", 1)[0], pn, include))
    bb.fatal("klex-os: the %s configuration of %s is not suitable:\n  - %s\n\n  %s\n"
             % (what, d.getVar("MACHINE"), "\n  - ".join(errors), hint))


def check_kernel(d):
    import bb
    required = {
        "EXT4_FS": "system and data partition",
        "BLK_DEV_DM": "verified system",
        "DM_VERITY": "verified system",
        "CRYPTO_SHA256": "verified system",
        "BLK_DEV_INITRD": "verified system",
        "VFAT_FS": "config partition",
        "NLS_CODEPAGE_437": "config partition",
        "NLS_ISO8859_1": "config partition",
        "EFI_PARTITION": "GPT partition table",
        "DEVTMPFS": "device files",
        "TMPFS": "read-only rootfs",
        "CGROUPS": "systemd",
    }
    hardening = ["RANDOMIZE_BASE", "FORTIFY_SOURCE", "HARDENED_USERCOPY", "SLAB_FREELIST_RANDOM", "SLAB_FREELIST_HARDENED",
                 "INIT_ON_ALLOC_DEFAULT_ON", "SECURITY_YAMA", "STRICT_DEVMEM", "PANIC_ON_OOPS"]
    forbidden = []
    if d.getVar("KLEX_BUILD_TYPE") == "prod":
        hardening.append("LOCK_DOWN_KERNEL_FORCE_INTEGRITY")
        forbidden = ["DEVMEM", "KEXEC", "PROC_KCORE", "MAGIC_SYSRQ_SERIAL"]
        hardening.remove("STRICT_DEVMEM")
    required.update({o: "hardening" for o in hardening})
    required.update({o: "firewall" for o in ("NF_TABLES", "NF_TABLES_INET", "NF_CONNTRACK", "NFT_CT", "NFT_LIMIT")})
    if "docker" in (d.getVar("KLEX_APP_RUNTIMES") or "").split():
        required.update({o: "containers" for o in (
            "NAMESPACES", "PID_NS", "NET_NS", "MEMCG", "CGROUP_PIDS", "CFS_BANDWIDTH", "CPUSETS", "CGROUP_DEVICE", "CGROUP_BPF",
            "SECCOMP_FILTER", "POSIX_MQUEUE", "OVERLAY_FS", "VETH", "BRIDGE", "NF_NAT", "NFT_NAT", "NFT_MASQ")})
        # Would send the traffic inside of a container network through the firewall, which drops it
        forbidden = forbidden + ["BRIDGE_NETFILTER"]
    drivers = {"vd": "VIRTIO_BLK", "mmcblk": "MMC_BLOCK", "sd": "BLK_DEV_SD", "nvme": "BLK_DEV_NVME"}
    disk = d.getVar("KLEX_BSP_DISK")
    for prefix, option in drivers.items():
        if disk.startswith(prefix):
            required[option] = "system disk %s" % disk
    if d.getVar("KLEX_BSP_BOOT_FLOW") == "rpi-tryboot":
        required["BCM_VCIO"] = "Rugix tells the firmware to try the other slot"
    elif "/dev/mtd" in d.getVar("KLEX_BSP_UBOOT_ENV"):
        required["MTD"] = "U-Boot environment"
    if d.getVar("KLEX_BSP_WATCHDOG") != "none":
        required["WATCHDOG_CORE"] = "watchdog"

    configs = read_config(d)
    if not configs:
        bb.warn("klex-os: no kernel configuration found, cannot check it")
    for config in configs.values():
        # The initramfs has no modules
        fail(d, "kernel", ["CONFIG_%s=y is missing, needed for: %s%s"
                           % (o, why, " (is a module)" if config.get(o) == "m" else "")
                           for o, why in required.items() if config.get(o) != "y"])
        fail(d, "kernel", ["CONFIG_%s must be off" % o for o in forbidden if config.get(o)])
        drivers = [o for o, v in config.items() if v == "y" and o != "SOFT_WATCHDOG"
                   and re.search(r"(_WDT|_WATCHDOG)$", o)]
        if d.getVar("KLEX_BSP_WATCHDOG") != "none" and not drivers:
            fail(d, "kernel", ["no watchdog driver is built in (CONFIG_*_WDT=y or CONFIG_*_WATCHDOG=y)"])


def check_uboot(d):
    import bb
    required = {
        "FIT_SIGNATURE": "verify the boot image",
        "CMD_BOOTM": "start the kernel",
        "CMD_SAVEENV": "remember the slot",
        "ENV_WRITEABLE_LIST": "ignore changed boot commands in the environment",
        "CMD_FS_GENERIC": "load the boot image",
        "CMD_FAT": "load the boot image",
        "HUSH_PARSER": "conditions in the boot script",
    }
    if d.getVar("KLEX_BUILD_TYPE") == "prod":
        required["AUTOBOOT_KEYED"] = "block Ctrl-C while booting"
    envs = [e.split() for e in d.getVar("KLEX_BSP_UBOOT_ENV").split(";")]

    configs = read_config(d)
    if not configs:
        bb.warn("klex-os: no U-Boot configuration found, cannot check it")
    for config in configs.values():
        errors = ["CONFIG_%s=y is missing, needed to: %s" % (o, why)
                  for o, why in required.items() if config.get(o) != "y"]
        if config.get("LEGACY_IMAGE_FORMAT") == "y":
            errors.append("CONFIG_LEGACY_IMAGE_FORMAT must be off, these images have no signature")
        if "klex-os: booting slot" not in config.get("BOOTCOMMAND", ""):
            errors.append("CONFIG_BOOTCOMMAND is not the boot script of klex-os")
        if d.getVar("KLEX_BUILD_TYPE") == "prod" and config.get("BOOTDELAY") != "-2":
            errors.append("CONFIG_BOOTDELAY must be -2 in prod builds, else the boot can be interrupted")
        if not any(k.startswith("ENV_IS_IN_") and v == "y" for k, v in config.items()):
            errors.append("the environment is not stored anywhere (CONFIG_ENV_IS_IN_*), the slot would be forgotten")
        pairs = [("ENV_SIZE", config.get("ENV_SIZE"), envs[0][2]),
                 ("ENV_OFFSET/ENV_ADDR", config.get("ENV_OFFSET") or config.get("ENV_ADDR"), envs[0][1])]
        if len(envs) == 2:
            pairs += [("ENV_SIZE", config.get("ENV_SIZE"), envs[1][2]),
                      ("ENV_OFFSET_REDUND/ENV_ADDR_REDUND",
                       config.get("ENV_OFFSET_REDUND") or config.get("ENV_ADDR_REDUND"), envs[1][1])]
        for option, uboot, linux in pairs:
            if uboot and int(uboot, 0) != int(linux, 0):
                errors.append("CONFIG_%s is %s, but KLEX_BSP_UBOOT_ENV says %s. Linux and U-Boot would use "
                              "different environments" % (option, uboot, linux))
        redundant = "y" in (config.get("ENV_REDUNDANT"), config.get("SYS_REDUNDAND_ENVIRONMENT"))
        if redundant != (len(envs) == 2):
            errors.append("U-Boot uses %s, but KLEX_BSP_UBOOT_ENV has %d"
                          % ("a redundant environment (2 entries)" if redundant else "1 environment", len(envs)))
        fail(d, "U-Boot", errors)
