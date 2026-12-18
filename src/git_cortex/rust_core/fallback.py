"""Pure Python fallbacks matching ``git-cortex-rs`` semantics."""

from __future__ import annotations

import hashlib
import re

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{2,}")


def fnv1a_64_hex_py(text: str) -> str:
    """Compute 64-bit FNV-1a hex digest in pure Python."""
    h = 0xCBF29CE484222325
    for byte in text.encode("utf-8"):
        h ^= byte
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def simhash64_py(text: str) -> int:
    """Compute 64-bit SimHash in pure Python."""
    tokens = _TOKEN_RE.findall(text.lower())
    if not tokens:
        return 0
    weights = [0] * 64
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "little")
        for bit in range(64):
            if (val >> bit) & 1:
                weights[bit] += 1
            else:
                weights[bit] -= 1
    out = 0
    for bit in range(64):
        if weights[bit] > 0:
            out |= 1 << bit
    return out
