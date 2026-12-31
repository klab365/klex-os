import argparse
import signal
import subprocess
import sys

from . import build, keys, logs, provision, release
from .project import Project
from .ui import Abort, ask, choose, interactive


def parser():
    p = argparse.ArgumentParser(prog="klex", description="Build klex-os products and load them onto devices. "
                                                         "Without arguments, klex asks what to do.")
    sub = p.add_subparsers(dest="command", metavar="command")
    c = sub.add_parser("build", help="build the images, result in build/images")
    c.add_argument("config", nargs="?", help="kas file of the product, asks if there are several")
    c.add_argument("-v", "--verbose", action="store_true", help="show the complete output")
    c = sub.add_parser("release", help="prod build with signed update, result in build/releases")
    c.add_argument("config", nargs="?", help="kas file of the product, asks if there are several")
    c.add_argument("--allow-dirty", action="store_true", help="do not ask if there are uncommitted changes")
    c.add_argument("-v", "--verbose", action="store_true", help="show the complete output")
    c = sub.add_parser("keys", help="create the keys of a product or check them")
    c.add_argument("config", nargs="?", help="kas file of the product, asks if there are several")
    c.add_argument("--renew", action="store_true", help="new certificate for signing updates, devices accept it")
    c = sub.add_parser("provision", help="load an image onto a device")
    c.add_argument("config", nargs="?", help="kas file of the product, asks if there are several")
    c.add_argument("--image", choices=("dev", "prod"), help="which build")
    c.add_argument("--device", help="which device, if there are several")
    c.add_argument("--secrets", metavar="DIR", help="secrets of this device, one file each, stored in /data/klex/secrets")
    c.add_argument("--bootloader", action="store_true", help="instead of the image: a card that writes the bootloader with the "
                                                             "boot key into the board, needed once per device")
    c.add_argument("--yes", action="store_true", help="do not ask before everything on the device is deleted")
    c = sub.add_parser("logs", help="show or save the logs of a device, over SSH")
    c.add_argument("host", nargs="?", help="name or address of the device, asks if it is missing")
    c.add_argument("-f", "--follow", action="store_true", help="wait for new messages")
    c.add_argument("-u", "--unit", action="append", default=[], help="only this service, can be used several times")
    c.add_argument("-b", "--boot", nargs="?", const="0", help="only this start: 0 is the current one, -1 the one before")
    c.add_argument("--since", help='e.g. "1 hour ago" or "2026-01-31 12:00"')
    c.add_argument("-n", "--lines", type=int, help="only the last lines")
    c.add_argument("--save", action="store_true", help="save the logs and the state of the device in build/logs")
    c.add_argument("-p", "--port", type=int, help="SSH port")
    c.add_argument("-i", "--identity", help="private SSH key")
    c.add_argument("-o", "--ssh-option", action="append", default=[], help="option of ssh, e.g. ConnectTimeout=5")
    sub.add_parser("kas", help="run kas-container with the volumes of the project")
    return p


def main(argv=None):
    p = parser()
    argv = sys.argv[1:] if argv is None else argv
    # Everything after "kas" belongs to kas-container, also options
    args = argparse.Namespace(command="kas", args=argv[1:]) if argv[:1] == ["kas"] else p.parse_args(argv)
    # Cleans up (temporary keys) also if CI cancels the job
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        project = Project()
        if not args.command:
            if not interactive():
                p.print_help()
                return 2
            args = p.parse_args([choose("What do you want to do?", [("build", "Build"), ("provision", "Load a device"),
                                       ("release", "Make a release"), ("keys", "Create or check keys"),
                                       ("logs", "Show the logs of a device")], "a command")])
        if args.command == "build":
            build.build(project, project.config(args.config), args.verbose)
        elif args.command == "release":
            release.release(project, project.config(args.config), args.allow_dirty, args.verbose)
        elif args.command == "keys":
            keys.show(project, project.config(args.config), args.renew)
        elif args.command == "provision":
            provision.provision(project, project.config(args.config), args.image, args.device, args.yes, args.secrets, args.bootloader)
        elif args.command == "logs":
            args.host = args.host or ask("Name or address of the device:", "the host as argument")
            return logs.logs(project, args)
        elif args.command == "kas":
            project.setup()
            command, env = project.kas_command(args.args)
            with project.stop_on_abort():
                return subprocess.run(command, env=env, cwd=project.root).returncode
    except Abort as e:
        print("klex: %s" % e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nklex: Cancelled.", file=sys.stderr)
        return 130
    return 0
