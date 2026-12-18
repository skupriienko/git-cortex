"""Pure Safe Rust microkernel shim with transparent Python fallback."""

from __future__ import annotations

from typing import Any

from git_cortex.rust_core.fallback import fnv1a_64_hex_py, simhash64_py
from git_cortex.rust_core.worker import call_worker, find_worker_binary


def compute_fnv1a_hex(text: str) -> str:
    """Compute 64-bit FNV-1a hex digest via Rust worker or Python fallback."""
    res = call_worker("fnv1a", text)
    if res is not None and len(res) == 16:
        return res
    return fnv1a_64_hex_py(text)


def compute_simhash64(text: str) -> int:
    """Compute 64-bit SimHash via Rust worker or Python fallback."""
    res = call_worker("simhash", text)
    if res is not None:
        try:
            return int(res, 16)
        except ValueError:
            pass
    return simhash64_py(text)


def backend_info() -> dict[str, Any]:
    """Return active Rust microkernel binary status."""
    binary = find_worker_binary()
    return {
        "backend": "rust_worker" if binary is not None else "python_fallback",
        "worker_path": str(binary) if binary is not None else None,
        "unsafe_code": "forbidden",
    }


__all__ = [
    "backend_info",
    "compute_fnv1a_hex",
    "compute_simhash64",
    "find_worker_binary",
    "fnv1a_64_hex_py",
    "simhash64_py",
]
