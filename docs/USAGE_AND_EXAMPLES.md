# Usage and Examples

See [`../examples/README.md`](../examples/README.md) for runnable Python scripts and [`EXAMPLES.md`](EXAMPLES.md) for copy-pasteable CLI, Python, MCP, migration, and causal-graft recipes.

## Installing `git-cortex`

Install the zero-dependency pure-stdlib package from GitHub or a local checkout:

```bash
pip install "git+https://github.com/skupriienko/git-cortex.git"

# Optional offline dense vector sidecar (int8 quantized ONNX MiniLM, zero ChromaDB)
pip install "git-cortex[vectors]"
```

For local development with test and lint tooling:

```bash
git clone https://github.com/skupriienko/git-cortex.git
cd git-cortex
pip install -e ".[dev]"
```

## Running the Included Python Scripts

Each script creates an isolated temporary directory and cleans up automatically on exit:

```bash
python examples/01_basic_memory.py
python examples/02_vault_and_hooks.py
python examples/03_rust_core_fallback.py
```

## Building and Verifying the Pure Safe Rust Microkernel

Compile the `#![forbid(unsafe_code)]` worker binary once:

```bash
cargo build --release --manifest-path rust/Cargo.toml
cargo test --manifest-path rust/Cargo.toml
```

`RustBridge` automatically discovers `rust/target/release/git-cortex-rs` (or the packaged `_bin/git-cortex-rs` binary). Verify active backend selection with:

```bash
python examples/03_rust_core_fallback.py
git-cortex status --repo /tmp/my-cortex --json
```

To force the 1:1 pure-Python fallback for debugging or parity tests, instantiate `RustBridge(force_fallback=True)` in Python or run without the compiled binary. Both paths produce identical cache checksums (`checksum_parity = true`).

## Selecting Retrieval Mode (`stdlib` vs `[vectors]`)

Choose the mode that fits your workload:

1. Use zero-dependency `[stdlib]` mode when indexing long multi-turn code discussions, exact identifiers, stack traces, or bilingual technical corpora (`LoCoMo` `94.65%` R@10, `50.3 MB` peak RSS, `8.91 ms` query p95 at 1,000 drawers).
2. Install `[vectors]` when querying heavy lexical paraphrases across heterogeneous sessions (`LongMemEval_S` `97.20%` R@5 and `99.60%` R@10, `0` LLM calls on write).

## Connecting an MCP Client

Run `git-cortex mcp --repo /path/to/cortex` to expose all 19 tools over newline-delimited Stdio JSON-RPC 2.0 (`2024-11-05` through `2026-07-28`):

```json
{
  "mcpServers": {
    "git-cortex": {
      "command": "git-cortex",
      "args": ["mcp", "--repo", "/path/to/cortex"]
    }
  }
}
```
