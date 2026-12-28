# git-cortex

[![Version: 1.0.0](https://img.shields.io/badge/version-1.0.0-blue.svg)](CHANGELOG.md)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Dependencies: 0 (pure stdlib)](https://img.shields.io/badge/dependencies-0%20(pure%20stdlib)-10b981.svg)](#installation)
[![Rust: #![forbid(unsafe_code)]](https://img.shields.io/badge/rust-%23!%5Bforbid(unsafe_code)%5D-orange.svg)](#architecture)
[![Code Style: Ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)](https://github.com/astral-sh/ruff)
[![Types: Mypy Strict](https://img.shields.io/badge/types-mypy%20strict-blue.svg)](https://mypy-lang.org/)

**`git-cortex`** is a zero-daemon, zero-PyPI-dependency cognitive memory, attentional working-memory router, and causal synthesis engine built directly on Git `>= 2.45` (`reftable`) plumbing, an ephemeral read-only (`?mode=ro`) SQLite `FTS5` + 2-hop Personalized PageRank + optional `int8` dense vector cache, and a Pure Safe Rust (`#![forbid(unsafe_code)]`) microkernel with 100% pure-Python fallback.

> **Scientific Scope (`SCI-R001`):** `git-cortex` implements falsifiable computational, cryptographic, graph-theoretic, and Pearl Level-3 causal (`do(X)`) mechanisms for memory addressing, attention routing, and synthesis. It makes zero claims of phenomenal consciousness.

---

## The Problem
External memory servers demand background daemons, burn LLM tokens on every write, and drop exact code identifiers through lossy extraction.

## Quickstart

See the sections below for `git-cortex` operational details.

## Why git-cortex Is #1 — Unique Capabilities No Competitor Combines

External memory servers demand background daemons, burn LLM tokens on every write, and drop exact code identifiers through lossy extraction. Across 19 evaluated AI and coding-agent memory systems, `git-cortex` is the only architecture uniting these ten deterministic mechanisms inside one self-contained Git repository (`N = 1`):

1. **Lossless `N = 1` Git `reftable` Verbatim Blobs (`refs/wings/*`)** — Full UTF-8 payloads live as immutable Git blobs with YAML frontmatter and `INDEX.aaak` pointers across eight VSM Wings (`architecture`, `codebase`, `decisions`, `incidents`, `operations`, `research`, `security`, `workflows`) or dynamic presets. Nothing is summarized away on write (`$0` write LLM cost, `100%` verbatim restoration).
2. **Non-Destructive Append-Only `refs/notes/*` Plasticity** — Seven single-line, `cat_sort_uniq`-safe note grammars (`T:` tunnels, `F:` FSRS v5, `B:` bi-temporal triples, `E:` epigenetics, `Z:` Zeigarnik loops, `P:` pheromones, `W:` Wunderkammer anomalies) evolve graph weights and point-in-time validity without rewriting a single Wing commit SHA.
3. **Ephemeral `?mode=ro` SQLite `FTS5` + 2-Hop PPR + Offline `int8` `dense_q8` RRF** — `.git/info/cortex_cache.sqlite3` rebuilds deterministically from Git objects and opens strictly read-only after non-empty size verification, preventing zero-byte database hazards and read-path lock contention. Reciprocal Rank Fusion (`k = 60`) merges Porter Unicode61 BM25, UTF-8 + KMU-2010 phonetic trigrams, deterministic UK/EN `concept_anchors` (64-bit SimHash), 2-hop Personalized PageRank, and optional offline `int8` quantized `all-MiniLM-L6-v2` vectors (`384 B`/drawer, zero ChromaDB).
4. **Pure Safe Rust (`#![forbid(unsafe_code)]`) Microkernel with 100% Python Fallback** — `git-cortex-rs` accelerates `q8_dot_topn`, `hybrid_recall`, `ppr_walk`, `fsrs_batch`, `smt_solve`, `causal_do`, `operad_verify`, and native Git `reference-transaction` hooks (`--hook`) over stdio NDJSON with zero FFI or `ctypes`. When absent, `rust_bridge.py` runs identical pure-Python fallbacks with verified cache checksum parity.
5. **Cowan `4 +- 1` Zero-Churn Working-Memory Router (`< 2 ms`)** — `git-cortex switch` binds up to four attentional slots (`refs/focus/slot_1..4`) to isolated `GIT_INDEX_FILE` sparse indices (`--sparse-index`), switching agent context in under `2 ms` without dirtying a single tracked working-tree file.
6. **Single-Stream `git fast-import` Plumbing (`64.46 ms` p50 Writes)** — Batching blob, tree, and commit emission over `git -c core.fsync=none fast-import` cuts sequential `remember @ 1,000` drawers p50 by 3.3x to 4.6x (`64.46 ms` in `stdlib`, `81.00 ms` in `[vectors]`).
7. **Sharded Multi-Agent `refs/notes/workers/<id>/*` Concurrency (`0` Data Loss)** — Parallel agents write to disjoint worker shards instead of colliding on shared `git notes`. Under an 8-worker concurrency harness (`W5`), `git-cortex` records `0` lost updates compared to `51.0%` silent data loss on naive unsharded `git notes`.
8. **Gate-0 Firewall + Pearl Level-3 `do(X)` Causal Gate + FSRS v5 ZPD Sleep** — Eleven deterministic secret/PII scanners block leaks at `remember` and Git `reference-transaction [prepared]` (`exit 3`). Speculative `refs/replace/*` grafts obey Taleb `90/10` Barbell caps (`WIP <= 10`) and require Pearl `do(X)` counterfactual harm clearance (`harm_threshold = 0.25`, `exit 7`) before Wing promotion. Exclusive `flock`-locked `sleep` merges worker shards via `cat_sort_uniq`, evaporates pheromones, schedules Vygotsky ZPD (`R in [0.70, 0.90]`) FSRS reviews, and validates `MVE-1..MVE-4`.
9. **Read-Only `?mode=ro` Keyset MemPalace Migrator + 8-Format Transcript Miner** — `migrate mempalace` imports legacy SQLite vaults strictly `?mode=ro` using keyset pagination (`WHERE rowid > last_id`) with `--pii-policy redact|quarantine_t3`. `mine` ingests `claude_code`, `codex`, `gemini_cli`, `agy_transcript`, `claude_ai`, `chatgpt`, `slack`, `markdown`, and `.gitignore`-aware codebases via incremental JSONL byte cursors.
10. **Opt-In Zero-Dependency Triad Wire Exports (`QUIPU/2.1`, `QLOOM/2.0`, `SYN-TEX/4.0`)** — Plain Markdown and JSON remain universal defaults (`dependencies = []`). Passing `--format quipu|qloom|syntex` emits SHA-256 sealed tabular ledgers, Kahn-DAG Bernstein-disjoint swarm schedules, or bounded `<= 250`-character English symbolic L0/L1 headers pointing into lossless L2 Git blobs (never lossy text compression).

---

## Architecture

See [docs/SPECIFICATION.md](docs/SPECIFICATION.md), [docs/ARCHITECTURE_AND_RATIONALE.md](docs/ARCHITECTURE_AND_RATIONALE.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and [docs/COMPETITIVE_RESEARCH.md](docs/COMPETITIVE_RESEARCH.md) for formal contracts, FMEA controls, and design rationale.

```text
  Git >= 2.45 Plumbing (reftable, fast-import, refs/wings/*, refs/notes/*, refs/focus/slot_1..4)
        |
        +--> Gate-0 & DPLL/Linear SMT (.git/hooks/reference-transaction [prepared], exit 3/4/5/7)
        |      |-- 11 Secret/PII patterns | Cowan <= 4 | splitIndex/sparse mutex | Pearl do(X)
        |
        +--> git-cortex-rs --worker / --hook (#![forbid(unsafe_code)], 1:1 pure-Python fallback)
        |      |-- q8_dot_topn | hybrid_recall | ppr_walk | fsrs_batch | smt_solve | causal_do
        |
        +--> .git/info/cortex_cache.sqlite3 (?mode=ro on reads, atomic os.replace rebuild)
        |      |-- FTS5 BM25 + KMU-2010 + UK/EN concept_anchors + 2-hop PPR + int8 dense_q8 (RRF)
        |
        +--> Interfaces (<= 8,000 chars output ceiling)
               |-- 20 CLI Subcommands | 19 Stdio MCP Tools | markdown|json (opt-in quipu/qloom/syntex)
```

### Core Primitives Summary

| Primitive | Storage / API Anchor | What It Is and Why It Matters |
| :--- | :--- | :--- |
| **Verbatim Wing Drawers** | `refs/wings/<wing>`, `DrawerRecord` | Immutable UTF-8 blobs with YAML frontmatter, `INDEX.aaak` pointers, and optional `HEAD` code-blob staleness binding. Zero lossy write-time summarization. |
| **Single-Line Notes** | `refs/notes/{tunnels,fsrs,bitemporal,...}` | Seven `cat_sort_uniq`-safe record grammars (`T:`, `F:`, `B:`, `E:`, `Z:`, `P:`, `W:`) enabling non-destructive plasticity without rewriting Wing commit SHAs. |
| **Worker Note Shards** | `refs/notes/workers/<id>/<kind>` | Disjoint per-worker Git refs eliminating multi-agent race conditions; merged atomically under `flock` during `sleep`. |
| **Cowan Focus Slots** | `refs/focus/slot_1..4`, `switch` | Isolated `GIT_INDEX_FILE` + `--sparse-index` context pointers switching in `< 2 ms` with zero working-tree churn (`COWAN_MAX_SLOTS = 4`). |
| **Ephemeral `?mode=ro` Cache** | `.git/info/cortex_cache.sqlite3` | Disposable SQLite `FTS5` + `concept_anchors` + `tunnel_edges` + `dense_q8` sidecar opened strictly read-only on queries (`checksum_parity = true`). |
| **Bitemporal Knowledge Graph** | `kg add\|query\|timeline\|invalidate` | Append-only triples carrying both valid time (`valid_from`/`valid_to`) and transaction time (`tx_at`) for exact `as_of` point-in-time auditing. |
| **Gate-0 & Causal Guards** | `gates.py`, `brainstorm --mode po` | Deterministic 11-class secret/PII firewall, DPLL/Linear SMT checks, Taleb `90/10` Barbell limits, and Pearl Level-3 `do(X)` counterfactual harm gating. |
| **FSRS v5 ZPD Sleep & MVE** | `sleep`, `mve --suite all` | Exclusive `flock` maintenance merging shards, evaporating pheromones, scheduling `R in [0.70, 0.90]` reviews, and proving `MVE-1..MVE-4`. |
| **Migrators & Miners** | `migrate mempalace`, `mine` | Read-only `?mode=ro` keyset MemPalace importer and incremental 8-format conversation + `.gitignore` codebase miner with PII redaction. |
| **Opt-In Triad Exports** | `--format quipu\|qloom\|syntex` | Zero-dependency `QUIPU/2.1` tables, `QLOOM/2.0` Kahn-DAG swarm schedules, and English `SYN-TEX/4.0` L0/L1 symbolic headers over L2 Git blobs. |

---

## Competitive Comparison Matrix

See the sections below for `git-cortex` operational details.

| Dimension | `git-cortex` | Ad-hoc Scripts | Heavyweight Platforms | Manual Workflow |
| :--- | :---: | :---: | :---: | :---: |
| Offline deterministic execution | Yes | Partial | No (cloud/JVM) | No |
| Zero heavyweight runtime deps | Yes | Yes | No | N/A |
| Structured verification / tests | Yes | Rarely | Complex setup | Error-prone |
| Local CI / reproducible output | Yes | Unreliable | Vendor-locked | Manual |

## Empirical Benchmarks and Honest 19-Competitor Matrix

> **Epistemic Metric Firewall (`EARS-36`):** Every table below strictly separates **Retrieval Recall** (`R@5`, `R@10`, `NDCG@10`) from **End-to-End LLM QA Accuracy** (`J`, `F1`, `EM`). All `git-cortex` external benchmark receipts record `"end_to_end_qa": {"evaluated": false}` and were audited on the frozen `v0.3.2` release-candidate snapshot (`89d04196`) promoted into `v1.0.0`. Retrieval recall verifies whether the gold session entered top-$K$ context; it is never equated with generative LLM answer accuracy (such as Mastra, Hindsight, Zep, or Mem0 QA scores).

### Headline Results (`v1.0.0` / Audited `89d04196` Baseline, `$0` Write LLM Cost, `0` Daemons)

| Benchmark / Probe | `[stdlib]` (`dependencies = []`) | `[vectors]` (offline ONNX `int8`) | Key Reference / Scope Caveat |
| :--- | :--- | :--- | :--- |
| **`LongMemEval_S` (`500q`, `23,867` sessions)** | `90.80%` R@5 / `93.00%` R@10 (`NDCG@10 0.8009`) | **`97.20%` R@5 / `99.60%` R@10** (`498/500`, `NDCG@10 0.8796`) | Beats MemPalace raw `96.6%` R@5; `100%` R@10 on 5/6 categories |
| **`LoCoMo` (`1,986q` / `1,982` w/ evidence)** | **`94.65%` R@10** (`88.75%` R@5, `p95 12.30 ms`) | `87.59%` R@10 (`78.61%` R@5, `p95 13.70 ms`) | Beats MemPalace `hybrid_v5` `88.9%` R@10 by `+5.75 pp`; see 128-tok MiniLM caveat below |
| **Warm `MVE-2` (`1k` drawers, `200q`, `top_k=5`)** | `< 15 ms` (`checksum_parity = true`) | **`6.94 ms` p95** (Rust) / **`11.09 ms` p95** (Python) | Full ONNX `dense_q8` enabled, zero ChromaDB |
| **Seq `remember @ 1k` p50 (`fast-import`)** | **`64.46 ms`** | **`81.00 ms`** | 3.3x-4.6x faster than multi-process plumbing |
| **`W6` Query p95 @ `1k` / Peak RSS (`VmHWM`)** | **`8.91 ms`** / **`50.32 MB`** | `25.58 ms` (`top_k=10` arena) / `308.37 MB` | MemPalace `3.12.0`: `465.07 ms` p95 / `810.88 MB` RSS |
| **`W5` 8-Worker Concurrency Data Loss** | **`0` lost** | **`0` lost** | Naive unsharded `git notes`: `49/96` (`51.0%`) lost |

**Honest Mode-Split and Latency Caveats:** Multi-turn `LoCoMo` session drawers exceed `all-MiniLM-L6-v2`'s `128`-token input window, truncating mid-session and late-session turns in `[vectors]` (`87.59%` R@10) while `[stdlib]` indexes 100% of every session's text (`94.65%` R@10). Conversely, `[vectors]` lifts lexical paraphrases on `LongMemEval_S` (`97.20%` R@5 / `99.60%` R@10). Sub-15 ms recall holds on warm `MVE-2` (`6.94 ms` Rust / `11.09 ms` Python) and `[stdlib]` `W6` (`8.91 ms`), whereas single-pass `W6` 1k `[vectors]` at `top_k=10` measures `25.58 ms` p95 due to per-query ONNX inference overhead (`~11-18 ms`). Full per-category tables and SHA-256 dataset pins live in [benchmarks/BENCHMARKS.md](benchmarks/BENCHMARKS.md).

### 19-Competitor Market Comparison (`2025-2027`)

| # | System | Architecture & Storage | Retrieval Recall (`R@K`) | End-to-End LLM QA (`J`/`F1`) | Write Cost / Daemons | Native Git / Security & Concurrency |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **`git-cortex v1.0.0`** | Git `reftable` + `?mode=ro` SQLite `FTS5`/PPR/`dense_q8` + Safe Rust | **LongMemEval `97.2%` R@5 / `99.6%` R@10** (`vec`); **LoCoMo `94.65%` R@10** (`std`) | `evaluated: false` *(separated)* | **`$0`** / **`0`** | Native Git, Gate-0 PII, Pearl `do(X)`, `0` 8-worker loss |
| **2** | **MemPalace (`3.12`)** | ChromaDB HNSW + ONNX MiniLM + SQLite KG | LongMemEval `96.6%` raw / `98.4%` held-out; LoCoMo `88.9%` `hybrid_v5` | Not published | `$0` *(opt. Haiku)* / Embedded | None; `811 MB` RSS, HNSW corruptions, unlocked MCP writes |
| **3** | **Mem0 / OpenMemory** | Qdrant + Neo4j/Memgraph + LLM extraction | ConvoMem `30-45%` (`arXiv:2511.10523`) | LoCoMo `66.88%`/`68.44%` $J$ | High / Vector+Graph | None; lossy write extraction, async races |
| **4** | **Zep / Graphiti** | Bitemporal KG (Neo4j / FalkorDB / Neptune) | Hybrid vector + BM25 + BFS | DMR `94.8%`; LongMemEval `71.2%` | Very High / Graph DB | None; heavy daemon, historical `group_id` race |
| **5** | **Letta / `MemFS`** | Postgres+`pgvector` or Git Markdown `MemFS` | Not published separately | DMR `93.4%`; LoCoMo `74.0%` | Mod-High / Server or Git | `MemFS` in Git; no static Gate-0 secret scanner |
| **6** | **Supermemory / ASMR** | Postgres (`pgvector`) + Cloudflare Workers/DO | ~`95%+` vendor claim | LongMemEval `81.6-85.2%` (`ASMR` ~`99%` exp.) | High-Extreme / Cloud | None; `ASMR` 8-12 agent passes unviable in prod |
| **7** | **Mastra Obs. Memory** | Observer + Reflector in-context log | N/A (in-context buffer) | LongMemEval `94.87%` (`GPT-5-mini`) | Moderate / Thread DB | None; multi-session ceiling `~87.2%`, base64 spirals |
| **8** | **Cognee** | Poly-store (`LanceDB`/`Qdrant` + `Ladybug`/`Neo4j`) | HotpotQA `~0.63-0.65` F1 | LoCoMo `~90.7-91.3%` (self-rep.) | High / Poly-store | None; `30+` deps, Neo4j OOM issues |
| **9** | **LangMem** | LangGraph `BaseStore` (`PostgresStore`) | Not published | LoCoMo `58.10%` $J$ (`arXiv:2504.19413`) | High / Postgres | None; async `MemoryStoreManager` update races |
| **10** | **Hindsight** | 4-network Postgres+`pgvector` (TEMPR/CARA) | Fused in pipeline | LongMemEval `91.4%`; LoCoMo `89.61%` | High / Postgres | IDE hooks only; irreversible embedding dim lock-in |
| **11** | **HippoRAG 2** | `python-igraph` + offline OpenIE KG + PPR | MuSiQue `74.7%` R@5; 2Wiki `90.4%` R@5 | Multi-hop F1/EM | High / Static index | None; single-process research pipeline |
| **12** | **Beads** | Dolt (Git-for-SQL) task DAG (`bd ready`) | SQL DAG queries | N/A | `$0` / Dolt server | `refs/dolt/data`; connection spirals & journal crashes |
| **13** | **Entire CLI** | `refs/entire/checkpoints/*` + commit trailers | Transcript search | N/A | `$0` / Local index | Native Git; shell `rm`/`mv` blind spots, no Gate-0 |
| **14** | **git-ai** | Rust Git extension (`refs/notes/ai`) | Deterministic line-blame | N/A | `$0` / Optional daemon | Native Git; web squash-merge drops attribution |
| **15** | **Basic Memory** | Local Markdown + SQLite `FTS5`/`sqlite-vec` | Hybrid `FTS5` + `sqlite-vec` RRF | Not published | `$0` / Local SQLite | Loose; concurrent MCP `config.json` races |
| **16** | **git-notes-memory / subcog** | `refs/notes/mem` + `sqlite-vec` / Rust `subcog` | Self-reported dogfooding | Not published | `$0` / Local SQLite | Native Git; multi-writer note merge conflicts |
| **17** | **GitMem (`gitmem-mcp`)** | `.gitmem/` directory (scars/wins/decisions) | Self-reported (`~3 s` recall) | Not published | Low / Local dir | Dir only; no formal CAS or multi-writer locking |
| **18** | **Aider RepoMap** | Tree-sitter AST + PPR (`1,024`-token budget) | Code-symbol packing | Depends on LLM | `$0` / Ephemeral cache | Read-only; stateless, no episodic/bitemporal memory |
| **19** | **Sourcegraph SCIP / code-review-graph** | Compiler Protobuf / Tree-sitter SQLite | 100% symbol / `8.2x` token cut | N/A | `$0` / Indexer | Commit-linked; no episodic or bitemporal memory |

---

## Installation

`git-cortex` requires **Python 3.11+**, **Git `>= 2.45`** (`reftable`), and **zero third-party runtime dependencies**.

```bash
# Install zero-dependency pure-stdlib package from GitHub
pip install "git+https://github.com/skupriienko/git-cortex.git"

# Optional offline dense semantic vectors (int8 quantized ONNX MiniLM, zero ChromaDB)
pip install "git+https://github.com/skupriienko/git-cortex.git#egg=git-cortex[vectors]"

# Or clone locally and build the Pure Safe Rust microkernel (#![forbid(unsafe_code)])
git clone https://github.com/skupriienko/git-cortex.git
cd git-cortex
pip install -e .
cargo build --release --manifest-path rust/Cargo.toml
```

---

## Quick Python API

```python
import tempfile
from pathlib import Path

from git_cortex import (
    DrawerRecord,
    GitPlumbing,
    HallType,
    ReadOnlyMemoryClient,
    rebuild_cache,
)

with tempfile.TemporaryDirectory() as tmp:
    repo = Path(tmp) / "memory-vault"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo(preset="coding")

    commit_sha, blob_sha = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="arch-001",
            wing="architecture",
            hall=HallType.METHODOLOGICAL,
            room="storage",
            content="SQLite ?mode=ro sidecar keeps hot-path recall non-mutating.",
            aaak_cue="STORAGE:READONLY",
        )
    )
    rebuild_cache(plumbing)

    client = ReadOnlyMemoryClient(repo)
    hits = client.search("read-only sidecar", top_k=3)
    assert hits and hits[0].drawer_id == "arch-001"
```

---

## Quick CLI Usage

```bash
# 1. Initialize a reftable vault with wings, exclude rules, and Gate-0 hooks
git-cortex init --path /tmp/my-cortex --preset coding --json

# 2. Store a verbatim memory drawer with Gate-0 verification
git-cortex remember --repo /tmp/my-cortex \
  --wing architecture --room storage --hall evidentiary \
  --aaak "STORAGE:REFTABLE" \
  --why "Separate immutable Git blobs from ephemeral ?mode=ro SQLite projections." \
  --content "Single-stream git fast-import cuts sequential remember latency by 3.3x-4.6x." \
  --json

# 3. Bind Cowan working-memory slot 1 (< 2 ms, zero working-tree churn) and query
git-cortex switch --repo /tmp/my-cortex --slot 1 --wing architecture --room storage --json
git-cortex tunnel walk --repo /tmp/my-cortex "fast-import remember latency" --hops 2 --json

# 4. Track point-in-time facts in the bi-temporal Knowledge Graph
git-cortex kg add --repo /tmp/my-cortex \
  --subject "edge-api" --predicate "db" --object "postgres-17" \
  --valid-from "2026-06-01T00:00:00Z" --json
git-cortex kg query --repo /tmp/my-cortex "edge-api" --as-of "2026-12-01T00:00:00Z" --json

# 5. Migrate MemPalace strictly read-only or mine 8 conversation formats
git-cortex migrate mempalace --repo /tmp/my-cortex --source ~/.mempalace --pii-policy redact --dry-run --json
git-cortex mine --repo /tmp/my-cortex ./transcripts --preset coding --pii-policy redact --dry-run --json

# 6. Consolidate worker shards under exclusive flock and run MVE-1..MVE-4 probes
git-cortex sleep --repo /tmp/my-cortex --json
git-cortex mve --repo /tmp/my-cortex --suite all --json
```

---

## Git 2.98 & Git 3.0+ Readiness (`SHA-256`, `reftable`, `safe.bareRepository=explicit`)

`git-cortex` is architected for the upcoming **Git 3.0** breaking defaults announced alongside Git 2.98:

- **Dual SHA-1 (40-hex) & SHA-256 (64-hex) Object Formats:** Initialize native Git 3.0 SHA-256 vaults today (`git-cortex init --object-format sha256 --reftable` or `GIT_CORTEX_OBJECT_FORMAT=sha256`). All `INDEX.aaak` blob hashes, `Blob-SHA` trailers, code-mining bindings, palace empty-tree resets, and Rust Gate-0 checks work identically in 40-hex and 64-hex repositories.
- **Reftable-Native Reference Storage & In-Place Upgrade:** Defaults to `--ref-format=reftable` with zero direct `.git/refs/` filesystem dependency, plus one-command in-place migration via `git refs migrate --ref-format=reftable` + `git refs verify`.
- **`safe.bareRepository = explicit` Compliance:** Both Python `GitPlumbing` and the Pure Safe Rust `git-cortex-rs --hook` binary pass explicit `--git-dir` on bare repositories and resolve `.git` worktree pointers cleanly.
- **Git 2.98 Optimizations & Operational Resilience:** Enables `transfer.connectivityCheck=auto` and `fetch.writeCommitGraph=true` on init, audits `hook.<event>.enabled=false` and removed Git 3.0 artifacts (`info/grafts`, `branches/`, `remotes/`), insulates internal plumbing writes from global GPG/SSH signing hangs (`-c commit.gpgsign=false -c tag.gpgSign=false`), retries transient ref-lock contention, and transparently self-heals corrupted ephemeral SQLite caches from immutable Git plumbing truth.

```bash
# Audit current vault against Git 2.98 / Git 3.0 BreakingChanges
git-cortex status --repo /tmp/my-cortex --json

# Initialize a Git 3.0-native SHA-256 + reftable vault today
git-cortex init --path /tmp/my-cortex-git3 --object-format sha256 --reftable --preset coding --json

# Upgrade an existing files-backed vault in-place to reftable
git-cortex migrate --repo /tmp/my-cortex --reftable-in-place --json

# Losslessly migrate a SHA-1 vault (drawers, wings, tunnels, FSRS, attractors, logbooks) to SHA-256 + reftable
git-cortex migrate --repo /tmp/my-cortex --to-git3 /tmp/my-cortex-sha256 --object-format sha256 --json
```

---

## Multi-Agent Sharding and Causal Graft Gating

Parallel coding agents write associative tunnels onto disjoint worker shards (`refs/notes/workers/<id>/*`), avoiding the `51.0%` lost-update hazard measured on unsharded `git notes`, and promote speculative `refs/replace/*` grafts only after Pearl `do(X)` harm clearance:

```bash
# 1. Parallel workers write disjoint note shards (0 data loss across 8 workers)
git-cortex tunnel link --repo /tmp/my-cortex "$SHA_A" "$SHA_B" \
  --hall methodological --boundary "reftable-cas" --worker-id worker-a --json &
git-cortex tunnel link --repo /tmp/my-cortex "$SHA_B" "$SHA_C" \
  --hall verification_gate --boundary "mve-parity" --worker-id worker-b --json &
wait

# 2. Merge worker shards via cat_sort_uniq under exclusive flock and rebuild ?mode=ro cache
git-cortex sleep --repo /tmp/my-cortex --json

# 3. Promote a speculative PO graft only if Pearl do(X) counterfactual harm <= 0.25
git-cortex brainstorm --repo /tmp/my-cortex --mode po \
  --promote-graft "$GRAFT_OID" --wing architecture --harm-threshold 0.25 \
  --scm-json '[{"id":"fast_import","value":1.0},{"id":"write_ms","parents":[{"id":"fast_import","weight":-0.75}]}]' --json
```

---

## Opt-In Zero-Dependency Triad Wire Exports

Markdown and JSON remain the default wire formats on every CLI command and MCP tool. When you need SHA-256 sealed tabular ledgers, Kahn-DAG Bernstein-disjoint swarm schedules, or compact English symbolic headers over lossless L2 Git blobs, pass `--format quipu|qloom|syntex`:

```bash
# Emit a SHA-256 sealed QUIPU/2.1 tabular status receipt (zero external deps)
git-cortex status --repo /tmp/my-cortex --format quipu

# Emit a bounded <= 250-char English SYN-TEX/4.0 L0/L1 symbolic brief pointing to L2 blobs
git-cortex wake-up --repo /tmp/my-cortex --format syntex
```

---

## CLI Subcommands (20) and Stdio MCP Tools (19)

Every CLI command supports `--repo <path>`, `--json`, and `--format markdown|json|quipu|qloom|syntex` (Markdown/JSON default), enforcing `MAX_OUTPUT_CHARS = 8000`:

| CLI Subcommand | Paired MCP Tool | Summary |
| :--- | :--- | :--- |
| `init` | `cortex_init` | Initialize `reftable`, wings (`general\|coding\|research\|strict`), exclude patterns, and hooks |
| `remember` | `cortex_remember` | Gate-0 & ghosting check, verbatim blob commit, `INDEX.aaak`, code-blob staleness binding |
| `switch` | `cortex_switch` | Bind Cowan `4 +- 1` focus slot via `GIT_INDEX_FILE` + `--sparse-index` (`exit 5` on cap) |
| `tunnel` | `cortex_tunnel` | `link` single-line `T:` note (`--worker-id` sharded) or `walk` hybrid BM25+PPR+`dense_q8` |
| `kg` | `cortex_kg` | Bi-temporal KG (`add`, `add-entity`, `query --as-of`, `timeline`, `invalidate`) |
| `diary` | `cortex_diary` | Gate-0-protected specialist agent diary (`write`, `read`) |
| `drawer` | `cortex_drawer` | Non-destructive drawer lifecycle (`get`, `list`, `update`, `delete`, `dedup`) |
| `wake-up` | `cortex_wake_up` | Compact L0 identity + L1 essential memory boot brief (`<= 1,200` chars default) |
| `migrate` | `cortex_migrate` | Read-only `?mode=ro` keyset migration (`migrate mempalace --pii-policy redact\|quarantine_t3`) |
| `mine` | `cortex_mine` | Mine 8 transcript formats + `.gitignore` codebases via incremental JSONL cursors |
| `brainstorm` | `cortex_brainstorm` | Run `dmn`, `llull`, `po` (`refs/replace/*` + Pearl `do(X)` gate), `octopus`, or `ecn` |
| `attractor` | `cortex_attractor` | `list`, `pin` (`<= 12`), or `score` Feynman standing attractors |
| `logbook` | `cortex_logbook` | `append` Captain's Logbook or run `quintus` mod-5 verbatim celestial fix |
| `wunderkammer` | `cortex_wunderkammer` | Query Kuhn `status` (`PARADIGM_SHIFT_REQUIRED` at `>= 3` or `psi > 1.50`) or `add` anomalies |
| `capsule` | `cortex_capsule_synthesize` | Probe `health`, `synthesize`, `batch`, or `codex` with offline `P.0-P.15` fallback |
| `operad` | `cortex_operad` | `export`, `verify`, or `import` `.opcap.json` capsules (`T0..T3`, `QUIPU/2.0` HMAC-SHA256) |
| `sleep` | `cortex_sleep` | Exclusive `flock` maintenance: merge worker shards, decay, cruft, rebuild cache |
| `status` | `cortex_status` | Inspect active focus slots, ZPD due queue, Wunderkammer state, cache checksum, Rust health |
| `mve` | `cortex_mve` | Execute automated `MVE-1..MVE-4` falsification probes (`exit 8` on failure) |
| `mcp` | *(server)* | Start newline-delimited Stdio JSON-RPC 2.0 MCP server (`2024-11-05` .. `2026-07-28`) |

### MCP Client Configuration

Add `git-cortex mcp` to Claude Desktop, Cursor, Windsurf, Cline, or Zed:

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

### Exit Codes (`0`, `2..8`)

| Exit Code | Constant | Trigger Condition |
| :-: | :--- | :--- |
| `0` | `EXIT_OK` | Success |
| `2` | `EXIT_INVALID_ARGS` | Invalid CLI arguments, malformed JSON, or unreadable input file |
| `3` | `EXIT_GATE0_BLOCK` | Gate-0 secret/PII detection, `T3` export denial, or CWE-22 path escape |
| `4` | `EXIT_GHOSTING_COOLDOWN` | Palace ghosting cooldown violation (`< 604,800 s`) or native SMT hook rejection |
| `5` | `EXIT_WIP_LIMIT` | Cowan `4 +- 1` slot overflow without `--force-evict` or attractor limit (`> 12`) |
| `6` | `EXIT_MISSING_SHA` | Referenced Git object OID not found |
| `7` | `EXIT_FILTER_OR_CAUSAL_BLOCK` | SMT `UNSAT`, `Q.1-Q.20` block, Barbell cap, Pearl `do(X)` harm block, or invalid capsule |
| `8` | `EXIT_MVE_FAIL` | One or more `MVE-1..MVE-4` falsification probes failed |

---

## Conformance Profiles and Verification

`git-cortex` defines four incremental conformance profiles in [docs/SPECIFICATION.md](docs/SPECIFICATION.md) backed by 14 golden positive and negative vectors (`V1-V6`, `NEG-01..NEG-08`):

1. **Profile A (Core Verbatim Vault)** — Git `reftable`, lossless `refs/wings/*` `fast-import` blobs, `INDEX.aaak`, and all seven single-line `cat_sort_uniq` note grammars (`T:`, `F:`, `B:`, `E:`, `Z:`, `P:`, `W:`).
2. **Profile B (Read-Only Hybrid Recall)** — Deterministic `.git/info/cortex_cache.sqlite3` rebuild, strict `?mode=ro` non-empty open guard, FTS5 BM25 + KMU-2010 + UK/EN anchors + 2-hop PPR + bi-temporal `as_of`, and Cowan `4 +- 1` slots.
3. **Profile C (Safety, Sleep, and Causal Governance)** — Gate-0 11-class secret/PII firewall, `reference-transaction [prepared]` hooks, DPLL/Linear SMT, Barbell caps, Pearl `do(X)` graft gate, `flock` sleep consolidation, and `MVE-1..MVE-4`.
4. **Profile D (Ecosystem, Microkernel, and Wire Parity)** — Pure Safe Rust NDJSON `--worker`/`--hook` 1:1 parity, 20 CLI subcommands, 19 MCP tools, `?mode=ro` MemPalace keyset migration, 8-format mining, and opt-in `quipu`/`qloom`/`syntex` exports.

Run the complete verification suite locally:

```bash
cargo test --manifest-path rust/Cargo.toml
ruff check src tests
mypy --strict src tests
pytest -W error tests
git-cortex mve --suite all --json
```

---

## Using with AI Coding Agents (Agent Skill)

This repository ships an Agent Skills specification-compliant skill at [`skills/git-cortex/SKILL.md`](skills/git-cortex/SKILL.md) (mirrored at [`SKILL.md`](SKILL.md)):

```bash
# Install via npx skills CLI or copy into your agent's skill folder
npx skills add skupriienko/git-cortex
# Or manually:
git clone https://github.com/skupriienko/git-cortex.git /tmp/git-cortex-repo
cp -r /tmp/git-cortex-repo/skills/git-cortex ~/.agents/skills/git-cortex
```

---

## Documentation Map

- [docs/SPECIFICATION.md](docs/SPECIFICATION.md) — Normative RFC-grade specification (Conformance Profiles A-D, Git ref namespaces, single-line EBNF note grammars, `?mode=ro` SQLite schema, RRF/PPR/FSRS equations, Gate-0 & SMT invariants, Rust NDJSON protocol, CLI/MCP contracts, Triad wire projections, and Golden/Negative test vectors).
- [docs/spec.md](docs/spec.md) — Concise technical specification overview.
- [docs/ARCHITECTURE_AND_RATIONALE.md](docs/ARCHITECTURE_AND_RATIONALE.md) — Architectural trade-offs, immutability-versus-plasticity design, and honest mode-split roadmap.
- [docs/EXAMPLES.md](docs/EXAMPLES.md) — Copy-pasteable Python, CLI, MCP JSON-RPC, multi-agent sharding, bi-temporal KG `as_of`, MemPalace `?mode=ro` migration, 8-format mining, and Pearl `do(X)` recipes.
- [docs/USAGE_AND_EXAMPLES.md](docs/USAGE_AND_EXAMPLES.md) — Installation, Rust worker setup, retrieval mode selection, and runnable script guide.
- [benchmarks/BENCHMARKS.md](benchmarks/BENCHMARKS.md) — Full `LongMemEval_S` (`500q`), `LoCoMo` (`1,986q`), `W1..W6` arena tables, 19-competitor matrix, and exact reproduction commands.
- [examples/README.md](examples/README.md) — Standalone runnable Python examples (`01_basic_memory.py`, `02_vault_and_hooks.py`, `03_rust_core_fallback.py`).
- [CONTRIBUTING.md](CONTRIBUTING.md) — Development setup, engineering invariants, and benchmark integrity rules.

---

## Maintainer

Serhii Kupriienko (`@skupriienko`) — https://github.com/skupriienko

## License

Licensed under the MIT License ([LICENSE](LICENSE)). Copyright 2026 [Serhii Kupriienko](https://github.com/skupriienko).

## When NOT to Use

- High-throughput OLTP or streaming writes requiring thousands of mutable updates per second: `git-cortex` commits immutable Git objects and `reftable` transactions, so use Postgres, Redis, or Kafka for transactional workloads.
- Multi-region active-active distributed consensus: Git `reftable` storage is local-first; geo-replicated concurrent writes belong in a dedicated distributed database.
- Unbounded binary blob storage: large media files, datasets, or model weights belong in object storage or Git LFS, not verbatim UTF-8 memory drawers.
- Single-mode cross-benchmark vector dominance on long multi-turn chats today: `[vectors]` leads `LongMemEval_S` (`97.20%` R@5) while `[stdlib]` leads `LoCoMo` (`94.65%` R@10) because `all-MiniLM-L6-v2` truncates past `128` tokens; if you require one vector mode to dominate 1,000-token dialogue windows without `[stdlib]` fallback, wait for multi-chunk pooling in `v1.1`.

---
