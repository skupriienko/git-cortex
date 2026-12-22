# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] - 2026-12-22

- Release v1.1.0: synchronize manifests, verify quality/security gates, and prepare sterile release candidate.

## [Unreleased]

## [1.0.1] - 2026-12-22

- Synchronize pyproject.toml, rust/Cargo.toml, and git_cortex.__version__ to 1.0.1, verify py.typed wheel packaging and Rust microkernel tests, and align Forge release metadata.

## [1.0.0] - 2026-12-18

### Added
- **Zero-Dependency Cognitive Memory Substrate on Git Plumbing:** Verbatim UTF-8 drawers in immutable `refs/wings/*` using Git `>= 2.45` (`reftable`), single-stream `git fast-import` plumbing (`commit_drawer`, `commit_drawers_batch`), `INDEX.aaak` pointer tables, and single-line `cat_sort_uniq`-safe plastic notes (`T:`, `F:`, `B:`, `E:`, `Z:`, `P:`, `W:`) under `refs/notes/*`.
- **Ephemeral Read-Only SQLite Projection (`?mode=ro`) & Hybrid Retrieval:** Reconstructible `.git/info/cortex_cache.sqlite3` combining FTS5 BM25 (`porter unicode61`), UTF-8/KMU-2010 phonetic trigrams, deterministic bilingual UK/EN concept anchors (`>= 500` pairs) + 64-bit SimHash (`qvec`), 2-hop Personalized PageRank (`ppr_walk`), bi-temporal `as_of` point-in-time queries, relative date anchoring (`--question-date`), epigenetic weight modulation, and code-blob staleness tracking (`source_path`, `source_blob_sha`, `SearchHit.stale`).
- **Optional Offline `[vectors]` Extra (Zero ChromaDB):** Symmetric `int8` quantized 384-dim embeddings (`dense_q8`) using offline ONNX `all-MiniLM-L6-v2` + `tokenizers` (`ORT_ENABLE_ALL`, SHA-256 query LRU cache, Reciprocal Rank Fusion `k=60`) with `dependencies = []` preserved for core installs.
- **Pure Safe Rust (`#![forbid(unsafe_code)]`) Microkernel (`git-cortex-rs`):** Zero-crate-dependency stdio NDJSON `--worker` (`bm25_search`, `hybrid_recall`, `fsrs_batch`, `ppr_walk`, `sae_steer`, `smt_solve`, `causal_do`, `operad_verify`, `seal_quipu`, `qd_archive`, `mcda_ifr`, `q8_load_arena`, `q8_dot_topn`) plus native `--hook` `reference-transaction` enforcement and 1:1 pure-Python fallback.
- **Safety, Concurrency, and Causal Governance:** 11-pattern Gate-0 secret/PII firewall (`EXIT_GATE0_BLOCK = 3`), idempotent `scrub_secrets_and_pii`, Cowan `4 +- 1` zero-churn working-memory focus slots (`GIT_INDEX_FILE` sparse indices, `EXIT_WIP_LIMIT = 5`), embedded DPLL/Linear SMT solver, Palace ghosting cooldown (`EXIT_GHOSTING_COOLDOWN = 4`), Taleb Barbell graft budgets, Pearl Level-3 `do(X)` counterfactual harm gate (`EXIT_FILTER_OR_CAUSAL_BLOCK = 7`), disjoint multi-agent note shards (`refs/notes/workers/<id>/*`), `flock`-locked NREM/REM `sleep` consolidation, and automated `MVE-1..MVE-4` falsification probes.
- **20-Subcommand CLI, 19-Tool Stdio MCP Server & Standalone Library Modules:** Full CLI (`git-cortex`) and newline-delimited JSON-RPC 2.0 MCP server (`git-cortex mcp`) with `<= 8,000` char output bounds, standalone `ReadOnlyMemoryClient`, `VaultRouter`, `HookGovernor` (backed by bundled `hook_fsm.yaml`), `CapsuleGatewayAdapter`, `?mode=ro` MemPalace keyset migrator (`migrate mempalace`), 8-format conversation + `.gitignore`-aware codebase miner (`mine`), and opt-in zero-dependency Triad wire projections (`--format quipu|qloom|syntex`).
- **Reproducible Benchmarks & Documentation Suite:** Audited retrieval benchmark suite (`benchmarks/run_competitor_benchmarks.py`, `benchmarks/BENCHMARKS.md`, and `v032_*.json` baseline receipts enforcing the Retrieval Recall vs. End-to-End LLM QA Epistemic Firewall), normative `docs/SPECIFICATION.md` (Profiles A–D, EBNF grammars, and golden/negative vectors), `docs/EXAMPLES.md`, `docs/USAGE_AND_EXAMPLES.md`, `docs/ARCHITECTURE_AND_RATIONALE.md`, `SKILL.md`, and runnable scripts in `examples/`.

### Security & Hardening
- Zero `shell=True` subprocess calls (`CWE-78`), strict CWE-22 path containment on CLI `--file`/`--out` arguments, CWE-601 redirect blocking on loopback HTTP probes, `MAX_JSON_DEPTH = 256` parser guard in Rust, constant-time HMAC-SHA256 verification for `.bwiop.json` operad capsules, and `T3` taint containment blocking private records from `T0..T2` exports.
