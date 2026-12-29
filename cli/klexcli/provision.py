"""klex provision: loads an image onto a device.

klex controls the process, the board only implements the access to the device in
provision.sh of its BSP layer:

  provision.sh find                 prints the devices, one per line: <id><tab><description>
  provision.sh write <id> <image>   writes the image to the device
  provision.sh read <id> <bytes>    prints the first bytes of the device to compare
                                    them, exit code 3 if the board cannot do it

The script runs in the directory of the image, which also contains the files of
KLEX_BSP_PROVISION_FILES. KLEX_PROJECT is the directory of the project."""
import datetime
import hashlib
import json
import os
import plistlib
import subprocess
import sys

from .ui import Abort, choose, color, confirm, ok


def images(project):
    result = []
    if os.path.isdir(project.images_dir):
        for name in sorted(os.listdir(project.images_dir)):
            path = os.path.join(project.images_dir, name, "image.json")
            if not name.startswith(".") and os.path.exists(path):
                with open(path) as f:
                    result.append((os.path.dirname(path), json.load(f)))
    return sorted(result, key=lambda i: i[1]["built"], reverse=True)


def age(built):
    seconds = max(0, (datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(built)).total_seconds())
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        n = int(seconds // size)
        if n:
            return "built %d %s%s ago" % (n, unit, "s" if n > 1 else "")
    return "built just now"


def select_image(project, info, build_type):
    found = [i for i in images(project) if all(i[1][k] == info[k] for k in ("product_id", "machine"))
             and build_type in (None, i[1]["build_type"])]
    if not found:
        raise Abort("No %simage of %s for %s. Build it first: klex build" % (build_type + " " if build_type else "",
                                                                             info["product_id"], info["machine"]))
    if build_type:
        return found[0]
    path = choose("Which image?", [(p, "%-4s %-10s %s" % (i["build_type"], i["version"], age(i["built"]))) for p, i in found],
                  "--image dev or --image prod")
    return next(i for i in found if i[0] == path)


def check_disk(device, plist=None):
    """Never overwrite an internal disk, whatever the script of the board says."""
    if not device.startswith("/dev/"):
        return
    if sys.platform == "darwin":
        if plist is None:
            r = subprocess.run(["diskutil", "info", "-plist", device], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            if r.returncode:
                raise Abort("%s is not a disk" % device)
            plist = plistlib.loads(r.stdout)
        safe = plist.get("WholeDisk") is True and plist.get("Internal") is False
    else:
        r = subprocess.run(["lsblk", "-dnro", "TYPE,RM,HOTPLUG", device], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        fields = r.stdout.split()
        safe = r.returncode == 0 and fields[:1] == ["disk"] and "1" in fields[1:]
    if not safe:
        raise Abort("%s is not a whole external disk, klex does not write to it" % device)


def provision(project, config, build_type=None, device=None, yes=False):
    project.setup()
    info = project.describe(config)
    path, image = select_image(project, info, build_type)
    script = os.path.join(path, "provision.sh")
    if not os.path.exists(script):
        raise Abort("The board %s has no provision.sh yet. Set KLEX_BSP_PROVISION in its BSP layer, "
                    "example: layers/meta-bsp-qemuarm64" % image["machine"])
    env = {**project.env, "KLEX_PROJECT": project.root}

    def board(*args, **kwargs):
        return subprocess.run(["bash", script, *args], cwd=path, env=env, **kwargs)

    r = board("find", stdout=subprocess.PIPE, text=True)
    if r.returncode:
        raise Abort("The board could not look for devices.")
    devices = [tuple((line + "\t").split("\t")[:2]) for line in r.stdout.splitlines() if line.strip()]
    if not devices:
        raise Abort("No device found. Is it connected and ready to be loaded?")
    if device:
        if device not in [d for d, _ in devices]:
            raise Abort("%s was not found, available:\n%s" % (device, "\n".join("  %s  %s" % d for d in devices)))
    else:
        if yes and len(devices) > 1:
            raise Abort("Several devices found, --yes needs --device:\n%s" % "\n".join("  %s  %s" % d for d in devices))
        device = choose("Which device?", [(d, "%s  %s" % (text, d)) for d, text in devices], "--device")
    check_disk(device)

    print("\n  Board    %s\n  Image    %s %s, %s, %s\n  Device   %s  %s\n" % (
        image["machine"], image["product_name"], image["version"],
        image["build_type"] if image["build_type"] == "prod" else color("33", "dev: open for development, not for customers"),
        age(image["built"]), dict(devices)[device], device))
    if not yes and not confirm("Everything on %s will be deleted. Continue?" % device):
        raise Abort("Cancelled.")

    wic = os.path.join(path, "image.wic")
    if sha256(wic) != image["sha256"]:
        raise Abort("%s is damaged, build it again" % os.path.relpath(wic, project.root))
    result = "failed"
    try:
        if board("write", device, wic).returncode:
            raise Abort("Writing to %s failed." % device)
        ok("written")
        size = os.path.getsize(wic)
        h, count = hashlib.sha256(), 0
        with subprocess.Popen(["bash", script, "read", device, str(size)], cwd=path, env=env, stdout=subprocess.PIPE) as p:
            for block in iter(lambda: p.stdout.read(1024 * 1024), b""):
                h.update(block)
                count += len(block)
        code = p.returncode
        if code == 3:
            result = "written"
            print("%s the board cannot read back, the content was not compared" % color("33", "!!"))
        elif code or count != size or h.hexdigest() != image["sha256"]:
            raise Abort("The content of %s is not the image. Do not use this device." % device)
        else:
            result = "verified"
            ok("read back and compared")
    finally:
        log = {"time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "device": device, "result": result,
               **{k: image[k] for k in ("product_id", "version", "machine", "build_type", "sha256", "klex_os_commit")}}
        with open(os.path.join(project.root, "build", "provision-log.jsonl"), "a") as f:
            f.write(json.dumps(log) + "\n")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()
