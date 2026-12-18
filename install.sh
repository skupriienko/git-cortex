#!/usr/bin/env bash
# Installer for standalone git-cortex package
set -euo pipefail

cd "$(dirname "$0")"
echo "==> Installing git-cortex in editable mode..."
python3 -m pip install --upgrade pip
python3 -m pip install -e .

if command -v cargo >/dev/null 2>&1; then
  echo "==> Building optional Pure Safe Rust microkernel..."
  cargo build --release --manifest-path rust/Cargo.toml
  mkdir -p src/git_cortex/_bin
  cp rust/target/release/git-cortex-rs src/git_cortex/_bin/git-cortex-rs
fi

echo "==> Verifying git-cortex CLI..."
git-cortex --help >/dev/null

echo "==> Installation complete! Run 'git-cortex --help' or 'git-cortex mcp' to get started."
