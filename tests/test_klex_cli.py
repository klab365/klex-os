"""Tests of the klex command without builds and without real devices."""
import base64
import datetime
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli"))

from klexcli import board, build, keys, main, provision, release, ui  # noqa: E402
from klexcli.project import Project, read_env  # noqa: E402

INFO = {"product_id": "acme", "machine": "board1"}
BOARD = """
import os, shutil
from klexcli.board import Board, Device

class TestBoard(Board):
    contract = 1
    devices = %(devices)r

    def path(self, device):
        return os.path.join(self.project_dir, device.id)

    def find(self):
        return [Device(*d) for d in self.devices]

    def write(self, device, image):
        shutil.copyfile(image, self.path(device))
        if %(breaks)r:
            with open(self.path(device), "r+b") as f:
                f.write(b"X")

    def read(self, device, size):
        return self.read_file(self.path(device), size) if %(reads)r else None
"""


class ProvisionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Project(self.tmp.name)
        self.project.setup = lambda: None
        self.project.describe = lambda config: INFO
        self.add_image("prod")
        self.board()

    def board(self, devices=(("dev1", "Card 1"),), breaks=False, reads=True, text=None):
        for path, _ in provision.images(self.project):
            with open(path + "/provision.py", "w") as f:
                f.write(text or BOARD % {"devices": devices, "breaks": breaks, "reads": reads})

    def add_image(self, build_type, **changes):
        path = os.path.join(self.project.images_dir, "acme-1.0.0-board1-" + build_type)
        os.makedirs(path)
        data = b"klex" * 5000
        with open(path + "/image.wic", "wb") as f:
            f.write(data)
        info = {**INFO, "product_name": "ACME", "version": "1.0.0", "build_type": build_type, "klex_os_commit": "abc",
                "sha256": hashlib.sha256(data).hexdigest(),
                "built": datetime.datetime.now(datetime.timezone.utc).isoformat(), **changes}
        with open(path + "/image.json", "w") as f:
            json.dump(info, f)

    def run_it(self, **kwargs):
        out = io.StringIO()
        with redirect_stdout(out):
            provision.provision(self.project, "kas.yml", **kwargs)
        return out.getvalue()

    def refuse(self, text, **kwargs):
        with self.assertRaisesRegex(ui.Abort, text):
            self.run_it(**kwargs)

    def written(self, name="dev1"):
        return os.path.exists(os.path.join(self.tmp.name, name))

    def log(self):
        with open(os.path.join(self.tmp.name, "build", "provision-log.jsonl")) as f:
            return json.loads(f.readlines()[-1])

    def add_bootloader(self, data=b"boot" * 100):
        path, info = provision.images(self.project)[0]
        with open(path + "/bootloader.img", "wb") as f:
            f.write(data)
        info["bootloader"] = {"sha256": hashlib.sha256(b"boot" * 100).hexdigest(), "public_dev_key": True}
        with open(path + "/image.json", "w") as f:
            json.dump(info, f)

    def test_bootloader(self):
        self.add_bootloader()
        self.assertIn("public dev key", self.run_it(yes=True, bootloader=True))
        with open(os.path.join(self.tmp.name, "dev1"), "rb") as f:
            self.assertEqual(b"boot" * 100, f.read())
        self.assertEqual(("bootloader", "verified"), (self.log()["content"], self.log()["result"]))

    def test_bootloader_is_refused(self):
        self.refuse("no bootloader", yes=True, bootloader=True)
        self.add_bootloader(b"damaged")
        self.refuse("damaged", yes=True, bootloader=True)
        self.refuse("one after the other", yes=True, bootloader=True, secrets_dir="secrets")
        self.assertFalse(self.written())

    def test_only_one_image_and_device(self):
        self.assertIn("read back and compared", self.run_it(yes=True))
        self.assertEqual("verified", self.log()["result"])

    def test_never_deletes_without_confirmation(self):
        self.refuse("--yes")
        self.assertFalse(self.written())

    def test_several_devices_need_a_choice(self):
        self.board([("dev1", "Card 1"), ("dev2", "Card 2")])
        self.refuse("Several devices", yes=True)
        self.assertFalse(self.written() or self.written("dev2"))
        self.run_it(yes=True, device="dev2")
        self.assertTrue(self.written("dev2") and not self.written())

    def test_unknown_device(self):
        self.refuse("was not found", yes=True, device="other")

    def test_no_device(self):
        self.board([])
        self.refuse("No device", yes=True)

    def test_dev_and_prod_need_a_choice(self):
        self.add_image("dev")
        self.board()
        self.refuse("--image dev or --image prod", yes=True)
        self.assertIn("not for customers", self.run_it(yes=True, build_type="dev"))
        self.assertEqual("dev", self.log()["build_type"])

    def test_image_of_another_board_or_product(self):
        for key in INFO:
            self.project.describe = lambda config, key=key: {**INFO, key: "other"}
            self.refuse("Build it first", yes=True)

    def test_wrong_content_is_found(self):
        self.board(breaks=True)
        self.refuse("Do not use this device", yes=True)
        self.assertEqual("failed", self.log()["result"])

    def test_board_cannot_read_back(self):
        self.board(reads=False)
        self.assertIn("not compared", self.run_it(yes=True))
        self.assertEqual("written", self.log()["result"])

    def test_damaged_image(self):
        with open(os.path.join(self.project.images_dir, "acme-1.0.0-board1-prod", "image.wic"), "ab") as f:
            f.write(b"x")
        self.refuse("damaged", yes=True)
        self.assertFalse(self.written())

    def secrets(self, **files):
        path = os.path.join(self.tmp.name, "secrets")
        os.makedirs(path, exist_ok=True)
        for name, content in files.items():
            with open(os.path.join(path, name.replace("_", "-")), "w") as f:
                f.write(content)
        for image, _ in provision.images(self.project):
            with open(image + "/image.json") as f:
                info = json.load(f)
            data = b"klex" * 5000 + bytes(1024 * 1024) + b"end"
            with open(image + "/image.wic", "wb") as f:
                f.write(data)
            info.update(secrets={"offset": 20000, "size": 1024 * 1024}, sha256=hashlib.sha256(data).hexdigest())
            with open(image + "/image.json", "w") as f:
                json.dump(info, f)

    def test_secrets(self):
        self.secrets(my_token="s3cret")
        out = self.run_it(yes=True, secrets_dir="secrets")
        self.assertIn("read back and compared", out)
        self.assertIn("my-token", out)
        self.assertNotIn("s3cret", out + json.dumps(self.log()))
        with open(os.path.join(self.tmp.name, "dev1"), "rb") as f:
            data = f.read()
        magic, version, size, checksum = data[20000:20512].strip(b"\0").decode().split()
        archive = data[20512:20512 + int(size)]
        self.assertEqual(("klex-secrets", "1", hashlib.sha256(archive).hexdigest()), (magic, version, checksum))
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            self.assertEqual(b"s3cret", tar.extractfile("my-token").read())
        self.assertEqual(b"end", data[-3:])
        # Nothing is left on the computer, the image stays without secrets
        self.assertEqual(["images", "provision-log.jsonl"], sorted(os.listdir(os.path.join(self.tmp.name, "build"))))
        with open(provision.images(self.project)[0][0] + "/image.wic", "rb") as f:
            self.assertNotIn(b"s3cret", f.read())

    def test_secrets_are_checked_before_writing(self):
        self.refuse("not a directory", yes=True, secrets_dir="secrets")
        os.makedirs(os.path.join(self.tmp.name, "secrets"))
        self.refuse("contains no secrets", yes=True, secrets_dir="secrets")
        self.secrets(token="")
        self.refuse("is empty", yes=True, secrets_dir="secrets")
        self.secrets(token="x" * 1100000)
        self.refuse("too large", yes=True, secrets_dir="secrets")
        self.secrets(token="x")
        subprocess.run(["git", "init", "-q", self.tmp.name], check=True)
        subprocess.run(["git", "-C", self.tmp.name, "add", "secrets"], check=True)
        self.refuse("is in git", yes=True, secrets_dir="secrets")
        self.assertFalse(self.written())

    def test_image_without_space_for_secrets(self):
        os.makedirs(os.path.join(self.tmp.name, "secrets"))
        with open(os.path.join(self.tmp.name, "secrets", "token"), "w") as f:
            f.write("x")
        self.refuse("no space for secrets", yes=True, secrets_dir="secrets")

    def test_board_without_script(self):
        os.remove(os.path.join(self.project.images_dir, "acme-1.0.0-board1-prod", "provision.py"))
        self.refuse("no provision.py", yes=True)


