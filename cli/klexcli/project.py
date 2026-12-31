"""The project klex runs in: its kas files, settings and volumes."""
import contextlib
import glob
import json
import os
import re
import shutil
import subprocess

from .ui import Abort, choose

KAS_IMAGE = "ghcr.io/siemens/kas/kas:5.2"  # keep in sync with kas-container in mise.toml


def read_env(path):
    """KEY=value lines of a .env file, quotes are removed."""
    values = {}
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                m = re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(.*?)\s*$", line)
                if m:
                    value = m[2]
                    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                        value = value[1:-1]
                    values[m[1]] = value
    return values


# Private keys, for CI. See keys.py
SECRETS = ("KLEX_BOOT_PRIVATE_KEY", "KLEX_UPDATE_PRIVATE_KEY")


class Project:
    def __init__(self, root=None):
        self.root = os.path.realpath(root or os.getcwd())
        self.env = {**read_env(os.path.join(self.root, ".env")), **os.environ}
        # No program that klex starts gets the private keys
        self.secrets = {name: self.env.pop(name) for name in SECRETS if self.env.get(name)}
        for name in SECRETS:
            self.env.pop(name, None)
            os.environ.pop(name, None)
        name = re.sub(r"[^a-zA-Z0-9_.-]", "-", os.path.basename(self.root))
        # The caches are shared by all products, the work volume is per project
        self.downloads = self.env.get("KLEX_VOL_DOWNLOADS", "klex-os-downloads")
        self.sstate = self.env.get("KLEX_VOL_SSTATE", "klex-os-sstate")
        self.work = self.env.get("KLEX_VOL_WORK", name + "-work")
        self.image = self.env.get("KAS_CONTAINER_IMAGE", KAS_IMAGE)
        self.container = "klex-%d" % os.getpid()
        self.images_dir = os.path.join(self.root, "build", "images")

    # --- container ------------------------------------------------------------
    def setup(self):
        for tool in ("podman", "kas-container"):
            if not shutil.which(tool):
                raise Abort("%s is missing. Install it with mise (kas-container) or your package manager (podman)." % tool)
        if subprocess.run(["podman", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            raise Abort("podman is not reachable (macOS: podman machine start)")
        if subprocess.run(["podman", "image", "exists", self.image]).returncode:
            subprocess.run(["podman", "pull", self.image], check=True)
        for volume in (self.downloads, self.sstate, self.work):
            if subprocess.run(["podman", "volume", "exists", volume]).returncode:
                subprocess.run(["podman", "volume", "create", volume], check=True, stdout=subprocess.DEVNULL)
                # With the user mapping of kas-container. "volume create --uid" uses another
                # one if podman runs without root, the build could not write then. The file
                # is needed because podman resets the owner as long as a volume is empty.
                r = subprocess.run(["podman", "run", "--rm", "--userns=keep-id", "--user", "root", "-v", volume + ":/volume",
                                    "--security-opt", "label=disable", "--entrypoint", "sh", self.image, "-c",
                                    'touch /volume/.klex && chown "$1" /volume /volume/.klex', "sh",
                                    "%d:%d" % (os.getuid(), os.getgid())])
                if r.returncode:
                    subprocess.run(["podman", "volume", "rm", volume], stdout=subprocess.DEVNULL)
                    raise Abort("Cannot prepare the volume %s" % volume)

    @staticmethod
    def resolve(name, value):
        """The value itself or what a 1Password reference (op://...) points to."""
        if not value.startswith("op://"):
            return value
        if not shutil.which("op"):
            raise Abort('%s is a 1Password reference, but the CLI "op" is missing (brew install 1password-cli)' % name)
        r = subprocess.run(["op", "read", value], stdout=subprocess.PIPE, text=True)
        if r.returncode:
            raise Abort("1Password could not read %s" % name)
        return r.stdout.strip()

    def pub_key(self):
        return self.resolve("KLEX_PUB_KEY", self.env.get("KLEX_PUB_KEY", ""))

    def kas_command(self, args, extra=()):
        """kas-container only takes host directories for the caches, the volumes replace them.
        It appends the runtime args last, so -e KAS_WORK_DIR overrides its default."""
        env = {k: v for k, v in self.env.items() if k not in ("DL_DIR", "SSTATE_DIR", "KAS_WORK_DIR", "KAS_BUILD_DIR")}
        env.update(KLEX_PUB_KEY=self.pub_key(), KAS_CONTAINER_ENGINE="podman", KAS_CONTAINER_IMAGE=self.image)
        url = self.resolve("KLEX_TELEMETRY_URL", env.pop("KLEX_TELEMETRY_URL", ""))
        if url:
            env["KLEX_TELEMETRY_URL"] = url
            extra = ("-e", "KLEX_TELEMETRY_URL", *extra)
        runtime = ["--name", self.container, "--pids-limit", "-1", "-e", "KLEX_PUB_KEY", "-e", "KAS_WORK_DIR=/yocto",
                   "-e", "DL_DIR=/cache/downloads", "-e", "SSTATE_DIR=/cache/sstate",
                   "-v", self.work + ":/yocto", "-v", self.downloads + ":/cache/downloads", "-v", self.sstate + ":/cache/sstate", *extra]
        return ["kas-container", "--runtime-args", " ".join(runtime), *args], env

    @contextlib.contextmanager
    def stop_on_abort(self):
        """The container would continue to run if klex is cancelled."""
        try:
            yield
        except BaseException:
            subprocess.run(["podman", "stop", "--ignore", "-t", "10", self.container],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            raise

    def in_work(self, command, **kwargs):
        """Runs a command with the work volume at /yocto, read-only."""
        return subprocess.run(["podman", "run", "--rm", "--user", "root", "--security-opt", "label=disable", "-v", self.work + ":/yocto:ro",
                               "--entrypoint", command[0], self.image, *command[1:]], **kwargs)

    # --- kas files ------------------------------------------------------------
    def configs(self):
        """kas files that build a product: they set KLEX_PRODUCT_ID or include one that does."""
        def text(path):
            with open(path, errors="replace") as f:
                return f.read()
        found = []
        for pattern in ("*.yml", "examples/*/*.yml"):
            for path in sorted(glob.glob(os.path.join(self.root, pattern))):
                content = text(path)
                siblings = [s for s in glob.glob(os.path.dirname(path) + "/*.yml")
                            if s != path and re.search(r"[\s/]%s\s*$" % re.escape(os.path.basename(s)), content, re.M)]
                if re.match(r"(\s*#.*\n|\s*\n)*header:", content) and any(
                        "KLEX_PRODUCT_ID" in t for t in [content, *map(text, siblings)]):
                    found.append(os.path.relpath(path, self.root))
        return found

    def config(self, given):
        if given:
            for part in given.split(":"):
                if not os.path.exists(os.path.join(self.root, part)):
                    raise Abort("%s does not exist" % part)
            return given
        configs = self.configs()
        if not configs:
            raise Abort("No kas file with KLEX_PRODUCT_ID here. Run klex in the directory of a product.")
        return choose("Which product?", [(c, c) for c in configs], "one of these files as argument")

    def describe(self, config):
        """Machine, product and build type of a kas file with all its includes."""
        command, env = self.kas_command(["dump", "--format", "json", config])
        r = subprocess.run(command, env=env, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if r.returncode:
            raise Abort("Cannot read %s:\n%s" % (config, r.stderr.strip()[-2000:]))
        data = json.loads(r.stdout[r.stdout.index("{"):])
        # In the order of kas: the last assignment wins
        conf = "\n".join(v for _, v in sorted((data.get("local_conf_header") or {}).items()))

        def value(name, default=""):
            found = re.findall(r'^\s*%s(?::forcevariable)?\s*=\s*"([^"]*)"' % name, conf, re.M)
            return found[-1] if found else default
        return {"machine": data.get("machine", ""), "product_id": value("KLEX_PRODUCT_ID"),
                "product_name": value("KLEX_PRODUCT_NAME"), "version": value("KLEX_PRODUCT_VERSION"),
                "build_type": value("KLEX_BUILD_TYPE", "prod"),
                "boot_flow": value("KLEX_BSP_BOOT_FLOW"),
                "custom_keys": bool(value("KLEX_BOOT_KEY") or value("KLEX_UPDATE_CERT"))}
