"""Signed boot image (FIT) with kernel, initramfs and optional device tree."""
import os
import subprocess

KEY_NAME = "klex-boot"


def run(*cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode:
        import bb
        bb.fatal("%s failed:\n%s" % (" ".join(cmd), r.stdout.decode(errors="replace")))
    return r.stdout.decode(errors="replace")


def key_dir(key, workdir):
    """mkimage wants <name>.key and <name>.crt in a directory."""
    path = os.path.join(workdir, "keys")
    os.makedirs(path, mode=0o700, exist_ok=True)
    for name in ("key", "crt"):
        target = "%s/%s.%s" % (path, KEY_NAME, name)
        if os.path.lexists(target):
            os.remove(target)
    os.symlink(os.path.abspath(key), "%s/%s.key" % (path, KEY_NAME))
    run("openssl", "req", "-batch", "-new", "-x509", "-sha256", "-days", "36500", "-subj", "/CN=" + KEY_NAME,
        "-key", key, "-out", "%s/%s.crt" % (path, KEY_NAME))
    return path


def key_bits(key):
    out = run("openssl", "rsa", "-in", key, "-noout", "-text")
    return int(out.split("Private-Key: (")[1].split(" bit")[0])


def its(kernel, address, arch, bits, initramfs=None, fdt=None):
    def image(name, path, kind, extra=""):
        return """
        %s {
            data = /incbin/("%s");
            type = "%s";
            arch = "%s";
            %s
            hash-1 { algo = "sha256"; };
        };""" % (name, path, kind, arch, extra)

    images = image("kernel", kernel, "kernel", 'os = "linux"; compression = "%s"; load = <%s>; entry = <%s>;'
                   % ("gzip" if kernel.endswith(".gz") else "none", address, address))
    parts = ["kernel"]
    if initramfs:
        images += image("ramdisk", initramfs, "ramdisk", 'os = "linux"; compression = "none";')
        parts.append("ramdisk")
    if fdt:
        images += image("fdt", fdt, "flat_dt", 'compression = "none";')
        parts.append("fdt")
    return """/dts-v1/;
/ {
    description = "klex-os boot image";
    #address-cells = <1>;
    images {%s
    };
    configurations {
        default = "klex";
        klex {
            %s
            signature-1 {
                algo = "sha256,rsa%d";
                key-name-hint = "%s";
                sign-images = %s;
            };
        };
    };
};
""" % (images, " ".join('%s = "%s";' % (p, p) for p in parts), bits, KEY_NAME, ", ".join('"%s"' % p for p in parts))


def sign(its_text, out, key, workdir, key_dtb=None):
    """Creates the signed image. Adds the public key to key_dtb, U-Boot then
    refuses every image that is not signed with this key."""
    source = os.path.join(workdir, "fit.its")
    with open(source, "w") as f:
        f.write(its_text)
    extra = ["-K", key_dtb, "-r"] if key_dtb else []
    run("mkimage", "-f", source, "-k", key_dir(key, workdir), *extra, out, cwd=workdir)


def public_key_dtb(key, out, workdir):
    os.makedirs(workdir, exist_ok=True)
    with open(os.path.join(workdir, "key.dts"), "w") as f:
        f.write("/dts-v1/;\n/ { };\n")
    run("dtc", "-O", "dtb", "-p", "8192", "-o", out, os.path.join(workdir, "key.dts"))
    dummy = os.path.join(workdir, "dummy")
    with open(dummy, "wb") as f:
        f.write(b"klex")
    sign(its(dummy, "0", "arm64", key_bits(key)), os.path.join(workdir, "dummy.itb"), key, workdir, out)


def cpio(files, out):
    """newc archive, files: [(name, mode, content)]"""
    data = b""

    def entry(name, mode, content, ino):
        name = name.encode() + b"\0"
        fields = (ino, mode, 0, 0, 1, 0, len(content), 0, 0, 0, 0, len(name), 0)
        head = b"070701" + b"".join(b"%08X" % f for f in fields) + name
        head += bytes(-len(head) % 4)
        return head + content + bytes(-len(content) % 4)

    for i, (name, mode, content) in enumerate(files, 1):
        data += entry(name, mode, content, i)
    data += entry("TRAILER!!!", 0, b"", 0)
    with open(out, "wb") as f:
        f.write(data + bytes(-len(data) % 512))
