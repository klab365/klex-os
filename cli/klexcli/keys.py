"""klex keys: the keys of a product.

Private, outside of the repo in KLEX_KEYS_DIR (default ~/.klex/keys)/<product id>:
  boot.pem           signs the boot image. U-Boot contains the public part and is not
                     replaced by updates. If it is lost, devices cannot be updated.
  update-ca.key      signs the certificate of the signer
  update-signer.key  signs updates

Public, in the directory keys next to the kas file, belongs into git:
  boot.pub, update-ca.crt, update-signer.crt
With them, klex notices missing or wrong private keys and never creates new ones by
mistake."""
import datetime
import io
import os
import re
import shutil
import subprocess
import tarfile
import tempfile

from .ui import Abort, color, confirm, ok

PRIVATE = ("boot.pem", "update-ca.key", "update-signer.key")
PUBLIC = ("boot.pub", "update-ca.crt", "update-signer.crt")
CA_DAYS = 365 * 30
SIGNER_DAYS = 365 * 2
WARN_DAYS = 90

# All of it runs in the container: OpenSSL of macOS still creates SHA-1 certificates,
# which devices reject.
CREATE = r"""
umask 077; cd /keys
openssl genrsa -out boot.pem 4096
openssl ecparam -name prime256v1 -genkey -noout -out update-ca.key
openssl req -x509 -new -sha256 -key update-ca.key -out /public/update-ca.crt -days "$CA_DAYS" -subj "/CN=$NAME update CA" \
  -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign
openssl rsa -in boot.pem -pubout -out /public/boot.pub
"""
SIGNER = r"""
umask 077; cd /keys
openssl ecparam -name prime256v1 -genkey -noout -out update-signer.key.new
printf 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=codeSigning\n' > /tmp/ext
openssl req -new -sha256 -key update-signer.key.new -subj "/CN=$NAME update signer" -out /tmp/csr
openssl x509 -req -sha256 -in /tmp/csr -CA /public/update-ca.crt -CAkey update-ca.key \
  -set_serial "0x$(openssl rand -hex 16)" -days "$SIGNER_DAYS" -extfile /tmp/ext -out /public/update-signer.crt.new
mv update-signer.key.new update-signer.key; mv /public/update-signer.crt.new /public/update-signer.crt
"""
# Prints one word per problem and the end of the signer certificate
CHECK = r"""
mkdir /keys /public; tar -xC / ; cd /keys
same() { [ -n "$1" ] && [ "$1" = "$2" ] || echo "mismatch $3"; }
same "$(openssl rsa -in boot.pem -pubout 2>/dev/null)" "$(cat /public/boot.pub)" boot.pem
same "$(openssl pkey -in update-signer.key -pubout 2>/dev/null)" "$(openssl x509 -in /public/update-signer.crt -pubkey -noout)" update-signer.key
openssl verify -no_check_time -CAfile /public/update-ca.crt /public/update-signer.crt >/dev/null 2>&1 || echo "mismatch update-signer.crt"
if [ -f update-ca.key ]; then
  same "$(openssl pkey -in update-ca.key -pubout 2>/dev/null)" "$(openssl x509 -in /public/update-ca.crt -pubkey -noout)" update-ca.key
fi
openssl x509 -in /public/update-signer.crt -enddate -noout -dateopt iso_8601
"""