class ContractTest(unittest.TestCase):
    GOOD = BOARD % {"devices": [], "breaks": False, "reads": True}

    def load(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "provision.py")
            with open(path, "w") as f:
                f.write(text)
            return board.load(path)

    def test_good_board(self):
        self.assertEqual("TestBoard", self.load(self.GOOD).__name__)

    def test_real_boards(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "layers")
        paths = [os.path.join(root, layer, "provision.py") for layer in os.listdir(root)]
        paths = [p for p in paths if os.path.exists(p)]
        self.assertTrue(paths)
        for path in paths:
            board.load(path)

    def test_mistakes(self):
        for old, new, message in (
                ("def write(", "def wite(", r"write\(\) is missing"),
                ("def find(self)", "def find(self, extra)", r"find\(self, extra\) must have"),
                ("contract = 1", "contract = 99", "contract 99"),
                ("contract = 1", "x = 1", "contract = 1 is missing"),
                ("class TestBoard(Board)", "class TestBoard", "exactly one class"),
                ("import os", "import does_not_exist, os", "cannot be loaded"),
                ("def path(", "def path)(", "SyntaxError")):
            with self.subTest(message), self.assertRaisesRegex(board.BoardError, message):
                self.load(self.GOOD.replace(old, new))


class KeysTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Project(self.tmp.name)
        self.project.env["KLEX_KEYS_DIR"] = os.path.join(self.tmp.name, "private")
        self.keys = keys.Keys(self.project, "kas.yml", "acme", "ACME; Gateway")
        self.keys.run = mock.Mock(side_effect=lambda script, **env: self.touch(*keys.PRIVATE, *keys.PUBLIC))

    def touch(self, *names):
        for name in names:
            path = self.keys.path(name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "a").close()

    def create(self):
        with redirect_stdout(io.StringIO()):
            self.keys.create()

    def test_create(self):
        self.create()
        self.assertEqual([], self.keys.missing(keys.PRIVATE + keys.PUBLIC))
        self.assertEqual(0o700, os.stat(self.keys.private).st_mode & 0o777)

    def test_never_replaces_keys(self):
        for name in keys.PRIVATE + keys.PUBLIC:
            with self.subTest(name):
                self.touch(name)
                with self.assertRaisesRegex(ui.Abort, "does not replace"):
                    self.keys.create()
                os.remove(self.keys.path(name))
        self.keys.run.assert_not_called()

    PEM = "-----BEGIN PRIVATE KEY-----\nabc\ndef\n-----END PRIVATE KEY-----\n"

    def from_env(self, **env):
        with mock.patch.dict(os.environ, {"KLEX_KEYS_DIR": os.path.join(self.tmp.name, "private"), **env}):
            project = Project(self.tmp.name)
            for name in env:
                # Other programs must not get them
                self.assertNotIn(name, os.environ)
                self.assertNotIn(name, project.env)
        return keys.Keys(project, "kas.yml", "acme")

    def test_key_formats(self):
        for value in (self.PEM, self.PEM.strip(), self.PEM.replace("\n", "\\n"), base64.b64encode(self.PEM.encode()).decode()):
            self.assertEqual(self.PEM, keys.pem("X", value))
        for value in ("secret", "", self.PEM.replace("PRIVATE", "PUBLIC"), "-----BEGIN PRIVATE KEY-----"):
            with self.assertRaisesRegex(ui.Abort, "X does not contain") as e:
                keys.pem("X", value)
            self.assertNotIn("secret", str(e.exception))

    def test_keys_from_environment(self):
        k = self.from_env(KLEX_BOOT_PRIVATE_KEY=self.PEM)
        self.addCleanup(shutil.rmtree, k.temporary)
        path = k.path("boot.pem")
        self.assertEqual(0o600, os.stat(path).st_mode & 0o777)
        self.assertEqual(0o700, os.stat(k.temporary).st_mode & 0o777)
        with open(path) as f:
            self.assertEqual(self.PEM, f.read())
        self.assertEqual([], k.missing(["boot.pem"]))
        self.assertEqual(["update-signer.key"], k.missing(["update-signer.key"]))
        for action in (k.create, k.renew):
            with self.assertRaisesRegex(ui.Abort, "Unset them"):
                action()

    def test_failed_creation_leaves_nothing(self):
        def fail(script, **env):
            self.touch("boot.pem")
            raise ui.Abort("failed")
        self.keys.run = fail
        with self.assertRaisesRegex(ui.Abort, "failed"):
            self.keys.create()
        self.assertEqual(6, len(self.keys.missing(keys.PRIVATE + keys.PUBLIC)))

    def test_lost_private_keys_are_not_created_again(self):
        self.touch(*keys.PUBLIC)
        with self.assertRaisesRegex(ui.Abort, "do not create new ones"):
            self.keys.ensure()

    def test_build_does_not_get_the_update_keys(self):
        args = " ".join(self.keys.build_args())
        self.assertIn("boot.pem", args)
        self.assertNotIn("signer.key", args)
        self.assertNotIn("ca.key", args)

    def test_check(self):
        self.touch(*keys.PRIVATE, *keys.PUBLIC)
        end = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=10, hours=1)
        line = "notAfter=" + end.strftime("%Y-%m-%d %H:%M:%SZ")
        self.keys.run_check = lambda: line + "\n"
        self.assertEqual(10, self.keys.check())
        self.keys.run_check = lambda: "mismatch boot.pem\n" + line + "\n"
        with self.assertRaisesRegex(ui.Abort, "do not belong to acme"):
            self.keys.check()


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Project(self.tmp.name)
        self.project.setup = lambda: None
        self.info = {**INFO, "product_name": "ACME", "version": "1.0.0", "build_type": "prod", "custom_keys": False}
        self.project.describe = lambda config: self.info
        self.image = os.path.join(self.project.images_dir, "acme")
        os.makedirs(self.image)
        for name, text in (("image.json", "{}"), ("image.wic", "x"), ("update.unsigned.rugixb", "x"), ("rugix-bundler", "x")):
            with open(os.path.join(self.image, name), "w") as f:
                f.write(text)
        for target, value in ((release, "uncommitted"), (build, "build"), (keys.Keys, "ensure"), (keys.Keys, "sign")):
            patcher = mock.patch.object(target, value)
            setattr(self, value, patcher.start())
            self.addCleanup(patcher.stop)
        self.uncommitted.return_value = ""
        self.build.return_value = [self.image]
        self.ensure.return_value = 500

    def run_it(self, **kwargs):
        with redirect_stdout(io.StringIO()):
            release.release(self.project, "kas.yml", **kwargs)

    def refuse(self, text, **kwargs):
        with self.assertRaisesRegex(ui.Abort, text):
            self.run_it(**kwargs)
        self.build.assert_not_called()

    def test_release(self):
        self.run_it()
        self.sign.assert_called_once_with(self.image)
        target = os.path.join(self.tmp.name, "build", "releases", "acme-1.0.0-board1")
        self.assertEqual(["SHA256SUMS", "image.json", "image.wic"], sorted(os.listdir(target)))

    def test_a_version_is_released_only_once(self):
        self.run_it()
        self.build.reset_mock()
        self.refuse("already released")

    def test_dev_build(self):
        self.info["build_type"] = "dev"
        self.refuse("dev build")

    def test_expired_certificate(self):
        self.ensure.return_value = -1
        self.refuse("reject the update")

    def test_uncommitted_changes(self):
        self.uncommitted.return_value = " M kas.yml"
        self.refuse("--allow-dirty")
        self.run_it(allow_dirty=True)


