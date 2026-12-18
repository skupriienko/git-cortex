# `git-cortex` Technical Specification Summary (`docs/spec.md`)

**Package Version:** `1.0.0`  
**Storage Engine:** Git `>= 2.45` (`reftable`) + Ephemeral `?mode=ro` SQLite `FTS5`  
**License:** MIT

For the full RFC-grade normative protocol specification, read [`SPECIFICATION.md`](SPECIFICATION.md).

## 1. Overview and Invariants

`git-cortex` stores lossless cognitive memory, associative graphs, and attentional working-memory state inside a single Git repository (`N = 1`) with zero PyPI runtime dependencies (`dependencies = []`).

1. **Lossless Verbatim Storage (`EARS-01`)**: Full UTF-8 payloads live as immutable blobs under `refs/wings/<wing>/drawers/<room>/<drawer_id>.md` alongside `INDEX.aaak` pointers.
2. **Append-Only Plasticity (`EARS-02`)**: Seven single-line `cat_sort_uniq`-safe note prefixes (`T:`, `F:`, `B:`, `E:`, `Z:`, `P:`, `W:`) attach to commit and blob SHAs under `refs/notes/*` without rewriting Wing commits.
3. **Read-Only Cache Safety (`EARS-03`)**: `.git/info/cortex_cache.sqlite3` rebuilds deterministically from Git objects and notes. Hot-path queries verify non-empty file size and open strictly with `file:...?mode=ro`.
4. **Bounded Output (`MAX_OUTPUT_CHARS`)**: Every CLI subcommand and MCP tool caps output at `8,000` characters.
5. **Scientific Scope (`SCI-R001`)**: All mechanisms are falsifiable computational, cryptographic, and causal (`do(X)`) primitives. No claim of phenomenal consciousness is made.

## 2. Git Ref Namespaces and Defaults

1. **Default VSM Wings (`VSM_WINGS`)**: `architecture` (`S5`), `codebase` (`S1`), `decisions` (`S5`), `incidents` (`S3`), `operations` (`S1`), `research` (`S4`), `security` (`S3`), `workflows` (`S2`), plus dynamic slugs under `--preset general|coding|research`.
2. **Six Hall Types (`HallType`)**: `methodological`, `evidentiary`, `formal_isomorphism`, `verification_gate`, `mnemonic_index`, and `algedonic_bypass`.
3. **Working-Memory Focus Slots**: `refs/focus/slot_1` through `refs/focus/slot_4` (`COWAN_MAX_SLOTS = 4`), isolated via `GIT_INDEX_FILE` and `--sparse-index`.
4. **Multi-Agent Worker Shards**: `refs/notes/workers/<worker_id>/<kind>`, merged into canonical `refs/notes/<kind>` via `cat_sort_uniq` during `flock`-locked `sleep`.
5. **Specialized Vaults**: `refs/replace/*` (PO speculative grafts), `refs/attractors/*` (up to 12 standing attractors), `refs/autobiography/*` (Captain's Logbook and Quintus-Locus mod-5 reconciliation), and `refs/wunderkammer/*` (Kuhn anomaly radar).

## 3. Gates, Causal Guards, and Sleep Consolidation

1. **Gate-0 Firewall (`gates.py`, `git-cortex-rs --hook`)**: Blocks private keys, cloud and API tokens, secret assignments, real emails (exempting `@test.local`, `@localhost.localdomain`, and legacy `@example.invalid` / `@test.invalid`), and international phone numbers on `remember` and `reference-transaction [prepared]` (`exit 3`).
2. **DPLL/Linear SMT and Capacity Guards**: Enforces `core.splitIndex` versus `sparse-index` mutual exclusion, `active_focus_slots <= 4` (`exit 5`), Palace ghosting cooldown (`604,800 s`, `exit 4`), and Taleb Barbell caps (`speculative_graft_ratio <= 0.10`, `WIP <= 10`, `exit 7`).
3. **Pearl Level-3 `do(X)` Promotion Gate**: Evaluates structural causal models (`causal_do`) before promoting any `refs/replace/*` graft; blocks promotion if counterfactual harm exceeds `harm_threshold` (`0.25` default, `exit 7`).
4. **NREM/REM Sleep (`sleep.py`)**: Under exclusive `flock`, merges worker shards, evaporates pheromones (`1 - rho`), tombstones `[Inferred]` tunnels older than 7 days, purges grafts older than 14 days, runs `git maintenance` + `--cruft`, rebuilds SQLite cache, and verifies `MVE-1..MVE-4`.

## 4. Retrieval Engine, Microkernel, and Wire Interfaces

1. **Hybrid Recall (`cache.py`)**: Fuses SQLite FTS5 BM25, UTF-8 + KMU-2010 phonetic trigrams, deterministic bilingual `concept_anchors` (64-bit SimHash `qvec`), 2-hop Personalized PageRank, bi-temporal `as_of` filtering, epigenetic modulation, and optional offline `int8` `dense_q8` ONNX MiniLM vectors via RRF (`k = 60`).
2. **Pure Safe Rust Core (`rust/`)**: `#![forbid(unsafe_code)]` binary (`git-cortex-rs`) exposing 13 stdio NDJSON operations (`--worker`) and native Git hook scanning (`--hook`) with 1:1 Python fallback.
3. **Interfaces**: 20 CLI subcommands (`git-cortex`), 19 Stdio JSON-RPC 2.0 MCP tools (`git-cortex mcp`), exit codes `0` and `2..8`, and opt-in zero-dependency `--format markdown|json|quipu|qloom|syntex` exports.
