# Examples

Runnable Python scripts demonstrating `git-cortex` storage, read-only retrieval, lifecycle hooks, and Pure Safe Rust fallback parity live in this directory.

Run any script directly after installing the package (`pip install -e .`):

```bash
python examples/01_basic_memory.py
python examples/02_vault_and_hooks.py
python examples/03_rust_core_fallback.py
```

## Included Scripts

1. [`01_basic_memory.py`](01_basic_memory.py) initializes a temporary `reftable` repository with the `coding` preset, commits a verbatim drawer into `refs/wings/architecture`, rebuilds the ephemeral SQLite cache, and queries it through `ReadOnlyMemoryClient` (`?mode=ro`).
2. [`02_vault_and_hooks.py`](02_vault_and_hooks.py) configures an orbital `VaultRouter` and drives `HookGovernor` across `SessionStart`, `PreInvocation`, `PostToolUse`, and `Stop` lifecycle events inside an isolated temporary directory.
3. [`03_rust_core_fallback.py`](03_rust_core_fallback.py) inspects the active microkernel backend (`backend_info()`) and runs deterministic `compute_fnv1a_hex()` and `compute_simhash64()` hashing across Rust and Python.

## Additional Recipes

For copy-pasteable CLI, Python API, MCP JSON-RPC 2.0, multi-agent note sharding, bi-temporal Knowledge Graph (`as_of`), MemPalace `?mode=ro` migration, 8-format transcript mining, and Pearl Level-3 `do(X)` graft recipes, read [`../docs/EXAMPLES.md`](../docs/EXAMPLES.md) and [`../docs/USAGE_AND_EXAMPLES.md`](../docs/USAGE_AND_EXAMPLES.md).
