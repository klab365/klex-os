"""klex release: a prod build with a signed update, ready for customers."""
import json
import os
import shutil
import subprocess

from . import build
from .keys import Keys, warn_expiry
from .provision import sha256
from .ui import Abort, confirm, ok


def uncommitted(project):
    r = subprocess.run(["git", "status", "--porcelain"], cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    return None if r.returncode else r.stdout.rstrip()


def release(project, config, allow_dirty=False, verbose=False):
    project.setup()
    info = project.describe(config)
    if info["build_type"] != "prod":
        raise Abort("%s is a dev build. Releases need the kas file without the dev flavour." % config)
    target = os.path.join(project.root, "build", "releases", "%s-%s-%s" % (info["product_id"], info["version"], info["machine"]))
    if os.path.exists(target):
        raise Abort("%s %s was already released: %s\nIncrease KLEX_PRODUCT_VERSION. Devices with this version may already exist."
                    % (info["product_id"], info["version"], os.path.relpath(target, project.root)))
    if info["custom_keys"]:
        raise Abort("%s sets KLEX_BOOT_KEY or KLEX_UPDATE_CERT itself. Remove them, klex release uses the keys of klex keys." % config)

    keys = Keys(project, config, info["product_id"], info["product_name"], info.get("boot_flow", ""))
    days = keys.ensure()
    warn_expiry(days)
    if days < 0:
        raise Abort("Devices would reject the update.")

    changes = uncommitted(project)
    if changes and not allow_dirty:
        print("There are uncommitted changes, nobody could reproduce this release:\n%s" % changes)
        if not confirm("Release anyway?", "--allow-dirty"):
            raise Abort("Cancelled.")

    images = build.build(project, config, verbose)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if len(images) != 1:
        raise Abort("A release needs exactly one image, the build made %d" % len(images))
    keys.sign(images[0])
    ok("update signed and verified")

    tmp = target + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        # The tool for signing and the unsigned update are not for customers
        shutil.copytree(images[0], tmp, ignore=shutil.ignore_patterns("update.unsigned.*", "rugix-bundler"))
        commit = subprocess.run(["git", "describe", "--always", "--dirty", "--abbrev=12"], cwd=project.root, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True).stdout.strip()
        with open(os.path.join(tmp, "image.json")) as f:
            content = {**json.load(f), "product_commit": commit}
        with open(os.path.join(tmp, "image.json"), "w") as f:
            json.dump(content, f, indent=2)
        with open(os.path.join(tmp, "SHA256SUMS"), "w") as f:
            for name in sorted(os.listdir(tmp)):
                if name != "SHA256SUMS":
                    f.write("%s  %s\n" % (sha256(os.path.join(tmp, name)), name))
        os.rename(tmp, target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ok("release: %s" % os.path.relpath(target, project.root))
    print("\n  image.wic      for new devices: klex provision --image prod\n  update.rugixb  for devices in the field\n\n"
          "Keep this directory. To mark the source: git tag %s-v%s" % (info["product_id"], info["version"]))
