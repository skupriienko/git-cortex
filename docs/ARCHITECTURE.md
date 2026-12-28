# Architecture — `git-cortex`

**`git-cortex`** (`v1.1.0`, MIT, `requires-python = ">=3.11"`, `dependencies = []`) is a zero-daemon cognitive memory substrate, attentional working-memory router, and causal synthesis engine built directly on Git `>= 2.45` (`reftable`) plumbing, an ephemeral read-only (`?mode=ro`) SQLite `FTS5` + 2-hop Personalized PageRank + optional `int8` dense vector cache, and a Pure Safe Rust (`#![forbid(unsafe_code)]`) microkernel (`git-cortex-rs`) with 100% pure-Python fallback.

> **Scientific Scope (`SCI-R001`):** `git-cortex` implements falsifiable computational, cryptographic, graph-theoretic, and Pearl Level-3 causal (`do(X)`) mechanisms for memory addressing, attention routing, and synthesis. It makes zero claims of phenomenal consciousness.

## Dual-Plane System Topology

```text
+------------------------------------------------------------------------------+
|                  Client Surfaces (<= 8,000-char ceiling)                     |
|   CLI: git-cortex (20 subcommands)   |   Stdio MCP Server (19 tools)        |
|   Formats: markdown | json | opt-in quipu (QUIPU/2.1) / qloom / syntex      |
+--------------------------------------+---------------------------------------+
                                       |
                                       v
+------------------------------------------------------------------------------+
|                 Python Control Plane (src/git_cortex/)                       |
|   gates.py (Gate-0 11-class secret/PII, Cowan <= 4, Barbell, Pearl do(X))   |
|   models.py (DrawerRecord, note codecs T:/F:/B:/E:/Z:/P:/W:)                |
|   rust_bridge.py (stdio NDJSON dispatch + 1:1 pure-Python fallback)         |
+--------------------+----------------------------------+----------------------+
                     |                                  |
                     v                                  v
+------------------------------------+  +--------------------------------------+
|   Pure Safe Rust Microkernel       |  |   Git >= 2.45 Plumbing (reftable)    |
|   _bin/git-cortex-rs               |  |   refs/wings/<wing> (verbatim UTF-8) |
|   #![forbid(unsafe_code)]          |  |   refs/notes/{tunnels,fsrs,...}      |
|   q8_dot_topn, hybrid_recall,      |  |   refs/notes/workers/<id>/<kind>     |
|   ppr_walk, fsrs_batch,            |  |   refs/focus/slot_1..4               |
|   smt_solve, causal_do,            |  |   .git/hooks/reference-transaction   |
|   operad_verify, --hook            |  |   git -c core.fsync=none fast-import |
+--------------------+---------------+  +------------------+-------------------+
                     |                                     |
                     +------------------+------------------+
                                        v
+------------------------------------------------------------------------------+
|        Ephemeral Read-Only Sidecar (.git/info/cortex_cache.sqlite3)          |
|   Opened strictly ?mode=ro after non-empty size verification                 |
|   SQLite FTS5 BM25 (Porter Unicode61) + KMU-2010 phonetic trigrams           |
|   + UK/EN concept_anchors (64-bit SimHash) + 2-hop PPR + int8 dense_q8 (RRF) |
+------------------------------------------------------------------------------+
```

## Storage & Data Plane Design

### 1. Lossless Verbatim Wing Drawers (`refs/wings/<wing>`)
- Full UTF-8 payloads are stored as immutable Git blobs with YAML frontmatter and `INDEX.aaak` pointers across eight VSM Wings (`architecture`, `codebase`, `decisions`, `incidents`, `operations`, `research`, `security`, `workflows`) or dynamic presets.
- Zero write-time LLM summarization (`$0` write cost, `100%` verbatim restoration).
- Optional `HEAD` code-blob staleness binding lets recall surface drawers whose referenced source file drifted.

### 2. Non-Destructive Append-Only `refs/notes/*` Plasticity
- Seven single-line, `cat_sort_uniq`-safe note grammars evolve graph weights and point-in-time validity without rewriting a single Wing commit SHA:
  - `T:` tunnel edges (cross-wing links)
  - `F:` FSRS v5 spaced-repetition memory states (`R in [0.70, 0.90]` Vygotsky ZPD)
  - `B:` bi-temporal triples (`valid_from`/`valid_to` + `tx_at` for exact `as_of` auditing)
  - `E:` epigenetic relevance weights
  - `Z:` Zeigarnik open loops
  - `P:` pheromone decay trails
  - `W:` Wunderkammer anomalies

### 3. Sharded Multi-Agent Concurrency (`refs/notes/workers/<id>/*`)
- Concurrent agents never mutate shared `git notes` refs directly. Each worker appends to its own disjoint shard under `refs/notes/workers/<id>/<kind>`.
- Exclusive `flock`-locked `sleep` merges worker shards via `cat_sort_uniq`, evaporates pheromones, schedules FSRS v5 ZPD reviews, and validates `MVE-1..MVE-4`.
- Under the `W5` 8-worker concurrency harness, `git-cortex` records **`0` lost updates**, whereas naive unsharded `git notes` loses `49/96` (`51.0%`).

### 4. Cowan `4 +- 1` Zero-Churn Working-Memory Router
- `git-cortex switch` binds up to four attentional slots (`refs/focus/slot_1..4`, `COWAN_MAX_SLOTS = 4`) to isolated `GIT_INDEX_FILE` sparse indices (`--sparse-index`).
- Context switching executes in `< 2 ms` without dirtying a single tracked working-tree file.

