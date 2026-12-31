"""Writes the image to an SD card in a card reader, on macOS and Linux."""
import json
import os
import plistlib
import subprocess
import sys

from klexcli.board import Board, BoardError, Device


class RaspberryPi(Board):
    contract = 1
    holder = None
    bootloader_steps = (
        "Disconnect the power, insert this card, connect the power.",
        "Wait until the green LED flashes fast, a monitor becomes green.",
        "Disconnect the power and take the card out.",
        "Write the image to a card: klex provision without --bootloader.",
        "Undo it: write \"Misc utility images > Bootloader > SD Card Boot\" with the Raspberry Pi Imager "
        "and start it once. Nothing is burned into the chip.",
    )

    def output(self, *command):
        return self.run(*command, stdout=subprocess.PIPE).stdout

    def find(self):
        return self.find_macos() if sys.platform == "darwin" else self.find_linux()

    def find_macos(self):
        devices = []
        for name in plistlib.loads(self.output("diskutil", "list", "-plist", "physical"))["WholeDisks"]:
            info = plistlib.loads(self.output("diskutil", "info", "-plist", name))
            # An empty card reader has no size
            if info.get("RemovableMedia") and info.get("TotalSize"):
                devices.append(Device("/dev/" + name, self.describe(info.get("MediaName"), info["TotalSize"])))
        return devices

    def find_linux(self):
        disks = json.loads(self.output("lsblk", "-dbJ", "-o", "PATH,TYPE,RM,HOTPLUG,SIZE,MODEL"))["blockdevices"]
        return [Device(d["path"], self.describe(d["model"], int(d["size"]))) for d in disks
                if d["type"] == "disk" and (d["rm"] or d["hotplug"]) and int(d["size"])]

    @staticmethod
    def describe(name, size):
        return "%s, %.0f GB" % ((name or "SD card").strip(), size / 1e9)

    @staticmethod
    def raw(device):
        # Much faster on macOS
        return device.id.replace("/dev/disk", "/dev/rdisk") if sys.platform == "darwin" else device.id

    def unmount(self, device):
        if sys.platform == "darwin":
            self.run("diskutil", "unmountDisk", device.id, stdout=subprocess.DEVNULL)
            return
        for path in self.output("lsblk", "-nro", "PATH,MOUNTPOINT", device.id).decode().splitlines():
            if len(path.split()) == 2:
                self.run("sudo", "umount", path.split()[0])

    def hold(self, device):
        """macOS mounts the card as soon as nobody has it open for writing, and creates
        files on it. The comparison would fail, so keep it open until then."""
        if sys.platform != "darwin":
            return
        self.holder = subprocess.Popen(["sudo", "sh", "-c", 'exec 3<>"$1" && echo open && cat >/dev/null', "sh", self.raw(device)],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        if self.holder.stdout.readline() != b"open\n":
            self.release()
            raise BoardError("%s cannot be opened" % device.id)

    def release(self, eject=None):
        if self.holder:
            self.holder.communicate()
            self.holder = None
            if eject:
                # Not important, the content was already compared
                subprocess.run(["diskutil", "eject", eject.id], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def write(self, device, image):
        # Also writes the empty space, which deletes an old U-Boot environment
        command = ["sudo", "dd", "of=" + self.raw(device), "ibs=65536", "obs=4194304"]
        if sys.platform != "darwin":
            # Without the cache, else the progress would be wrong
            command.append("oflag=direct")
        # Asks for the password before the progress is shown
        self.run("sudo", "-v")
        self.unmount(device)
        self.hold(device)
        try:
            self.copy(command, device, image)
        except BaseException:
            self.release()
            raise

    def copy(self, command, device, image):
        size, done = os.path.getsize(image), 0
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for block in self.read_file(image, size):
                process.stdin.write(block)
                done += len(block)
                self.progress(done, size)
        except BrokenPipeError:
            pass  # dd has stopped, its message follows
        message = process.communicate()[1].decode(errors="replace").strip()
        if process.returncode or done != size:
            raise BoardError("%s cannot be written:\n%s" % (device.id, message))
        self.run("sync")

    def read(self, device, size):
        try:
            yield from self.content(device, size)
        finally:
            self.release(eject=device)

    def content(self, device, size):
        block = 1024 * 1024
        process = subprocess.Popen(["sudo", "dd", "if=" + self.raw(device), "bs=%d" % block, "count=%d" % -(-size // block)],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        with process:
            while size > 0:
                data = process.stdout.read(min(size, block))
                if not data:
                    raise BoardError("%s cannot be read" % device.id)
                size -= len(data)
                yield data
            # The rest of the last block
            process.stdout.read()