class DiskTest(unittest.TestCase):
    def check(self, **plist):
        with mock.patch.object(sys, "platform", "darwin"):
            provision.check_disk("/dev/disk9", plist)

    def test_external_disk(self):
        self.check(WholeDisk=True, Internal=False)

    def test_card_in_internal_reader(self):
        self.check(WholeDisk=True, Internal=True, RemovableMedia=True)

    def test_everything_else_is_refused(self):
        for plist in ({"WholeDisk": True, "Internal": True, "RemovableMedia": False}, {"WholeDisk": False, "Internal": False}, {"WholeDisk": True}, {}):
            with self.assertRaisesRegex(ui.Abort, "does not write"):
                self.check(**plist)


class MainTest(unittest.TestCase):
    def test_kas_gets_all_arguments(self):
        with mock.patch.object(main, "Project") as project, mock.patch.object(main.subprocess, "run") as run:
            project.return_value.kas_command.return_value = (["true"], {})
            run.return_value.returncode = 7
            self.assertEqual(7, main.main(["kas", "--version", "-c", "a b"]))
            project.return_value.kas_command.assert_called_with(["--version", "-c", "a b"])


class ProjectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_env_file(self):
        path = self.write(".env", '# comment\nKLEX_PUB_KEY="ssh-ed25519 AAAA me@home"\nexport A=1\nB=\'x y\'\n')
        self.assertEqual({"KLEX_PUB_KEY": "ssh-ed25519 AAAA me@home", "A": "1", "B": "x y"}, read_env(path))

    def test_finds_kas_files_of_products(self):
        self.write("kas.yml", "# product\nheader:\n  version: 14\nlocal_conf_header:\n  p: |\n    KLEX_PRODUCT_ID = \"a\"\n")
        self.write("dev.yml", "header:\n  version: 14\n  includes:\n    - kas.yml\n    - repo: klex-os\n")
        self.write("other.yml", "header:\n  version: 14\n")
        self.write("compose.yml", "services: {}\n")
        self.assertEqual(["dev.yml", "kas.yml"], Project(self.tmp.name).configs())

    def test_telemetry_url_from_environment(self):
        project = Project(self.tmp.name)
        project.env["KLEX_TELEMETRY_URL"] = "https://a.b"
        command, env = project.kas_command(["build"])
        self.assertIn("-e KLEX_TELEMETRY_URL", command[2])
        self.assertEqual("https://a.b", env["KLEX_TELEMETRY_URL"])
        project.env["KLEX_TELEMETRY_URL"] = ""
        command, env = project.kas_command(["build"])
        self.assertNotIn("KLEX_TELEMETRY_URL", command[2])
        self.assertNotIn("KLEX_TELEMETRY_URL", env)

    def test_no_product(self):
        with self.assertRaisesRegex(ui.Abort, "No kas file"):
            Project(self.tmp.name).config(None)


