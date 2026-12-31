"""Questions and messages. Asks only if somebody can answer."""
import sys


class Abort(Exception):
    """Stops klex with a message for the user."""


def interactive():
    return sys.stdin.isatty() and sys.stdout.isatty()


def color(code, text):
    return "\033[%sm%s\033[0m" % (code, text) if sys.stdout.isatty() else text


def ok(text):
    print("%s %s" % (color("32", "ok"), text), flush=True)


def _key():
    """One key press: up, down, enter or the character."""
    import os
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        data = os.read(fd, 3)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    return {b"\x1b[A": "up", b"\x1b[B": "down", b"\n": "enter", b"\r": "enter", b"k": "up", b"j": "down",
            b"\x1b": "quit", b"q": "quit"}.get(data, data.decode(errors="replace"))


def choose(question, options, option_name):
    """options: [(value, text)]. Does not ask if there is only one."""
    if len(options) == 1:
        return options[0][0]
    if not interactive():
        raise Abort("%s Use %s:\n%s" % (question, option_name, "\n".join("  %s  %s" % (v, t) for v, t in options)))
    print("\n%s" % color("1", question))
    pos = 0
    while True:
        for i, (_, text) in enumerate(options):
            print("\r\033[K  %s" % (color("36", "> " + text) if i == pos else "  " + text))
        key = _key()
        if key == "up":
            pos = (pos - 1) % len(options)
        elif key == "down":
            pos = (pos + 1) % len(options)
        elif key.isdigit() and 0 < int(key) <= len(options):
            pos = int(key) - 1
        elif key == "enter":
            return options[pos][0]
        elif key == "quit":
            raise Abort("Cancelled.")
        print("\033[%dA" % len(options), end="")


def ask(question, option_name):
    if not interactive():
        raise Abort("%s Use %s." % (question, option_name))
    answer = input("%s " % question).strip()
    if not answer:
        raise Abort("Cancelled.")
    return answer


def confirm(question, option="--yes"):
    if not interactive():
        raise Abort("%s Use %s to confirm." % (question, option))
    return input("%s [y/N] " % question).strip().lower() in ("y", "yes", "j", "ja")


def progress(label, done, total):
    """One line that is updated, only in a terminal. Ends when everything is done."""
    if not sys.stdout.isatty():
        return
    share = min(1, done / total) if total else 1
    print("\r   %-8s [%-30s] %3d%%  %d of %d MB" % (label, "#" * int(share * 30), share * 100, done // 10**6, total // 10**6),
          end="\n" if share == 1 else "", flush=True)