class Keys:
    def __init__(self, project, config, product_id, product_name=""):
        self.project = project
        self.product_id = product_id
        self.name = re.sub(r"[^A-Za-z0-9 .-]", "", product_name) or product_id
        base = os.path.expanduser(project.env.get("KLEX_KEYS_DIR") or "~/.klex/keys")
        self.private = os.path.join(os.path.realpath(base), product_id)
        self.public = os.path.join(project.root, os.path.dirname(config.split(":")[0]), "keys")
        if re.search(r"\s", self.private + self.public):
            raise Abort("The path of the keys must not contain spaces: %s, %s" % (self.private, self.public))

    def path(self, name):
        return os.path.join(self.private if name in PRIVATE else self.public, name)

    def missing(self, names):
        return [n for n in names if not os.path.exists(self.path(n))]

    def run(self, script, **env):
        command = ["podman", "run", "--rm", "--user", "root", "--network", "none", "--security-opt", "label=disable",
                   "-v", self.private + ":/keys", "-v", self.public + ":/public"]
        for name, value in {"NAME": self.name, "CA_DAYS": CA_DAYS, "SIGNER_DAYS": SIGNER_DAYS, **env}.items():
            command += ["-e", "%s=%s" % (name, value)]
        r = subprocess.run([*command, "--entrypoint", "sh", self.project.image, "-euc", script],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if r.returncode:
            raise Abort("OpenSSL failed:\n%s" % r.stderr.strip()[-1500:])
        return r.stdout

    def run_check(self):
        """The files are passed directly: the machine of podman on macOS caches mounted
        files for a moment and would check the old ones after they were replaced."""
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w") as tar:
            for name in PRIVATE + PUBLIC:
                if os.path.exists(self.path(name)):
                    tar.add(self.path(name), ("keys/" if name in PRIVATE else "public/") + name)
        r = subprocess.run(["podman", "run", "--rm", "-i", "--user", "root", "--network", "none", "--entrypoint", "sh",
                            self.project.image, "-euc", CHECK], input=data.getvalue(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if r.returncode:
            raise Abort("OpenSSL failed:\n%s" % r.stderr.decode(errors="replace").strip()[-1500:])
        return r.stdout.decode()

    def create(self):
        """Only if there is no trace of existing keys."""
        for names, where in ((PRIVATE, self.private), (PUBLIC, self.public)):
            if len(self.missing(names)) < len(names):
                raise Abort("There are already keys in %s, klex does not replace them." % where)
        os.makedirs(self.private, mode=0o700, exist_ok=True)
        os.chmod(self.private, 0o700)
        os.makedirs(self.public, exist_ok=True)
        try:
            self.run(CREATE)
            self.run(SIGNER)
        except BaseException:
            # They were created just now and nobody can have used them
            for name in PRIVATE + PUBLIC:
                if os.path.exists(self.path(name)):
                    os.remove(self.path(name))
            raise
        for name in PUBLIC:
            os.chmod(self.path(name), 0o644)
        ok("private keys: %s" % self.private)
        ok("public keys:  %s (commit them)" % os.path.relpath(self.public, self.project.root))
        print("\n%s\nSave a copy of %s now, for example in 1Password.\n"
              "If boot.pem is lost, devices that you have delivered can never be updated again.\n"
              "Whoever has these files can create updates for your devices.\n"
              % (color("1;33", "IMPORTANT"), self.private))

    def check(self):
        """Raises Abort unless the keys are complete and fit together. Returns the days
        until the certificate of the signer expires."""
        missing = self.missing(PUBLIC)
        if len(missing) == len(PUBLIC) and len(self.missing(PRIVATE)) == len(PRIVATE):
            raise Abort("The product %s has no keys yet. Create them once: klex keys" % self.product_id)
        # The CA key is only needed to renew the signer, it may be stored somewhere else
        missing += self.missing(["boot.pem", "update-signer.key"])
        if missing:
            raise Abort("Missing keys of %s:\n%s\nThe product already has keys. Restore these files from your backup or from git, "
                        "do not create new ones." % (self.product_id, "\n".join("  " + self.path(n) for n in missing)))
        lines = self.run_check().strip().splitlines()
        wrong = [self.path(line.split()[1]) for line in lines if line.startswith("mismatch")]
        if wrong:
            raise Abort("These keys do not belong to %s, they do not fit to %s:\n%s" % (
                self.product_id, os.path.relpath(self.public, self.project.root), "\n".join("  " + w for w in wrong)))
        end = datetime.datetime.fromisoformat(re.search(r"notAfter=(\S+ \S+?)Z?$", lines[-1])[1]).replace(tzinfo=datetime.timezone.utc)
        return (end - datetime.datetime.now(datetime.timezone.utc)).days

    def renew(self):
        self.check()
        if self.missing(["update-ca.key"]):
            raise Abort("The CA key is needed to renew the signer: %s" % self.path("update-ca.key"))
        self.run(SIGNER)
        os.chmod(self.path("update-signer.crt"), 0o644)
        ok("new signer certificate, valid for %d days. Commit %s and save a copy of the private keys."
           % (SIGNER_DAYS, os.path.relpath(self.path("update-signer.crt"), self.project.root)))

    def ensure(self):
        """Before a prod build: checks the keys, offers to create them."""
        from .ui import interactive
        if len(self.missing(PRIVATE + PUBLIC)) == len(PRIVATE + PUBLIC) and interactive():
            print("%s has no keys yet, prod builds need them." % self.product_id)
            if confirm("Create them now in %s?" % self.private):
                self.create()
        return self.check()

    def build_args(self):
        """The build only gets the two files it needs, not the keys for updates."""
        args = []
        for name, var in (("boot.pem", "KLEX_BOOT_KEY"), ("update-ca.crt", "KLEX_UPDATE_CERT")):
            args += ["-v", "%s:/run/klex/%s:ro" % (self.path(name), name), "-e", "%s=/run/klex/%s" % (var, name)]
        return args

    def sign(self, image_dir):
        """Signs update.rugixb with the bundler of the build and verifies the result."""
        with tempfile.TemporaryDirectory(dir=os.path.dirname(image_dir)) as tmp:
            for name in ("update-signer.key", "update-signer.crt", "update-ca.crt"):
                shutil.copyfile(self.path(name), os.path.join(tmp, name))
                os.chmod(os.path.join(tmp, name), 0o600)
            r = subprocess.run(["podman", "run", "--rm", "--user", "root", "--network", "none", "--security-opt", "label=disable",
                                "-v", image_dir + ":/image:ro", "-v", tmp + ":/work", "--entrypoint", "sh", self.project.image, "-euc",
                                "install -m 755 /image/rugix-bundler /tmp/b; cd /work\n"
                                "/tmp/b signatures sign /image/update.unsigned.rugixb update-signer.crt update-signer.key /work/update.rugixb\n"
                                "/tmp/b signatures verify /work/update.rugixb update-ca.crt"],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if r.returncode:
                raise Abort("Signing the update failed:\n%s" % r.stdout.strip()[-1500:])
            os.replace(os.path.join(tmp, "update.rugixb"), os.path.join(image_dir, "update.rugixb"))


def show(project, config, renew):
    project.setup()
    info = project.describe(config)
    keys = Keys(project, config, info["product_id"], info["product_name"])
    if renew:
        keys.renew()
        return
    if len(keys.missing(PRIVATE + PUBLIC)) == len(PRIVATE + PUBLIC):
        keys.create()
    days = keys.check()
    ok("the keys of %s are complete and fit together" % info["product_id"])
    warn_expiry(days)


def warn_expiry(days):
    text = "the certificate of the signer is valid for %d more days" % days
    if days > WARN_DAYS:
        ok(text)
    else:
        print("%s %s. Renew it: klex keys --renew" % (color("33", "!!"), text if days >= 0 else "the certificate of the signer has expired"))
