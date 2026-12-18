"""Pure Safe Rust microkernel backend check with Python fallback."""

from __future__ import annotations

from git_cortex.rust_core import backend_info, compute_fnv1a_hex, compute_simhash64


def main() -> None:
    print("Backend:", backend_info())
    sample = "cognitive memory over git plumbing"
    print("FNV1a-64:", compute_fnv1a_hex(sample))
    print("SimHash-64:", hex(compute_simhash64(sample)))


if __name__ == "__main__":
    main()