### 5. Ephemeral `?mode=ro` Hybrid Retrieval Sidecar
- `.git/info/cortex_cache.sqlite3` is a disposable derived index rebuilt atomically via `os.replace` from immutable Git objects.
- Queries open strictly `?mode=ro` after non-empty size verification, preventing zero-byte database creation hazards and read-path lock contention.
- Reciprocal Rank Fusion (`k = 60`) merges Porter Unicode61 BM25, UTF-8 + KMU-2010 phonetic trigrams, deterministic UK/EN `concept_anchors` (64-bit SimHash), 2-hop Personalized PageRank, and optional offline `int8` quantized `all-MiniLM-L6-v2` vectors (`384 B`/drawer, zero ChromaDB).

### 6. Pure Safe Rust Microkernel (`_bin/git-cortex-rs`) & Fallback
- Communicates over stdio NDJSON (`--worker`) and Git's native `reference-transaction` hook (`--hook`), zero FFI or `ctypes`.
- Accelerates `q8_dot_topn`, `hybrid_recall`, `ppr_walk`, `fsrs_batch`, `smt_solve`, `causal_do`, and `operad_verify`.
- When absent, `src/git_cortex/rust_bridge.py` executes identical pure-Python fallbacks with verified `checksum_parity = true`.

### 7. Optional `[vectors]` Extra & Packaging
- Core installation (`pip install git-cortex`) has `dependencies = []` (pure Python stdlib + Git `>= 2.45`).
- Optional `[vectors]` extra installs `onnxruntime>=1.20`, `tokenizers>=0.20`, and `numpy>=2.0` for offline `int8` `dense_q8` embeddings.
- Package data ships `py.typed`, `hook_fsm.yaml`, `rust_core/py.typed`, and `_bin/git-cortex-rs`.

## Key Source Modules & Symbols

| Module / Path | Primary Responsibility | Key Symbols / Contracts |
| :--- | :--- | :--- |
| `src/git_cortex/cli.py` | 20-subcommand CLI entrypoint | `git_cortex.cli:main` |
| `src/git_cortex/gates.py` | Gate-0 firewall, SMT, Barbell & causal gates | 11 secret/PII patterns, `reference-transaction [prepared]`, `exit 3/4/5/7`, `harm_threshold = 0.25` |
| `src/git_cortex/models.py` | Record schemas & note codecs | `DrawerRecord`, note grammars `T:`, `F:`, `B:`, `E:`, `Z:`, `P:`, `W:` |
| `src/git_cortex/rust_bridge.py` | Stdio NDJSON bridge & Python parity | `q8_dot_topn`, `hybrid_recall`, `ppr_walk`, `fsrs_batch`, `smt_solve`, `causal_do`, `operad_verify` |
| `src/git_cortex/hook_fsm.yaml` | Declarative hook finite-state machine | Guarded `reference-transaction` state transitions |
| `src/git_cortex/_bin/git-cortex-rs` | Pure Safe Rust (`#![forbid(unsafe_code)]`) worker | `--worker`, `--hook` |

## AIAG-VDA FMEA Failure Mode Matrix

| Failure Mode | Potential Effect | Severity | Occurrence | Detection | Mitigation |
| :--- | :--- | :---: | :---: | :---: | :--- |
| Secret or PII committed into memory drawer | Credential leakage in Git history | High | Medium | High | Gate-0 11-pattern scanner at `remember` & `reference-transaction [prepared]` (`exit 3`) |
| Multi-agent `git notes` write collision | Silent data loss (`51.0%` in unsharded baseline) | High | High | High | Disjoint `refs/notes/workers/<id>/*` shards merged under exclusive `flock` in `sleep` |
| Zero-byte or corrupted SQLite sidecar cache | Failed recall or write-lock contention | Medium | Low | High | Ephemeral `?mode=ro` open after size check + atomic `os.replace` rebuild from Git |
| Harmful speculative `refs/replace/*` graft | Corrupted Wing knowledge state | High | Low | High | Taleb `90/10` Barbell cap (`WIP <= 10`) + Pearl `do(X)` counterfactual gate (`exit 7`) |
| `all-MiniLM-L6-v2` 128-token truncation | Lower R@10 on long multi-turn `LoCoMo` sessions | Medium | High | High | `[stdlib]` FTS5 indexes 100% of session text (`94.65%` R@10 vs `87.59%` `[vectors]`) |
| Missing `git-cortex-rs` binary | Broken runtime invocation | Low | Medium | High | Automatic 1:1 pure-Python fallback in `rust_bridge.py` (`checksum_parity = true`) |
| Exceeding `COWAN_MAX_SLOTS = 4` focus slots | Attentional churn / sparse-index conflict | Low | Low | High | DPLL/Linear SMT & `splitIndex`/sparse mutex gate |
| Hook / MCP output exceeding 8,000 chars | Silent harness truncation | Medium | Low | High | Bounded CLI/MCP output ceiling (`<= 8,000` chars) |

## Verification & Quality Gates

- **Type checking:** `mypy --strict` (`python_version = "3.11"`, `strict = true`).
- **Linting:** `ruff` (`select = ["E", "W", "F", "B", "I", "UP", "C901", "S", "PLR0912", "PLR0915", "PTH105", "INP001"]`).
- **Testing:** `pytest` with `addopts = "-W error"`, `hypothesis>=6.100.0`, and `fuzz_long` differential fuzzing marker.
- **Mutation testing:** `mutmut` targeting `src/git_cortex/gates.py` and `src/git_cortex/models.py`.
- **Release baseline:** `v1.0.0` / audited `89d04196` snapshot (`LongMemEval_S` `97.20%` R@5 / `99.60%` R@10 `[vectors]`; `LoCoMo` `94.65%` R@10 `[stdlib]`; `W5` `0` lost updates).
