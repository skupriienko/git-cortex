# Architecture and Design Rationale

## Core Contradiction and Resolution

AI coding agents face a structural conflict between lossless immutability and synaptic plasticity. External vector and graph databases solve recall at the cost of background daemons, file locks, non-reproducible state, and high RSS footprints. Write-time LLM summarizers reduce context size, yet they silently destroy exact identifiers, stack traces, and design rationale.

`git-cortex` resolves this conflict inside a single self-contained Git repository (`N = 1`) backed by Git `>= 2.45` `reftable` storage:

1. **Immutable Verbatim Engrams (`refs/wings/*`)** store full UTF-8 drawers as content-addressed Git blobs with YAML frontmatter and `INDEX.aaak` pointers. Nothing is summarized away on write, so verbatim restoration remains 100% lossless (`EARS-01`).
2. **Non-Destructive Plasticity (`refs/notes/*`)** attaches append-only, single-line, `cat_sort_uniq`-safe metadata notes to commit or blob SHAs. Cross-wing tunnels (`T:`), FSRS v5 spaced-repetition states (`F:`), bi-temporal knowledge-graph triples (`B:`), epigenetic recall weights (`E:`), Zeigarnik open loops (`Z:`), stigmergic pheromones (`P:`), and Wunderkammer anomalies (`W:`) evolve freely without rewriting a single Wing commit SHA (`EARS-02`).
3. **Ephemeral Read-Only Acceleration (`.git/info/cortex_cache.sqlite3`)** projects Git blobs and notes into an SQLite FTS5 + 2-hop Personalized PageRank + optional `int8` `dense_q8` sidecar. Hot-path reads open this database strictly with `file:...?mode=ro` after confirming non-empty file size, preventing zero-byte database creation and read-path lock contention (`EARS-03`).

## Layer Breakdown

```text
+---------------------------------------------------------------------------------+
|                         GIT-CORTEX v1.0.0 ARCHITECTURE                          |
+---------------------------------------------------------------------------------+
|  1. Git Plumbing (reftable, fast-import, GIT_INDEX_FILE --sparse-index)         |
|     refs/wings/* | refs/notes/* | refs/focus/slot_1..4 | refs/replace/*         |
|                                       |                                         |
|  2. Safety & Causal Gates (gates.py + git-cortex-rs --hook)                     |
|     Gate-0 Secret/PII -> DPLL/Linear SMT -> Barbell 90/10 -> Pearl do(X)        |
|                                       |                                         |
|  3. Pure Safe Rust Microkernel (rust/, #![forbid(unsafe_code)])                 |
|     Stdio NDJSON --worker + 1:1 pure-Python fallback (rust_bridge.py)           |
|     q8_dot_topn | hybrid_recall | ppr_walk | fsrs_batch | smt_solve | causal_do |
|                                       |                                         |
|  4. Ephemeral ?mode=ro Cache & Retrieval (cache.py)                             |
|     SQLite FTS5 BM25 + KMU-2010 + UK/EN Anchors + 2-hop PPR + int8 dense_q8     |
|                                       |                                         |
|  5. Interfaces & Optional Wire Exports (cli.py, mcp_server.py, triad_codec.py)  |
|     20 CLI Subcommands | 19 MCP Tools | markdown|json (opt-in quipu/qloom/syntex)|
+---------------------------------------------------------------------------------+
```

### Pure-Stdlib Python Core (`src/git_cortex/`)

The runtime package declares zero third-party dependencies (`dependencies = []`). Every subprocess call to `git` runs with `shell=False`, explicit argument lists, sanitized environment variables, and bounded timeouts (`CWE-78` and `CWE-400`).

Single-stream `git -c core.fsync=none fast-import` plumbing replaces multi-process `hash-object` + `mktree` + `commit-tree` chains. That change cut sequential `remember` latency at 1,000 drawers by 3.3x to 4.6x, bringing median write time down to `64.46 ms` in `stdlib` mode and `81.00 ms` in `[vectors]` mode.

### Pure Safe Rust Microkernel (`rust/`, `#![forbid(unsafe_code)]`)

`git-cortex-rs` is a standalone binary compiled with `#![forbid(unsafe_code)]` and zero `ctypes`, `cdylib`, or `pyo3` bindings. It runs in two modes:

- Persistent stdio NDJSON worker (`--worker`) guarded by a Python `threading.Lock` and `weakref.finalize` cleanup. It accelerates `q8_load_arena`, `q8_dot_topn`, `hybrid_recall`, `bm25_search`, `ppr_walk`, `fsrs_batch`, `sae_steer`, `smt_solve`, `causal_do`, `operad_verify`, `seal_quipu`, `qd_archive`, and `mcda_ifr`.
- Native Git `reference-transaction` hook (`--hook`), which inspects `prepared` transactions directly in Rust for Gate-0 secret/PII violations, Cowan slot overflow (`> 4`), and `splitIndex`/`sparse-index` mutual exclusion before Git commits any ref update.

If `git-cortex-rs` is absent or disabled, `rust_bridge.py` automatically switches to the 1:1 pure-Python fallback with byte-identical outputs.

### Multi-Agent Concurrency Without External Daemons

Unsharded `git notes` loses `51.0%` of concurrent writes under 8 parallel workers. External SQLite+JSONL stores suffer last-write-wins corruption, and embedded graph daemons introduce crash-recovery spirals.

`git-cortex` isolates concurrent writers onto disjoint note refs (`refs/notes/workers/<worker_id>/<kind>`). During `sleep`, an exclusive `flock` merges all worker shards into canonical `refs/notes/<kind>` via `cat_sort_uniq`, prunes the merged worker refs, evaporates pheromone trails, tombstones expired `[Unverified]` edges, and rebuilds the read-only cache. Under an 8-worker stress harness (`W5`), this design records `0` lost updates.

### Cowan `4 +- 1` Zero-Churn Working-Memory Router

Switching context inside a working tree dirties tracked files and breaks active builds. `git-cortex switch` binds up to four focus slots (`refs/focus/slot_1..4`) to isolated index files (`GIT_INDEX_FILE=.git/info/focus_index_<slot>`) with `--sparse-index`. Slot switches complete in under `2 ms` without modifying a single file on disk.

### Retrieval Fusion and Honest Trade-Offs

Hybrid retrieval combines FTS5 BM25, UTF-8 and KMU-2010 phonetic trigrams, deterministic bilingual `concept_anchors` with 64-bit SimHash pivots, 2-hop Personalized PageRank over tunnel and pheromone edges, and an optional offline `int8` quantized `all-MiniLM-L6-v2` ONNX sidecar (`[vectors]`). Reciprocal Rank Fusion (`k = 60`) merges signals without calling any LLM on write or read.

Two architectural limits remain intentionally documented:

- Multi-turn `LoCoMo` sessions exceed `all-MiniLM-L6-v2`'s `128`-token input window. In `v1.0.0`, full-text `[stdlib]` mode scores `94.65%` R@10 on `LoCoMo`, while `[vectors]` mode reaches `97.20%` R@5 and `99.60%` R@10 on `LongMemEval_S` (`500` questions). Windowed multi-chunk passage pooling is planned to unify both regimes.
- Opt-in wire exports (`--format quipu|qloom|syntex`) remain strictly optional, zero-dependency projections over Markdown and JSON defaults. `SYN-TEX/4.0` headers provide compact `<= 250`-character English symbolic pointers to lossless L2 Git blobs, never lossy text compression.
