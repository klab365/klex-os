"""dm-verity hash tree, format version 1 with sha256 and 4 KiB blocks."""
import hashlib
import os

BLOCK = 4096
PER_BLOCK = BLOCK // 32


def append_tree(path, salt):
    """Appends the hash tree to the file. Returns (data blocks, root hash)."""
    size = os.path.getsize(path)
    if size % BLOCK:
        with open(path, "ab") as f:
            f.write(bytes(BLOCK - size % BLOCK))
    blocks = os.path.getsize(path) // BLOCK
    salted = hashlib.sha256(salt)

    def digest(block):
        h = salted.copy()
        h.update(block)
        return h.digest()

    def pack(digests):
        return [b"".join(digests[i:i + PER_BLOCK]).ljust(BLOCK, b"\0") for i in range(0, len(digests), PER_BLOCK)]

    with open(path, "rb") as f:
        level = pack([digest(f.read(BLOCK)) for _ in range(blocks)])
    levels = [level]
    while len(level) > 1:
        level = pack([digest(b) for b in level])
        levels.append(level)

    # The kernel expects the top level first
    with open(path, "ab") as f:
        for level in reversed(levels):
            f.writelines(level)
    return blocks, digest(levels[-1][0]).hex()
