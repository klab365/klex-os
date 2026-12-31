"""The contract between "klex provision" and a board.

A BSP layer contains a provision.py with one class:

    from klexcli.board import Board, Device

    class MyBoard(Board):
        contract = 1

        def find(self):
            return [Device("/dev/disk4", "SD card, 32 GB")]

        def write(self, device, image):
            self.run("dd", "if=%s" % image, "of=%s" % device.id, "bs=4M")

        def read(self, device, size):
            ...

klex selects the image and the device, asks before anything is deleted, protects
internal disks, compares the written content and writes the log. The board must not
ask questions. The build checks that provision.py fulfills the contract."""
import abc
import importlib.util
import inspect
import subprocess
import sys
from dataclasses import dataclass

from . import ui

# Increase it when existing provision.py files would not work anymore
CONTRACT = 1


class BoardError(Exception):
    """Raise it with a message for the user if something does not work."""


@dataclass(frozen=True)
class Device:
    id: str  # unique, a path like /dev/disk4 if it is a disk
    description: str  # what the user sees


class Board(abc.ABC):
    # The version of the contract the board was written for
    contract = None
    # Optional: what the user has to do on the board with the card that
    # "klex provision --bootloader" has written, one text per step
    bootloader_steps = ()

    def __init__(self, image_dir, project_dir):
        # image_dir also contains the files of KLEX_BSP_PROVISION_FILES
        self.image_dir = image_dir
        self.project_dir = project_dir

    @abc.abstractmethod
    def find(self):
        """Returns a list of Device, only those that are ready to be loaded."""

    @abc.abstractmethod
    def write(self, device, image):
        """Writes the image (path) to the device. Returns when everything is written."""

    def read(self, device, size):
        """Returns the first bytes of the device as iterable of bytes, to compare them.
        None if the board cannot do it."""
        return None

    @staticmethod
    def progress(done, total):
        """Optional, call it in write() after every block. klex shows it for read() itself."""
        ui.progress("writing", done, total)

    @staticmethod
    def run(*command, **kwargs):
        """Runs a program, raises BoardError if it fails."""
        try:
            return subprocess.run(command, check=True, **kwargs)
        except FileNotFoundError:
            raise BoardError("%s is not installed" % command[0]) from None
        except subprocess.CalledProcessError as e:
            raise BoardError("%s failed with exit code %d" % (command[0], e.returncode)) from None

    @staticmethod
    def read_file(path, size):
        """For read(): the first bytes of a file or disk."""
        with open(path, "rb") as f:
            while size > 0:
                block = f.read(min(size, 1024 * 1024))
                if not block:
                    return
                size -= len(block)
                yield block


def load(path):
    """Returns the board class of a provision.py, raises BoardError if it does not
    fulfill the contract."""
    spec = importlib.util.spec_from_file_location("klex_board", path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as e:
        raise BoardError("cannot be loaded: %s: %s" % (type(e).__name__, e)) from e
    classes = [c for c in vars(module).values()
               if inspect.isclass(c) and issubclass(c, Board) and c.__module__ == "klex_board"]
    if len(classes) != 1:
        raise BoardError("needs exactly one class derived from klexcli.board.Board, found %d" % len(classes))
    cls = classes[0]
    errors = ["%s() is missing" % name for name in sorted(cls.__abstractmethods__)]
    for name in ("find", "write", "read"):
        expected = list(inspect.signature(getattr(Board, name)).parameters)
        actual = list(inspect.signature(getattr(cls, name)).parameters)
        if len(actual) != len(expected):
            errors.append("%s(%s) must have the parameters (%s)" % (name, ", ".join(actual), ", ".join(expected)))
    if cls.contract is None:
        errors.append("contract = %d is missing" % CONTRACT)
    elif cls.contract != CONTRACT:
        errors.append("it was written for contract %s, this klex has contract %d" % (cls.contract, CONTRACT))
    if errors:
        raise BoardError("; ".join(errors))
    return cls


if __name__ == "__main__":
    # Used by the build: python3 -m klexcli.board <provision.py>
    from klexcli import board
    try:
        board.load(sys.argv[1])
    except board.BoardError as e:
        sys.exit(str(e))
