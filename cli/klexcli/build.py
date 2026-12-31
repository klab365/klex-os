"""klex build: runs kas and puts the finished images into build/images."""
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

from .keys import Keys
from .ui import Abort, color, ok


def _strip(line):
    return re.sub(r"^\S+ \S+ - (INFO|ERROR|WARNING) +- ", "", line.rstrip("\n"))


def run_kas(project, config, verbose, extra=()):
    with project.stop_on_abort():
        _run_kas(project, config, verbose, extra)


def _run_kas(project, config, verbose, extra):
    command, env = project.kas_command(["build", config], extra)
    if verbose or not sys.stdout.isatty():
        if subprocess.run(command, env=env, cwd=project.root).returncode:
            raise Abort("The build of %s failed." % config)
        return
    log = os.path.join(project.root, "build", "build.log")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    errors = []
    p = subprocess.Popen(command, env=env, cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, errors="replace")
    report = False
    with open(log, "w") as f:
        for line in p.stdout:
            f.write(line)
            text = _strip(line)
            task = re.search(r"Running (?:noexec |setscene )?task (\d+) of (\d+)", text)
            if task:
                print("\r\033[K  task %s of %s" % task.groups(), end="", flush=True)
            elif "klex-os board report" in text:
                report = True
                print("\r\033[K", end="")
            if report:
                print(text)
                report = not text.strip().startswith("Still to test")
            elif re.match(r"ERROR:|  - ", text) and len(errors) < 40:
                errors.append(text)
    print("\r\033[K", end="", flush=True)
    if p.wait():
        raise Abort("The build of %s failed:\n%s\n\nFull log: %s" % (config, "\n".join(errors), os.path.relpath(log, project.root)))


def image_name(info):
    return "%s-%s-%s-%s" % (info["product_id"], info["version"], info["machine"], info["build_type"])


def export(project, wanted):
    """Copies the images of this product out of the volume. In the build directory,
    dev and prod builds replace each other."""
    deploy = "/yocto/build/tmp/deploy/images/%s" % wanted["machine"]
    r = project.in_work(["sh", "-c", 'cd "$1" && for f in *.klex.json; do [ -L "$f" ] && cat "$f" && echo; done; true',
                         "sh", deploy], stdout=subprocess.PIPE, text=True)
    infos = [json.loads(line) for line in r.stdout.splitlines() if line.strip()]
    infos = [i for i in infos if all(i[k] == wanted[k] for k in ("product_id", "machine", "build_type"))]
    if not infos:
        raise Abort("The build did not produce an image. Images have to use \"inherit klex-image\".")
    result = []
    for info in infos:
        target = os.path.join(project.images_dir, image_name(info))
        os.makedirs(project.images_dir, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix=".new-", dir=project.images_dir)
        try:
            p = subprocess.Popen(["podman", "run", "--rm", "--user", "root", "--security-opt", "label=disable", "-v", project.work + ":/yocto:ro",
                                  "--entrypoint", "tar", project.image, "-C", deploy, "-chf", "-", *info["files"].values()],
                                 stdout=subprocess.PIPE)
            with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
                names = {v: k for k, v in info["files"].items()}
                for member in tar:
                    # Only the expected files, under our own names
                    if member.isfile() and member.name in names:
                        with open(os.path.join(tmp, names[member.name]), "wb") as out:
                            shutil.copyfileobj(tar.extractfile(member), out, 1024 * 1024)
            if p.wait() or not all(os.path.exists(os.path.join(tmp, name)) for name in info["files"]):
                raise Abort("Could not copy the image out of the volume %s" % project.work)
            with open(os.path.join(tmp, "image.json"), "w") as f:
                json.dump(info, f, indent=2)
            shutil.rmtree(target, ignore_errors=True)
            os.chmod(tmp, 0o755)
            os.rename(tmp, target)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        result.append(target)
    return result


def build(project, config, verbose=False):
    project.setup()
    info = project.describe(config)
    print("%s %s, board %s, %s" % (color("1", info["product_name"] or config), info["version"], info["machine"], info["build_type"]))
    extra = ()
    if info["build_type"] == "prod" and not info["custom_keys"]:
        keys = Keys(project, config, info["product_id"], info["product_name"], info.get("boot_flow", ""))
        # Signing the update is done by klex release
        keys.ensure(needed=("boot.pem",))
        extra = keys.build_args()
    run_kas(project, config, verbose, extra)
    images = export(project, info)
    for path in images:
        ok("image: %s" % os.path.relpath(path, project.root))
    return images
