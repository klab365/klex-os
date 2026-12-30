"""klex logs: shows or saves the journal of a device, over SSH."""
import datetime
import os
import re
import shlex
import subprocess
import tempfile

from .ui import Abort, ok

# Runs on the device. The result is a tar on stdout, the journal in it is compressed.
# A part that fails is noted in its file, the rest is still useful.
SAVE = """
set -u
umask 077
dir=$(mktemp -d) || exit 1
trap 'rm -rf "$dir"' EXIT
cd "$dir" || exit 1
%s 2>journal-errors.txt | gzip > journal.txt.gz
cat /etc/os-release > os-release.txt 2>&1
rugix-ctrl system info > slots.json 2>&1
systemctl --no-pager --failed > failed-units.txt 2>&1
systemctl --no-pager list-units --all > units.txt 2>&1
{ uptime; free; df -h; journalctl --disk-usage; } > resources.txt 2>&1
dmesg > kernel.txt 2>&1
tar -cf - *
"""


def ssh_command(args, remote):
    if args.host.startswith("-"):
        raise Abort("%s is not a name or address" % args.host)
    command = ["ssh"]
    if args.port:
        command += ["-p", str(args.port)]
    if args.identity:
        command += ["-i", args.identity]
    for option in args.ssh_option:
        command += ["-o", option]
    return command + ["--", args.host if "@" in args.host else "root@" + args.host, remote]


def journal_command(args):
    command = ["journalctl", "--no-pager", "--output=short-iso"]
    command += ["--unit=" + unit for unit in args.unit]
    if args.boot is not None:
        command.append("--boot=" + args.boot)
    if args.since:
        command.append("--since=" + args.since)
    if args.lines is not None:
        command.append("--lines=%d" % args.lines)
    if args.follow:
        command.append("--follow")
    # The shell on the device gets one text
    return shlex.join(command)


def run(command, project, **kwargs):
    try:
        r = subprocess.run(command, env=project.env, **kwargs)
    except FileNotFoundError:
        raise Abort("ssh is missing")
    if r.returncode == 255:
        raise Abort("No SSH connection to the device. It needs the private key that belongs to KLEX_PUB_KEY.")
    return r.returncode


def logs(project, args):
    if args.save:
        if args.follow:
            raise Abort("--save and --follow do not work together")
        return save(project, args)
    try:
        return run(ssh_command(args, journal_command(args)), project)
    except KeyboardInterrupt:
        if args.follow:
            return 0
        raise


def save(project, args):
    directory = os.path.join(project.root, "build", "logs")
    os.makedirs(directory, exist_ok=True)
    name = "%s-%s.tar" % (re.sub(r"[^\w.-]", "-", args.host.split("@")[-1]), datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    path = os.path.join(directory, name)
    fd, tmp = tempfile.mkstemp(prefix=".new-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as f:
            code = run(ssh_command(args, SAVE % journal_command(args)), project, stdout=f)
        if code or not os.path.getsize(tmp):
            raise Abort("The device could not collect its logs.")
        os.rename(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    ok("logs: %s" % os.path.relpath(path, project.root))
    print("They can contain confidential data, check them before you share them.")
    return 0
