"""Tests of the klex command without builds and without real devices."""
import datetime
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli"))

from klexcli import main, provision, ui  # noqa: E402
from klexcli.project import Project, read_env  # noqa: E402

INFO = {"product_id": "acme", "machine": "board1"}
# A board with devices as files. BOARD_BREAKS changes a byte after writing.
SCRIPT = """case "$1" in
find) printf "$BOARD_DEVICES" ;;
write) cp "$3" "$KLEX_PROJECT/$2"; [ -z "$BOARD_BREAKS" ] || printf X | dd of="$KLEX_PROJECT/$2" bs=1 seek=5 conv=notrunc 2>/dev/null ;;
read) [ -z "$BOARD_NO_READ" ] || exit 3; head -c "$3" "$KLEX_PROJECT/$2" ;;
esac
"""


class ProvisionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Project(self.tmp.name)
        self.project.setup = lambda: None
        self.project.describe = lambda config: INFO
        self.project.env["BOARD_DEVICES"] = "dev1\\tCard 1\\n"
        self.add_image("prod")

    def add_image(self, build_type, **changes):
        path = os.path.join(self.project.images_dir, "acme-1.0.0-board1-" + build_type)
        os.makedirs(path)
        data = b"klex" * 5000
        with open(path + "/image.wic", "wb") as f:
            f.write(data)
        with open(path + "/provision.sh", "w") as f:
            f.write(SCRIPT)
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

    def test_only_one_image_and_device(self):
        self.assertIn("read back and compared", self.run_it(yes=True))
        self.assertEqual("verified", self.log()["result"])

    def test_never_deletes_without_confirmation(self):
        self.refuse("--yes")
        self.assertFalse(self.written())

    def test_several_devices_need_a_choice(self):
        self.project.env["BOARD_DEVICES"] = "dev1\\tCard 1\\ndev2\\tCard 2\\n"
        self.refuse("Several devices", yes=True)
        self.assertFalse(self.written() or self.written("dev2"))
        self.run_it(yes=True, device="dev2")
        self.assertTrue(self.written("dev2") and not self.written())

    def test_unknown_device(self):
        self.refuse("was not found", yes=True, device="other")

    def test_no_device(self):
        self.project.env["BOARD_DEVICES"] = ""
        self.refuse("No device", yes=True)

    def test_dev_and_prod_need_a_choice(self):
        self.add_image("dev")
        self.refuse("--image dev or --image prod", yes=True)
        self.assertIn("not for customers", self.run_it(yes=True, build_type="dev"))
        self.assertEqual("dev", self.log()["build_type"])

    def test_image_of_another_board_or_product(self):
        for key in INFO:
            self.project.describe = lambda config, key=key: {**INFO, key: "other"}
            self.refuse("Build it first", yes=True)

    def test_wrong_content_is_found(self):
        self.project.env["BOARD_BREAKS"] = "1"
        self.refuse("Do not use this device", yes=True)
        self.assertEqual("failed", self.log()["result"])

    def test_board_cannot_read_back(self):
        self.project.env["BOARD_NO_READ"] = "1"
        self.assertIn("not compared", self.run_it(yes=True))
        self.assertEqual("written", self.log()["result"])

    def test_damaged_image(self):
        with open(os.path.join(self.project.images_dir, "acme-1.0.0-board1-prod", "image.wic"), "ab") as f:
            f.write(b"x")
        self.refuse("damaged", yes=True)
        self.assertFalse(self.written())

    def test_board_without_script(self):
        os.remove(os.path.join(self.project.images_dir, "acme-1.0.0-board1-prod", "provision.sh"))
        self.refuse("no provision.sh", yes=True)


class DiskTest(unittest.TestCase):
    def check(self, **plist):
        with mock.patch.object(sys, "platform", "darwin"):
            provision.check_disk("/dev/disk9", plist)

    def test_external_disk(self):
        self.check(WholeDisk=True, Internal=False)

    def test_everything_else_is_refused(self):
        for plist in ({"WholeDisk": True, "Internal": True}, {"WholeDisk": False, "Internal": False}, {"WholeDisk": True}, {}):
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

    def test_no_product(self):
        with self.assertRaisesRegex(ui.Abort, "No kas file"):
            Project(self.tmp.name).config(None)


if __name__ == "__main__":
    unittest.main()
