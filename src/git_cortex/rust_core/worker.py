"""Subprocess bridge to the Pure Safe Rust ``git-cortex-rs`` microkernel."""

from __future__ import annotations

import json
import os
import subprocess  # nosec B404
from pathlib import Path

_BIN_NAME = "git-cortex-rs"


def find_worker_binary() -> Path | None:
    """Locate packaged or built ``git-cortex-rs`` binary."""
    env_bin = os.environ.get("GIT_CORTEX_RS_BIN", "").strip()
    if env_bin:
        candidate = Path(env_bin).expanduser()
        if candidate.is_file():
            return candidate
    pkg_dir = Path(__file__).resolve().parents[1]
    packaged = pkg_dir / "_bin" / _BIN_NAME
    if packaged.is_file():
        return packaged
    repo_root = pkg_dir.parent.parent
    for rel in (
        Path("rust") / "target" / "release" / _BIN_NAME,
        Path("rust") / "target" / "debug" / _BIN_NAME,
    ):
        cand = repo_root / rel
        if cand.is_file():
            return cand
    return None


def call_worker(op: str, text: str) -> str | None:
    """Invoke ``git-cortex-rs`` safely with explicit argv and bounded timeout."""
    if not text or any(c in text for c in ("\x00",)):
        return None
    binary = find_worker_binary()
    if binary is None:
        return None
    if op == "simhash":
        payload = json.dumps({"op": "simhash64", "text": text})
    elif op == "fnv1a":
        payload = json.dumps({"op": "fnv1a_64", "text": text})
    else:
        return None
    try:
        proc = subprocess.run(  # noqa: S603  # nosec B603
            [str(binary), "--json"],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or not data.get("ok"):
        return None
    val = data.get("result")
    return str(val) if val is not None else None