class LogsTest(unittest.TestCase):
    """With a fake ssh that writes down its arguments."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp.name)
        self.ssh('printf "tar"')

    def ssh(self, command):
        os.makedirs("bin", exist_ok=True)
        with open("bin/ssh", "w") as f:
            f.write('#!/bin/sh\nfor a in "$@"; do printf "%s\\0" "$a"; done > "' + self.tmp.name + '/args"\n' + command + "\n")
        os.chmod("bin/ssh", 0o755)

    def klex(self, *args):
        out, err = io.StringIO(), io.StringIO()
        path = os.path.join(self.tmp.name, "bin") + os.pathsep + os.environ["PATH"]
        with mock.patch.dict(os.environ, PATH=path), redirect_stdout(out), mock.patch("sys.stderr", err):
            code = main.main(["logs", *args])
        return code, out.getvalue() + err.getvalue()

    def args(self):
        with open("args") as f:
            return f.read().split("\0")[:-1]

    def test_show(self):
        self.assertEqual(0, self.klex("dev1")[0])
        self.assertEqual(["--", "root@dev1", "journalctl --no-pager --output=short-iso"], self.args())

    def test_filters_are_quoted_for_the_device(self):
        self.klex("admin@dev1", "-p", "2222", "-i", "key", "-o", "ConnectTimeout=5", "-u", "a", "-u", "b;reboot", "-b", "-1",
                  "--since", "1 hour ago", "-n", "5", "-f")
        self.assertEqual(["-p", "2222", "-i", "key", "-o", "ConnectTimeout=5", "--", "admin@dev1",
                          "journalctl --no-pager --output=short-iso --unit=a '--unit=b;reboot' --boot=-1 "
                          "'--since=1 hour ago' --lines=5 --follow"], self.args())

    def test_save(self):
        code, text = self.klex("dev1", "--save", "--boot")
        self.assertEqual(0, code)
        self.assertIn("build/logs/dev1-", text)
        self.assertIn("journalctl --no-pager --output=short-iso --boot=0 2>", self.args()[-1])
        files = os.listdir("build/logs")
        self.assertEqual(1, len(files))
        with open("build/logs/" + files[0]) as f:
            self.assertEqual("tar", f.read())

    def test_failed_save_leaves_nothing(self):
        self.ssh("printf half; exit 255")
        code, text = self.klex("dev1", "--save")
        self.assertEqual(1, code)
        self.assertIn("No SSH connection", text)
        self.assertEqual([], os.listdir("build/logs"))

    def test_host_is_required_and_never_an_option(self):
        self.assertIn("host as argument", self.klex()[1])
        self.assertFalse(os.path.exists("args"))
        self.assertEqual(1, self.klex("--", "-oProxyCommand=x")[0])
        self.assertFalse(os.path.exists("args"))


class TelemetryUrlTest(unittest.TestCase):
    def test_url(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "layers", "meta-platform-core", "lib"))
        self.addCleanup(sys.path.pop, 0)
        from klex.telemetry import parse
        self.assertEqual(("otel.example.com", 443, ""), parse("https://otel.example.com"))
        self.assertEqual(("a.b", 4318, "/x/otlp"), parse("https://a.b:4318/x/otlp/"))
        for url in ("http://a.b", "https://", "https://10.0.0.1", "https://a.b:0", "https://a.b:70000", "https://u:p@a.b",
                    "https://a.b/x?y=1", "https://a.b/#x", "https://a.b/$(x)", "https://a.b\n"):
            self.assertIsNone(parse(url), url)


if __name__ == "__main__":
    unittest.main()
