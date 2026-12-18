# Contributing to `git-cortex`

Thank you for helping improve `git-cortex`. Contributions are welcome across the pure-stdlib Python core, the Pure Safe Rust microkernel, benchmarks, and documentation.

## Development Setup

Install the package in editable mode with developer tools, and optionally build the Rust microkernel:

```bash
python -m pip install -e ".[dev]"
cargo build --release --manifest-path rust/Cargo.toml
```

Run the full verification suite before opening a pull request:

```bash
cargo test --manifest-path rust/Cargo.toml
ruff check src tests
mypy --strict src tests
pytest -W error tests
git-cortex mve --suite all --json
```

## Engineering Standards

1. Keep `[project].dependencies` completely empty in `pyproject.toml`. Optional acceleration (such as `[vectors]`) must remain strictly opt-in so zero-dependency installations continue to work offline.
2. Preserve `#![forbid(unsafe_code)]` across every file in `rust/`. The Rust binary communicates strictly over newline-delimited JSON stdio (`--worker`) or Git hook stdin (`--hook`) without FFI or `ctypes`.
3. Maintain 1:1 behavioral parity between `git-cortex-rs` and the pure-Python fallback in `src/git_cortex/rust_bridge.py`. Every new Rust operation requires a matching Python fallback and a differential test.
4. Ensure all five test tiers (`unit`, `integration`, `property`, `fuzz`, and `mutation`) pass under `pytest -W error`.
5. Pass `ruff check src tests` and `mypy --strict src tests` with zero warnings.
6. Respect the `8,000`-character output ceiling (`MAX_OUTPUT_CHARS`) on every CLI subcommand and MCP tool response.
7. Never commit build artifacts, SQLite caches, local filesystem paths, raw benchmark datasets, or real credentials.

## Benchmark & Documentation Integrity

When updating benchmark tables or marketing claims, keep Retrieval Recall (`R@K`, `NDCG@10`, `MRR`) strictly separated from End-to-End LLM QA Accuracy (`J`, `F1`, `EM`). Every external benchmark receipt must record its SHA-256 dataset manifest entry and include `"end_to_end_qa": {"evaluated": false}` unless a generative QA harness was actually executed and audited.
