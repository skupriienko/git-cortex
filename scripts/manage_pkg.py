#!/usr/bin/env python3
"""Package build, lint, type-check, clean, and test runner for git-cortex."""

from __future__ import annotations

import argparse
import shutil
import subprocess  # noqa: S404  # nosec B404
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(cmd: list[str]) -> int:
    proc = subprocess.run(cmd, cwd=str(ROOT), check=False, timeout=600)  # noqa: S603  # nosec B603
    return proc.returncode


def _clean() -> int:
    for rel in ("build", "dist", ".pytest_cache", ".mypy_cache", ".ruff_cache", "htmlcov"):
        target = ROOT / rel
        if target.is_dir():
            shutil.rmtree(target)
    for egg in ROOT.glob("src/*.egg-info"):
        if egg.is_dir():
            shutil.rmtree(egg)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and verify git-cortex package.")
    parser.add_argument(
        "action",
        nargs="?",
        default="verify",
        choices=["lint", "typecheck", "test", "build", "clean", "verify"],
        help="Maintenance task to execute (default: verify).",
    )
    parser.add_argument("--skip-build", action="store_true", help="Skip sdist/wheel build.")
    args = parser.parse_args(argv)

    if args.action == "clean":
        return _clean()

    checks: list[list[str]] = []
    if args.action in {"lint", "verify"} and (ruff := shutil.which("ruff")):
        checks.append([ruff, "check", "src", "tests", "examples"])
    if args.action in {"typecheck", "verify"} and (mypy := shutil.which("mypy")):
        checks.append([mypy, "--strict", "src/git_cortex"])
    if args.action in {"test", "verify"}:
        checks.append([sys.executable, "-m", "pytest", "-W", "error", "-m", "not fuzz_long", "-q"])
    if args.action == "build" or (args.action == "verify" and not args.skip_build):
        checks.append([sys.executable, "-m", "build", "--sdist", "--wheel"])

    for cmd in checks:
        rc = _run(cmd)
        if rc != 0:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
