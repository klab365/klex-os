"""klex provision: loads an image onto a device.

klex controls the process, the board only implements the access to the device in
provision.py of its BSP layer, see board.py."""
import datetime
import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile

from . import board as boards
from . import secrets
from .ui import Abort, choose, color, confirm, ok, progress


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
        # The card reader of a MacBook is internal, but its media is removable
        safe = plist.get("WholeDisk") is True and (plist.get("Internal") is False or plist.get("RemovableMedia") is True)
    else:
        r = subprocess.run(["lsblk", "-dnro", "TYPE,RM,HOTPLUG", device], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        fields = r.stdout.split()
        safe = r.returncode == 0 and fields[:1] == ["disk"] and "1" in fields[1:]
    if not safe:
        raise Abort("%s is not a whole external disk, klex does not write to it" % device)


def provision(project, config, build_type=None, device=None, yes=False, secrets_dir=None, bootloader=False):
    project.setup()
    info = project.describe(config)
    path, image = select_image(project, info, build_type)
    if bootloader and secrets_dir:
        raise Abort("--secrets belong to the image, not to the bootloader. Load them one after the other.")
    if bootloader and not image.get("bootloader"):
        raise Abort("There is no bootloader for the board %s, or the image was built before. Build it again." % image["machine"])
    files = secrets.read(project, os.path.join(project.root, secrets_dir)) if secrets_dir else {}
    if files and not image.get("secrets"):
        raise Abort("This image has no space for secrets, build it again")
    script = os.path.join(path, "provision.py")
    if not os.path.exists(script):
        raise Abort("The board %s has no provision.py yet. Set KLEX_BSP_PROVISION in its BSP layer, "
                    "example: layers/meta-bsp-qemuarm64" % image["machine"])
    try:
        board = boards.load(script)(path, project.root)
    except boards.BoardError as e:
        raise Abort("provision.py of the board %s: %s" % (image["machine"], e))
    try:
        load_device(project, board, path, image, device, yes, files, bootloader)
    except boards.BoardError as e:
        raise Abort(str(e))


def load_device(project, board, path, image, device_id, yes, files, bootloader=False):
    devices = {d.id: d for d in board.find()}
    if not devices:
        raise Abort("No device found. Is it connected and ready to be loaded?")
    if device_id:
        if device_id not in devices:
            raise Abort("%s was not found, available:\n%s" % (device_id, listing(devices)))
    else:
        if yes and len(devices) > 1:
            raise Abort("Several devices found, --yes needs --device:\n%s" % listing(devices))
        device_id = choose("Which device?", [(d.id, "%s  %s" % (d.description, d.id)) for d in devices.values()], "--device")
    device = devices[device_id]
    check_disk(device.id)

    print("\n  Board    %s\n  Image    %s %s, %s, %s\n  Device   %s  %s\n" % (
        image["machine"], image["product_name"], image["version"],
        image["build_type"] if image["build_type"] == "prod" else color("33", "dev: open for development, not for customers"),
        age(image["built"]), device.description, device.id))
    if bootloader:
        print("  Bootloader only: afterwards, the board only starts images signed with %s.\n" % (
            color("33", "the public dev key") if image["bootloader"]["public_dev_key"] else "the boot key of this product"))
    if files:
        print("  Secrets  %s\n" % ", ".join(files))
    if not yes and not confirm("Everything on %s will be deleted. Continue?" % device.id):
        raise Abort("Cancelled.")

    wic = os.path.join(path, "bootloader.img" if bootloader else "image.wic")
    checksum = image["bootloader"]["sha256"] if bootloader else image["sha256"]
    if sha256(wic) != checksum:
        raise Abort("%s is damaged, build it again" % os.path.relpath(wic, project.root))
    result = "failed"
    tmp = None
    try:
        if files:
            # The board writes and compares a copy that contains the secrets
            tmp = tempfile.mkdtemp(prefix=".secrets-", dir=os.path.join(project.root, "build"))
            wic = shutil.copyfile(wic, os.path.join(tmp, "image.wic"))
            secrets.add(wic, image["secrets"], files)
            checksum = sha256(wic)
        board.write(device, wic)
        ok("written")
        size = os.path.getsize(wic)
        content = board.read(device, size)
        if content is None:
            result = "written"
            print("%s the board cannot read back, the content was not compared" % color("33", "!!"))
        else:
            h, count = hashlib.sha256(), 0
            for block in content:
                h.update(block)
                count += len(block)
                progress("checking", count, size)
            if count != size or h.hexdigest() != checksum:
                raise Abort("The content of %s is not the image. Do not use this device." % device.id)
            result = "verified"
            ok("read back and compared")
    finally:
        if tmp:
            shutil.rmtree(tmp)
        log = {"time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "device": device.id, "result": result,
               "content": "bootloader" if bootloader else "image",
               "secrets": list(files),
               **{k: image[k] for k in ("product_id", "version", "machine", "build_type", "klex_os_commit")}, "sha256": checksum}
        with open(os.path.join(project.root, "build", "provision-log.jsonl"), "a") as f:
            f.write(json.dumps(log) + "\n")
    if bootloader and board.bootloader_steps:
        print("\nNow on the board:")
        for number, step in enumerate(board.bootloader_steps, 1):
            print("  %d. %s" % (number, step))


def listing(devices):
    return "\n".join("  %s  %s" % (d.id, d.description) for d in devices.values())


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()
