"""Secrets of one device for klex provision --secrets: tokens, passwords, certificates.

They are written behind the file system of the config partition, the build tells the
place in image.json. At the first start, klex-secrets moves them to /data/klex/secrets
and overwrites the place. Format: a header of 512 bytes, "klex-secrets 1 <size> <sha256>",
then a tar file."""
import hashlib
import io
import os
import re
import subprocess
import tarfile

from .ui import Abort

HEADER = 512


def read(project, directory):
    """{name: content} of the files in a directory. Never shows a content."""
    if not os.path.isdir(directory):
        raise Abort("%s is not a directory. It contains one file per secret, e.g. telemetry-token" % directory)
    r = subprocess.run(["git", "-C", directory, "ls-files", "-z", "."], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    committed = r.stdout.split("\0") if r.returncode == 0 else []
    result = {}
    for name in sorted(os.listdir(directory)):
        path = os.path.join(directory, name)
        if name.startswith("."):
            continue
        if not os.path.isfile(path) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name):
            raise Abort("%s cannot be a secret, only files with letters, digits and ._- in the name" % path)
        with open(path, "rb") as f:
            content = f.read()
        if content.startswith(b"op://"):
            content = project.resolve(name, content.decode(errors="replace").strip()).encode()
        elif name in committed:
            raise Abort("%s is in git. Remove it there and replace the secret, or only store a 1Password reference (op://...)" % path)
        if not content.strip():
            raise Abort("%s is empty" % path)
        result[name] = content
    if not result:
        raise Abort("%s contains no secrets" % directory)
    return result


def pack(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(content), 0o600
            tar.addfile(info, io.BytesIO(content))
    data = out.getvalue()
    return ("klex-secrets 1 %d %s\n" % (len(data), hashlib.sha256(data).hexdigest())).encode().ljust(HEADER, b"\0") + data


def add(image, place, files):
    """Writes the secrets into an image. place is "secrets" of image.json."""
    data = pack(files)
    if len(data) > place["size"]:
        raise Abort("The secrets are too large, %d of %d KB" % (len(data) // 1024, place["size"] // 1024))
    with open(image, "r+b") as f:
        f.seek(place["offset"])
        if f.read(place["size"]).strip(b"\0"):
            raise Abort("The place for the secrets in the image is not empty")
        f.seek(place["offset"])
        f.write(data)
