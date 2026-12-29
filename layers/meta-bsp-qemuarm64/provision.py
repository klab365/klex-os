"""Loads an image onto the board, here a virtual QEMU disk in build/qemu-run."""
import os
import shutil
import subprocess

from klexcli.board import Board, BoardError, Device

MIB = 1024 * 1024


class QemuArm64(Board):
    contract = 1

    def disk(self, name):
        return os.path.join(self.project_dir, "build", "qemu-run", name)

    def find(self):
        return [Device("qemu", "Virtual QEMU disk, 6 GB")]

    def write(self, device, image):
        if subprocess.run(["pgrep", "-f", "file=.*build/qemu-run/disk.img"], stdout=subprocess.DEVNULL).returncode == 0:
            raise BoardError("QEMU is running, quit it first (Ctrl-A, then X)")
        os.makedirs(self.disk(""), exist_ok=True)
        # Marks a complete disk, see tests/qemu-run.sh
        if os.path.exists(self.disk("image")):
            os.remove(self.disk("image"))
        shutil.copyfile(image, self.disk("disk.img"))
        shutil.copyfile(os.path.join(self.image_dir, "u-boot.bin"), self.disk("flash0.img"))
        # Empty U-Boot environment
        open(self.disk("flash1.img"), "wb").close()
        for name, size in (("disk.img", 6144 * MIB), ("flash0.img", 64 * MIB), ("flash1.img", 64 * MIB)):
            os.truncate(self.disk(name), size)
        with open(self.disk("image"), "w") as f:
            f.write(os.path.basename(self.image_dir) + "\n")

    def read(self, device, size):
        return self.read_file(self.disk("disk.img"), size)
