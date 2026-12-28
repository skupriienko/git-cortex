# `git-cortex` Storage, Retrieval, Gate, and Wire Protocol Specification (`v1.1.0`)

- **Document Status** : Normative Technical Specification
- **Package Version** : `1.1.0`
- **Minimum Runtime** : Python `3.11+`, Git `>= 2.45` (`reftable`, SHA-256 & Git 3.0+ ready)
- **Default Runtime Dependencies** : `0` (pure Python standard library)
- **Optional Accelerators** : Pure Safe Rust (`#![forbid(unsafe_code)]`) `git-cortex-rs`, optional `[vectors]` ONNX `all-MiniLM-L6-v2`
- **Character Encoding** : UTF-8 (NUL `U+0000` strictly forbidden in notes, headers, and wire exports)
- **Output Ceiling** : `MAX_OUTPUT_CHARS = 8000` across every CLI subcommand and MCP tool

---

## Table of Contents

1. [Abstract, Normative Language, and Scientific Scope](#1-abstract-normative-language-and-scientific-scope)
2. [Conformance Profiles](#2-conformance-profiles)
3. [Git Reference Namespaces and Storage Layout (`N = 1`)](#3-git-reference-namespaces-and-storage-layout-n--1)
4. [Verbatim Drawer Format, Frontmatter, and `INDEX.aaak`](#4-verbatim-drawer-format-frontmatter-and-indexaaak)
5. [Single-Line `cat_sort_uniq`-Safe Note Grammars (`refs/notes/*`)](#5-single-line-cat_sort_uniq-safe-note-grammars-refsnotes)
6. [Ephemeral Read-Only SQLite Schema and Retrieval Algebra](#6-ephemeral-read-only-sqlite-schema-and-retrieval-algebra)
7. [Cowan `4 +- 1` Zero-Churn Attentional Working-Memory Router](#7-cowan-4---1-zero-churn-attentional-working-memory-router)
8. [Gate-0 Firewall, DPLL/Linear SMT, Barbell Cap, and Pearl `do(X)` Causal Gate](#8-gate-0-firewall-dplllinear-smt-barbell-cap-and-pearl-dox-causal-gate)
9. [NREM/REM Sleep Consolidation, Multi-Agent Sharding, and `MVE-1..MVE-4`](#9-nremrem-sleep-consolidation-multi-agent-sharding-and-mve-1mve-4)
10. [Pure Safe Rust Microkernel Protocol (`--worker` and `--hook`)](#10-pure-safe-rust-microkernel-protocol---worker-and---hook)
11. [CLI, Stdio JSON-RPC 2.0 MCP Server, and Exit Code Contracts](#11-cli-stdio-json-rpc-20-mcp-server-and-exit-code-contracts)
12. [Opt-In Zero-Dependency Triad Wire Projections (`quipu`, `qloom`, `syntex`)](#12-opt-in-zero-dependency-triad-wire-projections-quipu-qloom-syntex)
13. [Read-Only Migration and 8-Format Transcript Mining](#13-read-only-migration-and-8-format-transcript-mining)
14. [Security Invariants and Benchmark Epistemic Firewall](#14-security-invariants-and-benchmark-epistemic-firewall)

---

## 1. Abstract, Normative Language, and Scientific Scope

This specification defines the Git reference layout, verbatim blob encoding, append-only single-line note grammars, ephemeral read-only SQLite projection schema, hybrid retrieval scoring equations, Cowan working-memory slot protocol, security and causal gates, sleep consolidation state machine, Rust stdio microkernel IPC, CLI/MCP contracts, and opt-in wire codecs for `git-cortex v1.0.0`.

The key words "**MUST**", "**MUST NOT**", "**REQUIRED**", "**SHALL**", "**SHALL NOT**", "**SHOULD**", "**SHOULD NOT**", "**RECOMMENDED**", "**MAY**", and "**OPTIONAL**" in this document are interpreted as described in BCP 14 (RFC 2119 and RFC 8174) when, and only when, they appear in all capitals.

### 1.1 Scientific Scope (`SCI-R001`)

`git-cortex` implements falsifiable computational, cryptographic, graph-theoretic, and structural-causal (`do(X)`) primitives for persistent agent memory, attentional routing, and associative synthesis. Terms borrowed from cognitive science or neuroscience (such as engram, synaptic note, epigenetic weight, Zeigarnik loop, and NREM/REM sleep) denote explicit deterministic data structures defined in Sections 3 through 9. The system makes zero claims of phenomenal consciousness.

### 1.2 Architectural Data Flow

```text
+----------------------------------------------------------------------------------+
|                       GIT-CORTEX v1.0.0 PROTOCOL PIPELINE                        |
+----------------------------------------------------------------------------------+
|                                                                                  |
|  Drawer / Fact / Graft / Query                                                   |
|         |                                                                        |
|         v                                                                        |
|  [ Gate-0 & SMT Guard ] --(exit 3/4/5/7)--> Blocked before ref mutation          |
|         | (PASS)                                                                 |
|         v                                                                        |
|  [ Git >= 2.45 Plumbing (reftable + fast-import + flock) ]                       |
|    |-- refs/wings/<wing>          (Lossless verbatim blobs + INDEX.aaak)         |
|    |-- refs/notes/<kind>          (Single-line cat_sort_uniq plastic records)    |
|    |-- refs/notes/workers/<id>/*  (Disjoint multi-agent write shards)            |
|    |-- refs/focus/slot_1..4       (GIT_INDEX_FILE --sparse-index slots)          |
|    +-- refs/replace/* | refs/attractors/* | refs/autobiography/* | wunderkammer  |
|         |                                                                        |
|         v                                                                        |
|  [ .git/info/cortex_cache.sqlite3 (?mode=ro on reads) ]                          |
|    |-- FTS5 BM25 + UTF-8/KMU-2010 Trigrams + Bilingual Concept Anchors           |
|    |-- 2-Hop Personalized PageRank + Bi-Temporal as_of + Epigenetic Weights      |
|    +-- Optional int8 dense_q8 (ONNX all-MiniLM-L6-v2) -> RRF (k=60)              |
|         |                                                                        |
|         v                                                                        |
|  [ Output Envelope (<= 8,000 chars) ]                                            |
|    markdown (default) | json | quipu (QUIPU/2.1) | qloom (QLOOM/2.0) | syntex    |
+----------------------------------------------------------------------------------+
```

---

## 2. Conformance Profiles

Independent implementations or tooling adapters MAY claim conformance to one or more of four cumulative profiles:

| Profile | Name | Mandatory Capabilities |
| :--- | :--- | :--- |
| **Profile A** | **Core Verbatim Vault** | Git `reftable` initialization, lossless `refs/wings/*` blob commits (`fast-import`), `INDEX.aaak` generation, and single-line `refs/notes/*` codecs (`T:`, `F:`, `B:`, `E:`, `Z:`, `P:`, `W:`). |
| **Profile B** | **Read-Only Hybrid Recall** | Profile A plus deterministic `.git/info/cortex_cache.sqlite3` rebuild, strict `?mode=ro` non-empty open guard, FTS5 BM25 + KMU-2010 + UK/EN concept anchors + 2-hop PPR + bi-temporal `as_of` queries, and Cowan `4 +- 1` focus slot routing. |
| **Profile C** | **Safety, Sleep, and Causal Governance** | Profile B plus Gate-0 secret/PII scanning, `reference-transaction [prepared]` hook enforcement, DPLL/Linear SMT solver, Palace ghosting cooldown, Taleb Barbell caps, Pearl `do(X)` graft promotion gate, `flock`-locked `sleep` consolidation, and `MVE-1..MVE-4`. |
| **Profile D** | **Ecosystem, Microkernel, and Wire Parity** | Profile C plus 1:1 Pure Safe Rust NDJSON `--worker` and `--hook` parity, all 20 CLI subcommands, all 19 Stdio JSON-RPC 2.0 MCP tools, `?mode=ro` MemPalace keyset migration, 8-format transcript mining, and opt-in `quipu`/`qloom`/`syntex` wire codecs. |

---

## 3. Git Reference Namespaces and Storage Layout (`N = 1`)

All authoritative memory state MUST reside inside the target repository's `.git` directory (`N = 1` self-contained store). Repositories SHOULD be initialized with `--ref-format=reftable` on Git `>= 2.45` so atomic reference transactions scale cleanly under multi-worker concurrency.

### 3.1 Normative Reference Tree

| Reference Namespace | Mutability Model | Purpose |
| :--- | :--- | :--- |
| `refs/wings/<wing>` | Append-only commit chain | Verbatim UTF-8 drawers (`drawers/<room>/<drawer_id>.md`) and `INDEX.aaak` pointer tables |
| `refs/wings/federated/<domain>` | Append-only commit chain | Imported `.opcap.json` operad capsules verified under `QUIPU/2.0` HMAC-SHA256 |
| `refs/notes/tunnels` | Single-line `cat_sort_uniq` | Associative cross-wing edges (`T:`) attached to commit/blob SHAs |
| `refs/notes/fsrs` | Single-line `cat_sort_uniq` | FSRS v5 spaced-repetition difficulty, stability, reps, and lapses (`F:`) |
| `refs/notes/bitemporal` | Single-line `cat_sort_uniq` | Append-only bi-temporal triples (`B:`) carrying `valid_from`, `valid_to`, `superseded_by`, `tx_at` |
| `refs/notes/epigenetics` | Single-line `cat_sort_uniq` | Reversible recall modulation marks (`E:`: `acetylated`, `methylated`, `poised`) |
| `refs/notes/zeigarnik` | Single-line `cat_sort_uniq` | Open-loop tension and Piaget `schema_mismatch` counters (`Z:`) |
| `refs/notes/pheromones` | Single-line `cat_sort_uniq` | Stigmergic edge weights (`P:`) subject to `sleep` evaporation |
| `refs/notes/wunderkammer` | Single-line `cat_sort_uniq` | Anomalies (`W:`) attached to commits for Kuhn crisis scoring |
| `refs/notes/workers/<worker_id>/<kind>` | Disjoint worker shard | Lock-free parallel note writes merged into `refs/notes/<kind>` during `sleep` |
| `refs/focus/slot_1` .. `refs/focus/slot_4` | Bounded active pointers | Cowan `4 +- 1` attentional focus slots paired with isolated `GIT_INDEX_FILE` indices |
| `refs/replace/<oid>` | Speculative grafts | PO mode candidate syntheses gated by Taleb Barbell caps and Pearl `do(X)` |
| `refs/attractors/<attractor_id>` | Pinned standing queries | Up to `12` Feynman standing attractors (`_MAX_ATTRACTORS = 12`) scored on write |
| `refs/autobiography/<epoch_id>` | Append-only logbook | Captain's Logbook entries and Quintus-Locus (`locus_index % 5 == 0`) verbatim checks |
| `refs/wunderkammer/<wing>` | Anomaly ledger | Dedicated anomaly commits inspected by `wunderkammer status` |

### 3.2 Default VSM Wings and Dynamic Presets

Under strict mode (`--preset strict` or `--wing-mode strict_vsm`), wings MUST belong to the canonical 8-wing VSM set (`VSM_WINGS`), `"synthesis"`, or `"federated/*"`:

| Wing Slug | VSM System | Scope |
| :--- | :-: | :--- |
| `codebase` | `S1` | Primary repository implementation, modules, and code provenance |
| `operations` | `S1` | Runtime procedures, deployments, and environment playbooks |
| `workflows` | `S2` | Coordination protocols, pipelines, and multi-agent handoffs |
| `incidents` | `S3` | Bug postmortems, regressions, and failure root causes |
| `security` | `S3` | Threat models, Gate-0 rules, taint boundaries, and vulnerability audits |
| `research` | `S4` | Benchmarks, literature synthesis, and forward experiments |
| `architecture` | `S5` | System designs, structural invariants, and long-horizon blueprints |
| `decisions` | `S5` | Architecture Decision Records (ADRs) and ratified trade-offs |

Under dynamic presets (`--preset general|coding|research` or `--wing-mode dynamic`), any wing slug matching `^[A-Za-z0-9][A-Za-z0-9._/-]{0,63}$` that contains no `..` traversal segment and does not begin with `protected/` is accepted.

### 3.3 Ephemeral Local Files (`.git/info/exclude`)

`init` MUST write the following patterns to `.git/info/exclude` so ephemeral local indices and locks never pollute `git status`:

```text
cortex_cache.sqlite3*
focus_index_*
wing_index_*
*.lock
focus_slots.json
empty_root_commit
```

All ephemeral files live inside `.git/info/`:
- `.git/info/cortex_cache.sqlite3` (reconstructible SQLite projection)
- `.git/info/cortex_config.json` (preset and wing-mode metadata)
- `.git/info/cortex_ref_tx.lock` (per-repo `fcntl.flock` reference transaction lock)
- `.git/info/cortex_maint.lock` (exclusive `fcntl.flock` sleep maintenance lock)
- `.git/info/focus_index_<1..4>` (isolated sparse index files per Cowan slot)
- `.git/info/focus_slots.json` (slot metadata cache)

### 3.4 Git 2.98 and Git 3.0+ Compatibility (`objectFormat=sha256`, `reftable`, Explicit Bare)

`git-cortex v1.1.0` operates natively across both legacy SHA-1 (`40` hex) and Git 3.0+ SHA-256 (`64` hex) object formats as well as both `files` and `reftable` reference backends:

1. **Object-Format Auto-Detection** — `GitPlumbing.object_format` inspects `extensions.objectFormat` via `git rev-parse --show-object-format` and aligns blob hashing (`_git_blob_sha(data, sha256=...)`), `INDEX.aaak` pointers, code-blob staleness checks, and empty-tree reset OIDs (`4b825dc642cb6eb9a060e54bf8d69288fbee4904` for SHA-1; `6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9b939dd74decc5321` for SHA-256).
2. **`safe.bareRepository=explicit` Compliance** — Every Git subprocess in Python (`GitPlumbing._build_git_cmd`) and in the Rust `reference-transaction` hook (`git-cortex-rs --hook`) passes explicit `--git-dir` on bare repositories and resolves `.git` file pointers for linked worktrees and submodules.
3. **Git 2.98 Transport & Non-Interactive Plumbing** — `init` configures `transfer.connectivityCheck=auto` and `fetch.writeCommitGraph=true`; internal plumbing commits/tags pass `-c commit.gpgsign=false -c tag.gpgSign=false` so host SSH/GPG signing agents never block headless automation, and ref updates retry transient lock contention (`cannot lock ref`) up to three times with jittered backoff.
4. **Migration & Self-Healing Cache** — `git-cortex status` reports a deterministic `git3_readiness` audit (detecting deprecated `.git/info/grafts`, `.git/branches`, `.git/remotes`, `core.preferSymlinkRefs`, `core.commentString=auto`, and disabled `hook.reference-transaction.enabled`); `migrate --reftable-in-place` upgrades `files -> reftable` with `git refs verify`, `migrate --to-git3` performs lossless `sha1 -> sha256 + reftable` vault migration with OID remapping and QUIPU sealing, and `query_hybrid_walk(..., self_heal=True)` (alongside MCP `cortex_tunnel`) self-heals corrupt ephemeral `cortex_cache.sqlite3` files while default `self_heal=False` preserves strict `?mode=ro` read-only behavior.

---

## 4. Verbatim Drawer Format, Frontmatter, and `INDEX.aaak`

### 4.1 Drawer Blob Encoding (`EARS-01`)

Every drawer committed to `refs/wings/<wing>` MUST be stored verbatim as a UTF-8 Git blob at path `drawers/<room>/<drawer_id>.md` using single-stream `git -c core.fsync=none fast-import` (or equivalent atomic tree-commit plumbing). Drawer payloads MUST NOT be truncated, rephrased, or summarized by an LLM prior to storage.

Each blob contains a YAML frontmatter block followed by the exact verbatim UTF-8 body:

```markdown
---
drawer_id: arch-001
wing: architecture
hall: methodological
room: storage
aaak_cue: STORAGE:READONLY
why_link: Prevent hot-path readers from acquiring SQLite write locks.
transfer_question: How does ?mode=ro eliminate zero-byte cache hazards?
source_path: src/git_cortex/cache.py
source_blob_sha: e69de29bb2d1d6434b8b29ae775ad8c2e48c5391
created_at: 2026-12-18T12:00:00Z
---
SQLite ?mode=ro sidecar keeps hot-path recall non-mutating.
```

### 4.2 Six Normative Hall Types (`HallType`)

Every drawer and tunnel edge MUST specify one of six `HallType` enum values:

1. `methodological` — algorithms, architectures, and reproducible procedures
2. `evidentiary` — empirical measurements, logs, benchmarks, and verified facts (default for `remember`)
3. `formal_isomorphism` — cross-domain structural analogies and mathematical equivalences
4. `verification_gate` — invariants, test contracts, and audit proofs
5. `mnemonic_index` — agent diary reflections, cue pointers, and high-level summaries
6. `algedonic_bypass` — critical anomaly alerts, security incidents, and crisis signals

### 4.3 `INDEX.aaak` Pointer Table

Each Wing tree maintains a deterministic `INDEX.aaak` file mapping `drawer_id`, `room`, `hall`, `aaak_cue`, and `blob_sha` in compact single-line records. `INDEX.aaak` is strictly a pointer index for fast L1 scanning; the authoritative text ALWAYS remains the verbatim blob in `drawers/<room>/<drawer_id>.md`.

### 4.4 Code-Blob Staleness Binding

When `--source-path` and `--source-blob-sha` are provided to `remember`, the drawer binds to the exact Git blob SHA of the referenced source file at capture time. On query, `git-cortex` compares `source_blob_sha` against the current `HEAD:<source_path>` blob SHA and flags drifted memories (`stale = true`) deterministically without LLM judgment.

### 4.5 Non-Destructive Lifecycle (`drawer update` and `drawer delete`)

Wing commit history MUST NEVER be rewritten or force-pushed during normal operation:
- `drawer update` commits a new verbatim blob version and appends a `B:` supersession note linking the prior SHA via `superseded_by=<new_sha>`.
- `drawer delete` appends a `tombstone` note record marking the prior SHA inactive. Historical versions remain inspectable when `--include-historical` is explicitly passed.

---

## 5. Single-Line `cat_sort_uniq`-Safe Note Grammars (`refs/notes/*`)

Every note written under `refs/notes/*` MUST obey strict Poka-Yoke line hygiene (`validate_single_line_note`):

1. Exactly one physical line per record (no embedded `\n`, `\r`, or NUL `\x00`).
2. Pipe-delimited (`|`) fields where literal `|` inside field values is sanitized to `/`.
3. Every floating-point value MUST satisfy `math.isfinite(val)` (`NaN`, `Inf`, and `-Inf` are rejected).
4. Records MUST be idempotent and order-independent under `git notes merge -s cat_sort_uniq`.

### 5.1 Seven Canonical Note Grammars

| Prefix | Ref Namespace | Canonical Single-Line Wire Grammar |
| :-: | :--- | :--- |
| `T:` | `refs/notes/tunnels` | `T:<src_sha><-><dst_sha>\|<hall>\|<boundary>\|w=<float>\|dir=<bi\|uni>\|tier=<verified\|inferred\|tombstone>\|pheromone=<float>\|created=<iso8601>` |
| `F:` | `refs/notes/fsrs` | `F:<sha>\|D=<float>\|S=<float>\|reps=<int>\|lapses=<int>\|last=<iso8601>\|r_target=<float>` |
| `B:` | `refs/notes/bitemporal` | `B:<subject>\|<predicate>\|<obj>\|valid_from=<iso8601>\|valid_to=<iso8601\|null>\|superseded_by=<sha\|null>\|tx_at=<iso8601>` |
| `E:` | `refs/notes/epigenetics` | `E:<sha>\|state=<acetylated\|methylated\|poised>\|slot=<slot_tag>\|w=<float>\|ts=<iso8601>` |
| `Z:` | `refs/notes/zeigarnik` | `Z:<sha>\|status=<open\|parked\|closed>\|tension=<float>\|mismatch=<int>\|ts=<iso8601>` |
| `P:` | `refs/notes/pheromones` | `P:<src_sha><-><dst_sha>\|tau=<float>\|hits=<int>\|last=<iso8601>` |
| `W:` | `refs/notes/wunderkammer` | `W:<sha>\|paradigm=<id>\|weight=<float>\|status=<open\|resolved>\|domain=<wing>\|summary=<text>\|ts=<iso8601>` |

Any note line lacking one of the seven prefixes, missing a required `key=value` field, containing embedded newlines or NUL bytes, or supplying a non-finite float MUST raise `ValueError` in `decode_*_note()` and fail `validate_single_line_note()`.

---

## 6. Ephemeral Read-Only SQLite Schema and Retrieval Algebra

### 6.1 Strict `?mode=ro` Read-Path Invariant (`EARS-03`)

`.git/info/cortex_cache.sqlite3` is a disposable materialized view rebuilt deterministically from Git objects and notes (`_CACHE_SCHEMA_VERSION = "3"`). Hot-path readers MUST:

1. Verify that the cache file exists and has byte size `> 0` before calling `sqlite3.connect()`.
2. Open the file strictly via URI `file:<encoded_path>?mode=ro` with `uri=True`.
3. Never issue DDL, `INSERT`, `UPDATE`, `DELETE`, or `PRAGMA journal_mode=WAL` mutations on a read path.

Rebuilds write to a temporary file inside `.git/info/` and swap into place atomically (`os.replace`) under lock, guaranteeing readers never observe half-built schemas or zero-byte files.

### 6.2 Materialized SQLite Tables

| Table | Structure and Key Indexes |
| :--- | :--- |
| `meta` | `(key TEXT PRIMARY KEY, value TEXT)` — stores `schema_version`, `git_state_hash`, and deterministic `cache_checksum` |
| `drawers` | `(sha PRIMARY KEY, commit_sha, wing, hall, room, drawer_id, aaak_cue, content, created_at, source_path, source_blob_sha, dense_q8 BLOB)` + `idx_drawers_wing` |
| `drawers_fts` | Virtual `FTS5` table `(sha UNINDEXED, wing, hall, room, aaak_cue, content, tokenize='porter unicode61')` |
| `concept_anchors` | `(anchor_id INTEGER, sha TEXT, weight REAL, qvec BLOB, PRIMARY KEY(anchor_id, sha)) WITHOUT ROWID` + `idx_concept_anchors_sha` |
| `tunnel_edges` | `(src_sha, dst_sha, hall, boundary_object, weight, direction, tier, pheromone)` + `idx_tunnel_src`, `idx_tunnel_dst` |
| `fsrs_state` | `(sha PRIMARY KEY, difficulty, stability, reps, lapses, last_review, target_retention)` |
| `bitemporal_triples` | `(note_sha, subject, predicate, obj, valid_from, valid_to, superseded_by, tx_at)` + `idx_bitemporal_subj` |
| `epigenetic_marks` | `(sha PRIMARY KEY, state, slot_tag, weight, updated_at)` |
| `zeigarnik_loops` | `(sha PRIMARY KEY, status, tension, schema_mismatch, updated_at)` |
| `pheromone_weights` | `(src_sha, dst_sha, tau, hits, last_hit, PRIMARY KEY(src_sha, dst_sha)) WITHOUT ROWID` |
| `attractor_hits` | `(drawer_sha, attractor_id, score, PRIMARY KEY(drawer_sha, attractor_id)) WITHOUT ROWID` |
| `wunderkammer_anomalies` | `(sha PRIMARY KEY, paradigm, weight, status, domain, summary, created_at)` |
| `entities` | `(id PRIMARY KEY, name, type, properties, created_at)` + `idx_entities_name` |
| `triples` | `(id PRIMARY KEY, subject, predicate, object, valid_from, valid_to, confidence, source_closet, source_file, source_drawer_id, adapter_name, extracted_at)` + `idx_triples_subj`, `idx_triples_obj`, `idx_triples_pred` |

### 6.3 Hybrid Retrieval Scoring and RRF Fusion

`query_hybrid_walk()` executes without any LLM calls by fusing up to five deterministic retrieval signals via Reciprocal Rank Fusion (`_RRF_K = 60.0`):

```text
RRF(d) = sum_{s in active_signals}  w_s / (60.0 + rank_s(d))
```

Active signals:
1. **FTS5 BM25 (`drawers_fts`)** — Porter-stemmed Unicode61 lexical ranking over `wing`, `hall`, `room`, `aaak_cue`, and `content`.
2. **UTF-8 and KMU-2010 Phonetic Trigrams** — Transliterates Cyrillic queries via Cabinet of Ministers of Ukraine 2010 rules (`transliterate_kmu2010`) and computes trigram overlap so cross-script technical terms match deterministically.
3. **Deterministic Bilingual Concept Anchors (`CONCEPT_ANCHORS_UK_EN`) + 64-bit SimHash (`qvec`)** — Maps Ukrainian and English technical stems to shared integer anchor IDs (`1_000_001+`) paired with 64-bit SimHash Hamming proximity.
4. **2-Hop Personalized PageRank (`ppr_walk`)** — Propagates seed activation across `tunnel_edges` weighted by `edge.weight * pheromone_tau` over `hops` iterations (default `2`, damping `0.85`), respecting `uni`/`bi` directionality and excluding `tombstone` edges.
5. **Optional Offline `int8` Dense Vectors (`dense_q8`, `[vectors]` extra)** — Encodes text with offline ONNX `all-MiniLM-L6-v2` (384-dim L2-normalized float32 quantized symmetrically to `int8` `[-127, 127]`, `384` bytes per drawer) and scores candidates via Rust `q8_dot_topn` (or NumPy/Python fallback) with zero ChromaDB dependency.

### 6.4 Bi-Temporal, Epigenetic, and Relative-Date Modifiers

- **Bi-Temporal `as_of` Filtering** — When `--as-of <iso8601>` is supplied, triples and drawers are filtered to records active at `t = as_of` (`valid_from <= t` and (`valid_to is null` or `t < valid_to`) and not superseded prior to `t`).
- **Relative Date Anchoring (`--question-date`)** — Resolves relative temporal references ("yesterday", "last week", "two months ago") against the supplied question timestamp rather than wall-clock time.
- **Epigenetic Modulation (`refs/notes/epigenetics`)** — Multiplies candidate scores by `acetylated` boost (`> 1.0`), `poised` neutral (`1.0`), or `methylated` suppression (`< 1.0`) without altering underlying Git blobs.
- **Monosemantic SAE Steering (`--profile`)** — Applies one of three deterministic latent steering profiles (`agudeza` `k=6, s=1.25`; `via_negativa` `k=5, s=1.15`; `anti_consensus` `k=7, s=1.35`) during associative walks and DMN/Llull brainstorming.

---

## 7. Cowan `4 +- 1` Zero-Churn Attentional Working-Memory Router

Agents frequently switch between unrelated subsystems (such as an architecture spec, a failing test, and a security audit). Checking out branches or modifying the working tree causes build-cache invalidation and dirty-file collisions.

`git-cortex switch --slot <1..4> --wing <wing> [--room <room>]` enforces Cowan's working-memory capacity bound (`COWAN_MAX_SLOTS = 4`):

1. Attempting to activate a slot number `> 4` or binding a fifth concurrent focus slot without `--force-evict` MUST fail with `CapacityError` (`EXIT_WIP_LIMIT = 5`).
2. Each active slot binds a Git ref `refs/focus/slot_<N>` pointing to the target Wing commit and populates an isolated index file at `.git/info/focus_index_<N>` via `GIT_INDEX_FILE` and `git sparse-checkout` / `--sparse-index`.
3. Working-tree files in the user repository MUST NOT be created, modified, or deleted during `switch`.
4. `check_plumbing_smt()` verifies that `core.splitIndex` and `index.sparse` are never enabled simultaneously (`git_split_sparse_mutex`), avoiding known Git index corruption modes.

---

## 8. Gate-0 Firewall, DPLL/Linear SMT, Barbell Cap, and Pearl `do(X)` Causal Gate

### 8.1 Gate-0 Secret and PII Scanner (`EXIT_GATE0_BLOCK = 3`)

Every write through `remember`, `diary write`, `drawer update`, and Git's `reference-transaction [prepared]` hook MUST pass deterministic scanning (`scan_secrets_and_pii` in Python and `hook_gate::scan_secret_label` in Rust). Both engines enforce identical rules across 11 pattern classes:

| Pattern ID | Detection Target | Synthetic Exemption |
| :--- | :--- | :--- |
| `private_key` | `-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----` | None |
| `aws_access_key` | `\bAKIA[0-9A-Z]{16,}\b` | None |
| `openai_key` | `\bsk-[A-Za-z0-9_-]{20,}\b` | None |
| `github_token` | `\b(?:ghp\|gho\|ghu\|ghs\|ghr)_[A-Za-z0-9]{20,}\b` | None |
| `github_pat` | `\bgithub_pat_[A-Za-z0-9_]{20,}\b` | None |
| `slack_token` | `\bxox[bpas]-[A-Za-z0-9-]{10,}\b` | None |
| `google_api_key` | `\bAIza[0-9A-Za-z_-]{20,}\b` | None |
| `bot_account` | `[A-Za-z0-9._%+-]*@[a-z0-9_-]+_bot\b` | None |
| `secret_assignment` | `(?i)\b(api_key\|secret_key\|access_token\|password\|passwd\|private_key)\s*[:=]\s*['"]?[A-Za-z0-9_/+=-]{8,}` | None |
| `email_pii` | Standard email pattern | `@test.local`, `@localhost.localdomain` (plus legacy `@example.invalid`, `@test.invalid`) |
| `phone_intl` | International `+380XXXXXXXXX` phone numbers | None |

Any match blocks the commit with exit code `3`. During `migrate` or `mine`, callers MAY select `--pii-policy redact` (replaces matches with `[REDACTED_<LABEL>]`) or `--pii-policy quarantine_t3` (routes tainted records into isolated `T3` quarantine excluded from `T0..T2` operad exports).

### 8.2 Palace Ghosting Cooldown (`EXIT_GHOSTING_COOLDOWN = 4`)

Deleting or evicting a room/locus and immediately re-creating an identically named record within `GHOSTING_COOLDOWN_SECONDS = 604800` (7 days) triggers `EXIT_GHOSTING_COOLDOWN = 4` to prevent oscillating memory thrash.

### 8.3 Embedded DPLL/Linear SMT Solver (`smt_solve`)

`check_plumbing_smt()` evaluates Boolean clauses (`mutex`, `implies`, `at_least_one`) coupled with linear arithmetic bounds (`le`, `ge`, `eq`) over repository state:
- `git_split_sparse_mutex`: `NOT (core_split_index AND sparse_index)`
- `cowan_slot_bound`: `active_focus_slots <= 4`
- `swarm_requires_reftable`: multi-worker concurrent note updates require `reftable` ref storage or an active `flock` file lock
- `barbell_wip_bound`: speculative grafts in `refs/replace/*` MUST satisfy `wip_grafts <= BARBELL_MAX_WIP_GRAFTS (10)` and `speculative_graft_ratio <= BARBELL_MAX_SPECULATIVE_RATIO (0.10)`

An `UNSAT` verdict returns the exact `conflict_core` constraint IDs and blocks the mutation (`exit 4` in hook mode, `exit 7` in gate/causal mode).

### 8.4 Pearl Level-3 `do(X)` Counterfactual Harm Gate (`EXIT_FILTER_OR_CAUSAL_BLOCK = 7`)

Promoting a speculative `refs/replace/*` graft into a canonical Wing via `brainstorm --mode po --promote-graft <oid>` invokes `causal_do` over the supplied Structural Causal Model (SCM) DAG:

1. **Topological Acyclicity Check** — Cycles or missing parent nodes fail immediately.
2. **Abduction–Action–Prediction** — Computes baseline target value $Y_0$, applies intervention $do(X = x)$, evaluates post-intervention target $Y_1$, and computes Average Causal Effect $\text{ACE} = Y_1 - Y_0$.
3. **Counterfactual Harm Guard** — If computed harm exceeds `harm_threshold` (default `0.25`), promotion raises `CausalBlockError` (`EXIT_FILTER_OR_CAUSAL_BLOCK = 7`) and leaves `refs/wings/*` untouched.

### 8.5 Operadic Capsules (`.opcap.json`) and Taint Containment

`operad export` packages a Wing into an `OperadCapsule` (`schema: "QUIPU/2.0"`, `format: "opcap"`) signed with `HMAC-SHA256` (`seal_quipu`). `T3`-tainted records are blocked from export when `--max-taint` is `T0`, `T1`, or `T2` (`exit 3`). `operad verify` and `operad import` validate acyclic node wiring, port type compatibility, taint non-escalation (`T0 <= T1 <= T2 <= T3`), and constant-time HMAC signature verification before committing into `refs/wings/federated/<domain>`.

---

## 9. NREM/REM Sleep Consolidation, Multi-Agent Sharding, and `MVE-1..MVE-4`

### 9.1 Disjoint Multi-Agent Note Sharding

Concurrent agents MUST NOT write directly to shared `refs/notes/<kind>` refs without serialization. Passing `--worker-id <id>` normalizes the target ref to:

```text
refs/notes/workers/<safe_worker_id>/<kind>
```

where `<safe_worker_id>` strips path traversal (`..`) and `.lock` suffixes. Because each worker owns a disjoint Git reference (`W_i ∩ W_j = empty`), parallel writers avoid `git notes` race conditions entirely.

### 9.2 Exclusive `flock` Sleep Sequence (`sleep.py`)

`git-cortex sleep` acquires `.git/info/cortex_maint.lock` via exclusive `fcntl.flock` and executes seven deterministic phases:

1. **Worker Shard Merge** — Enumerates `refs/notes/workers/*`, merges each shard into canonical `refs/notes/<kind>` via `cat_sort_uniq`, and prunes merged worker refs.
2. **Inferred Edge Aging** — Transitions `EpistemicTier.INFERRED` tunnels older than `unverified_ttl_days` (default `7`) to `EpistemicTier.TOMBSTONE`.
3. **Pheromone Evaporation** — Decays all `P:` edge weights by `tau_new = round(tau * (1.0 - evaporation_rho), 6)` (default `rho = 0.15`).
4. **Speculative Graft Apoptosis** — Purges unpromoted `refs/replace/*` grafts older than `apoptosis_days` (default `14`).
5. **FSRS v5 ZPD Rehearsal Queue** — Computes retrievability $R(t, S)$ for tracked drawers and flags items inside the Vygotsky Zone of Proximal Development band $R \in [0.70, 0.90]$ for scheduled review.
6. **Git Object Maintenance** — Runs bounded `git maintenance` / `--cruft` packing without rewriting Wing history.
7. **Deterministic Cache Rebuild** — Rebuilds `.git/info/cortex_cache.sqlite3` atomically and verifies `cache_checksum`.

### 9.3 Automated Falsification Suite (`MVE-1..MVE-4`)

`git-cortex mve --suite all` executes four self-contained regression probes (returning `EXIT_MVE_FAIL = 8` if any fails):

- **MVE-1 (Lossless Roundtrip and Gate-0)** — Commits verbatim UTF-8 drawers, confirms byte-exact restoration, and verifies Gate-0 blocks secret injection (`exit 3`).
- **MVE-2 (Warm Hybrid Recall Latency and Parity)** — Populates `1,000` drawers, runs `200` warm `top_k=5` queries across Rust and pure-Python fallback, asserts `p95 < 15.0 ms` and `checksum_parity = true`.
- **MVE-3 (Multi-Agent Sharding and Sleep Merge)** — Spawns concurrent workers writing to disjoint `refs/notes/workers/*` shards, runs `sleep`, and verifies zero lost records.
- **MVE-4 (Causal Gate and Focus Isolation)** — Exercises Cowan slot overflow (`exit 5`), zero working-tree churn, and Pearl `do(X)` counterfactual harm blocking (`exit 7`).

---

## 10. Pure Safe Rust Microkernel Protocol (`--worker` and `--hook`)

The optional `git-cortex-rs` binary in `rust/` enforces `#![forbid(unsafe_code)]` at the crate root and links zero external crates beyond the Rust standard library.

### 10.1 Persistent Stdio NDJSON Worker (`git-cortex-rs --worker`)

Python launches one persistent subprocess per `RustBridge` instance, guarded by `threading.Lock` and cleaned up via `weakref.finalize`. Each request is one newline-terminated UTF-8 JSON object containing `"op"`; each response is one newline-terminated JSON object containing `"ok": true|false`.

| Op Name | Purpose |
| :--- | :--- |
| `ping` | Health check returning worker version and capability tags |
| `bm25_search` | In-memory Okapi BM25 ranking over candidate drawer documents |
| `hybrid_recall` | Bilingual KMU-2010 transliteration + trigram + concept anchor + BM25 scoring |
| `fsrs_batch` | Vectorized FSRS v5 difficulty/stability/retrievability update batch |
| `ppr_walk` | Iterative Personalized PageRank over tunnel and pheromone edges |
| `sae_steer` | Monosemantic 32-dim latent profile steering (`agudeza`, `via_negativa`, `anti_consensus`) |
| `smt_solve` | Embedded DPLL + linear-bound SMT satisfiability solver |
| `causal_do` | Topological SCM evaluator computing ACE and counterfactual harm |
| `operad_verify` | Acyclic wiring check, taint monotonicity, and constant-time HMAC-SHA256 verification |
| `seal_quipu` | FIPS 180-4 SHA-256 digest and `QKP-<8hex>-...` / HMAC seal computation |
| `qd_archive` | Quality-Diversity MAP-Elites grid insertion and coverage metrics |
| `mcda_ifr` | Multi-Criteria Decision Analysis + Fire-Filter + ROI scoring |
| `q8_load_arena` / `q8_dot_topn` | Caches base64-packed `int8` dense vectors in worker memory and computes top-$N$ quantized dot products |

### 10.2 Native Git Hook Mode (`git-cortex-rs --hook <hook_file> <phase>`)

When Git invokes `.git/hooks/reference-transaction prepared`, `git-cortex-rs --hook` reads `<old_oid> <new_oid> <ref_name>` lines from stdin:
- Evaluates `refs/wings/*`, `refs/autobiography/*`, `refs/wunderkammer/*`, and `refs/attractors/*` natively in Rust for all 11 Gate-0 secret/PII patterns (`exit 3` on violation).
- Enforces `refs/focus/slot_*` count `<= 4` (`exit 5`), `core.splitIndex` vs `index.sparse` mutual exclusion (`exit 4`), and multi-worker `reftable`/lock presence (`exit 4`).
- Delegates `refs/wings/protected/*` updates to the Python hook helper configured on line 2 of the hook script.

### 10.3 Automatic 1:1 Python Fallback

If `git-cortex-rs` is not compiled, fails to spawn, or is explicitly bypassed (`RustBridge(force_fallback=True)`), `rust_bridge.py` executes identical pure-Python implementations for every op above. Cache checksums and Gate-0 verdicts MUST match identically between Rust and Python.

---

## 11. CLI, Stdio JSON-RPC 2.0 MCP Server, and Exit Code Contracts

### 11.1 Global CLI Contract

All 20 subcommands accept `--repo <path>`, `--json`, and `--format markdown|json|quipu|qloom|syntex`:

`init`, `remember`, `switch`, `tunnel`, `kg`, `diary`, `drawer`, `wake-up`, `migrate`, `mine`, `brainstorm`, `attractor`, `logbook`, `wunderkammer`, `capsule`, `operad`, `sleep`, `status`, `mve`, `mcp`.

Every response is strictly bounded to `<= MAX_OUTPUT_CHARS (8000)` characters via `bound_json_payload()` or `_format_human()`. All `--file` and `--out` paths enforce CWE-22 containment within the repository root, current working directory, `$HOME` (readable inputs only), or OS temp directory, and writable outputs MUST NOT target `.git` internals.

### 11.2 Canonical Process Exit Codes

| Code | Constant | Normative Meaning |
| :-: | :--- | :--- |
| `0` | `EXIT_OK` | Operation succeeded |
| `2` | `EXIT_INVALID_ARGS` | Malformed CLI arguments, invalid JSON, or missing input file |
| `3` | `EXIT_GATE0_BLOCK` | Gate-0 secret/PII match, `T3` export denial, or path containment violation |
| `4` | `EXIT_GHOSTING_COOLDOWN` | Palace ghosting cooldown (`< 604,800 s`) or native SMT hook rejection |
| `5` | `EXIT_WIP_LIMIT` | Cowan `4 +- 1` slot overflow without `--force-evict` or attractor limit (`> 12`) |
| `6` | `EXIT_MISSING_SHA` | Referenced Git object OID not found in object database |
| `7` | `EXIT_FILTER_OR_CAUSAL_BLOCK` | SMT `UNSAT`, `Q.1-Q.20` failure, Barbell cap, Pearl `do(X)` harm block, or invalid capsule |
| `8` | `EXIT_MVE_FAIL` | Automated `MVE-1..MVE-4` falsification failure |

### 11.3 Stdio JSON-RPC 2.0 MCP Server (`git-cortex mcp`)

`git-cortex mcp --repo <path>` reads newline-delimited JSON-RPC 2.0 requests (`_MAX_LINE_BYTES = 4_194_304`) over stdin and writes newline-delimited responses to stdout. Supported protocol versions: `2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25`, and `2026-07-28`.

Supported JSON-RPC methods: `initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`.

All 19 exposed MCP tools enforce `MAX_OUTPUT_CHARS = 8000` (reserving `_MCP_ENVELOPE_RESERVE = 256` bytes for JSON-RPC framing):

`cortex_init`, `cortex_remember`, `cortex_switch`, `cortex_tunnel`, `cortex_brainstorm`, `cortex_attractor`, `cortex_logbook`, `cortex_wunderkammer`, `cortex_capsule_synthesize`, `cortex_operad`, `cortex_sleep`, `cortex_status`, `cortex_mve`, `cortex_kg`, `cortex_diary`, `cortex_drawer`, `cortex_wake_up`, `cortex_migrate`, `cortex_mine`.

---

## 12. Opt-In Zero-Dependency Triad Wire Projections (`quipu`, `qloom`, `syntex`)

Plain Markdown and standard JSON are the universal defaults. To support tamper-evident tabular ledgers, race-free swarm scheduling, and compact symbolic L0/L1 headers without adding any PyPI dependency, `src/git_cortex/triad_codec.py` implements three opt-in projections (`--format quipu|qloom|syntex`):

1. **`QUIPU/2.1` (`--format quipu`)** — Encodes structured results into typed columnar `@table(...)` blocks with `^count` / `^sum` invariants, JSON Schema Draft 2020-12 dialect metadata, and a deterministic `=~ knot="quipu-<12hex>" sha256="<64hex>" reconciled=true` SHA-256 seal (`dump_quipu`, `parse_quipu`, `verify_quipu`). Enforces `MAX_QUIPU_DEPTH = 32` and `MAX_ALIAS_EXPANSIONS = 1024`.
2. **`QLOOM/2.0` (`--format qloom`)** — Emits 6-plane algebraic state (`@charter`, `@lattice`, `@weave`, `@contracts`, `@vault`, `@pulse`) bounded to `<= 8,000` characters (`dump_qloom`, `parse_qloom`, `verify_qloom`). `plan_weave_waves()` schedules parallel swarm tasks via Kahn topological sort enforcing Bernstein disjointness (`W_i ∩ W_j = empty`, `W_i ∩ R_j = empty`, `R_i ∩ W_j = empty`) and rejecting shell metacharacters in `argv` (`CWE-78`).
3. **`SYN-TEX/4.0` (`--format syntex`)** — Emits a 100%-English software-engineering symbolic header (`<= 250` characters, `ENGLISH_SWE_LEXICON`) paired with lossless L2 Git blob pointers (`dump_syntex`, `parse_syntex`, `verify_syntex`). `SYN-TEX/4.0` is strictly an L0/L1 semantic index header, never a general-purpose text compressor.

---

## 13. Read-Only Migration and 8-Format Transcript Mining

### 13.1 MemPalace `?mode=ro` Keyset Migrator (`migrate mempalace`)

To replace fragile ChromaDB/HNSW deployments without risking source corruption, `migrate_mempalace()` opens legacy SQLite files strictly with `?mode=ro` and streams rows via keyset pagination (`WHERE rowid > last_id ORDER BY rowid LIMIT batch_size`) rather than `OFFSET` scans:
- Preserves verbatim drawer text, wing/room metadata, and temporal KG triples as append-only Git objects and `B:` notes.
- Enforces `--pii-policy redact|quarantine_t3` before any commit touches `refs/wings/*`.
- Supports `--dry-run`, `--batch-size` (default `1000`), and `--max-rows` for staged cutovers.

### 13.2 8-Format Transcript and Codebase Miner (`mine`)

`mine_sources()` parses eight conversation transcript formats (`CONVO_FORMATS`) plus `.gitignore`-aware codebases with incremental SQLite JSONL offset cursors (`--state-db`):

`claude_code`, `codex`, `gemini_cli`, `agy_transcript`, `claude_ai`, `chatgpt`, `slack`, `markdown`.

Noise tags (`system-reminder`, `command-message`, `task-notification`, `hook_output`, `SYSTEM_MESSAGE`) and PEM private key blocks are stripped prior to Gate-0 checking, and binary or oversized files (`> 100 MiB`) are skipped deterministically.

---

## 14. Security Invariants and Benchmark Epistemic Firewall

### 14.1 Process and Subprocess Hardening

- Zero `shell=True` anywhere in the codebase (`CWE-78`).
- All subprocess calls strip inherited `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, and `GIT_OBJECT_DIRECTORY` unless explicitly scoped to a Cowan focus slot.
- All loopback HTTP calls (`CapsuleGatewayAdapter`, `127.0.0.1:8748`) disable system proxies (`ProxyHandler({})`), enforce explicit timeouts (`CWE-400`), and fall back to offline `P.0-P.15` synthesis if the gateway is absent.

### 14.2 Benchmark Epistemic Firewall (`EARS-36`)

Every benchmark suite and receipt emitted by `git-cortex` MUST enforce two rules:

1. **Strict Metric Separation** — Retrieval Recall (`R@1`, `R@5`, `R@10`, `NDCG@10`, `MRR`) MUST NEVER be compared directly against End-to-End LLM QA Accuracy (`J`, `F1`, `EM`). Retrieval-only receipts MUST carry `"end_to_end_qa": {"evaluated": false}`.
2. **Dataset Provenance Pinning** — External datasets (`longmemeval_s_cleaned.json`, `locomo10.json`) MUST reside out-of-tree (`~/.cache/git-cortex/benchmarks/data/`) and match their pinned SHA-256 digests in `benchmarks/data/MANIFEST.json`.

---

## 15. Formal EBNF Grammars and Exact Mathematical Formulations

### 15.1 EBNF for Single-Line `cat_sort_uniq` Note Records

Every record stored under `refs/notes/*` MUST conform to the following EBNF grammar (UTF-8, single line, no `\r`, `\n`, or `\x00`):

```ebnf
note_stream     = { note_line , LF } ;
note_line       = tunnel_rec | fsrs_rec | bitemporal_rec
                | epigenetic_rec | zeigarnik_rec | pheromone_rec
                | wunderkammer_rec ;

tunnel_rec      = "T:" , oid , "<->" , oid , "|" , hall_type , "|" , safe_str
                , "|w=" , finite_float , "|dir=" , ("bi" | "uni")
                , "|tier=" , ("verified" | "inferred" | "tombstone")
                , "|pheromone=" , finite_float , "|created=" , iso8601 ;

fsrs_rec        = "F:" , oid , "|D=" , finite_float , "|S=" , finite_float
                , "|reps=" , uint , "|lapses=" , uint , "|last=" , iso8601
                , "|r_target=" , finite_float ;

bitemporal_rec  = "B:" , safe_str , "|" , safe_str , "|" , safe_str
                , "|valid_from=" , iso8601
                , "|valid_to=" , (iso8601 | "null")
                , "|superseded_by=" , (oid | "null")
                , "|tx_at=" , iso8601 ;

epigenetic_rec  = "E:" , oid , "|state=" , ("acetylated" | "methylated" | "poised")
                , "|slot=" , safe_str , "|w=" , finite_float , "|ts=" , iso8601 ;

zeigarnik_rec   = "Z:" , oid , "|status=" , ("open" | "parked" | "closed")
                , "|tension=" , finite_float , "|mismatch=" , uint
                , "|ts=" , iso8601 ;

pheromone_rec   = "P:" , oid , "<->" , oid , "|tau=" , finite_float
                , "|hits=" , uint , "|last=" , iso8601 ;

wunderkammer_rec = "W:" , oid , "|paradigm=" , safe_str , "|weight=" , finite_float
                 , "|status=" , ("open" | "resolved") , "|domain=" , safe_str
                 , "|summary=" , safe_str , "|ts=" , iso8601 ;

oid             = 40 * hex_lower | 64 * hex_lower ;
hall_type       = "methodological" | "evidentiary" | "formal_isomorphism"
                | "verification_gate" | "mnemonic_index" | "algedonic_bypass" ;
safe_str        = { UTF8_CHAR - ("|" | CR | LF | NUL) } ;
```

### 15.2 FSRS v5 Retrievability and Vygotsky ZPD Band

Given stability $S > 0$ (days) and elapsed time $t \ge 0$ (days since `last_review`), instantaneous retrievability $R(t, S)$ uses the FSRS power-law forgetting curve:

```text
F = 19 / 81
C = -0.5
R(t, S) = (1 + F * (t / S)) ^ C
```

During `sleep` and `status`, `git-cortex` classifies drawers into three operational bands:
- **Over-Consolidated ($R > 0.90$)** — No review scheduled; saves agent context tokens.
- **Vygotsky ZPD Due Band ($0.70 \le R \le 0.90$)** — Highest rehearsal ROI; surfaced in `status.due_queue` and rehearsed when `--no-rehearse-due` is not set.
- **At-Risk Decay ($R < 0.70$)** — Flagged for urgent verification or epistemic decay review.

### 15.3 2-Hop Personalized PageRank and `int8` Quantized Dot Product

For a query seed distribution $v_0$ over candidate SHAs and tunnel adjacency weights $a_{u \to v} = w_{u,v} \cdot \tau_{u,v}$ (excluding `tombstone` edges):

```text
P(u -> v) = a_{u -> v} / sum_{k} a_{u -> k}
p^{(t+1)} = (1 - alpha) * v_0 + alpha * (P^T p^{(t)}),   alpha = 0.85,  t = 0 .. hops-1
```

For optional offline dense vectors (`[vectors]`), each 384-dimensional L2-normalized embedding $e \in \mathbb{R}^{384}$ is quantized symmetrically into 384 signed bytes:

```text
q_i = clamp(round(e_i * 127.0), -127, 127)  in int8
cos_approx(q_query, q_doc) = sum_{i=0}^{383} (int32(q_query[i]) * int32(q_doc[i])) / (127.0 * 127.0)
```

Quantization shrinks vector storage 4x compared to raw `float32` (`384 B` vs `1,536 B` per drawer) and runs inside the Rust worker's in-memory `q8_load_arena` / `q8_dot_topn` loop with zero external vector database daemons.

### 15.4 Kuhn Anomaly Crisis Criterion (`wunderkammer`)

Let $A_{\text{open}}$ denote all `W:` records with `status = "open"`. `wunderkammer status` computes total anomaly pressure $\psi = \sum_{a \in A_{\text{open}}} a.\text{weight}$. The repository enters `PARADIGM_SHIFT_REQUIRED` when either:
- $|A_{\text{open}}| \ge \text{min\_open}$ (default `3`), OR
- $\psi > \theta_{\text{shift}}$ (default `1.50`).

---

## 16. Normative CLI Subcommand and MCP Tool Matrix

### 16.1 All 20 CLI Subcommands (`git-cortex`)

| # | Subcommand | Actions / Modes | Primary Mutability | Key Flags |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `init` | Repository bootstrap | Write | `--path`, `--bare`, `--reftable/--no-reftable`, `--preset`, `--wing-mode`, `--seed-workspace` |
| 2 | `remember` | Commit verbatim drawer | Write (Gate-0) | `--wing`, `--room`, `--hall`, `--id`, `--content\|--file\|--stdin`, `--aaak`, `--why`, `--transfer`, `--source-path`, `--source-blob-sha`, `--trailer`, `--require-tinbergen` |
| 3 | `switch` | Bind Cowan focus slot | Local index | `--slot (1..4)`, `--wing`, `--room`, `--force-evict` |
| 4 | `tunnel` | `link`, `walk` | Write / Read-only | `link`: `src_sha dst_sha --hall --boundary --weight --dir --tier --worker-id`; `walk`: `query --seed --wing --hall --hops --top-k --as-of --question-date --profile` |
| 5 | `kg` | `add`, `add-entity`, `query`, `timeline`, `invalidate` | Write / Read-only | `--subject`, `--predicate`, `--object`, `--valid-from`, `--valid-to`, `--as-of`, `--direction`, `--include-invalidated` |
| 6 | `diary` | `write`, `read` | Write (Gate-0) / Read | `--agent`, `--content\|--file\|--stdin`, `--wing`, `--room`, `--hall`, `--limit`, `--since` |
| 7 | `drawer` | `get`, `list`, `update`, `delete`, `dedup` | Read / Non-destructive write | `--id`, `--sha`, `--wing`, `--room`, `--hall`, `--include-historical`, `--threshold`, `--dry-run` |
| 8 | `wake-up` | Compact L0/L1 boot brief | Read-only | `--wing`, `--room`, `--limit`, `--max-chars` |
| 9 | `migrate` | `mempalace` | Read-only source / Write vault | `--source`, `--pii-policy redact\|quarantine_t3`, `--dry-run`, `--batch-size`, `--max-rows` |
| 10 | `mine` | 8-format + repo miner | Write (Gate-0) | `paths...`, `--preset`, `--state-db`, `--dry-run`, `--wing`, `--room`, `--hall`, `--pii-policy` |
| 11 | `brainstorm` | `dmn`, `llull`, `po`, `octopus`, `ecn` | Read / Causal-gated write | `--mode`, `--seed`, `--wings`, `--profile`, `--target`, `--parents`, `--promote-graft`, `--scm-json`, `--harm-threshold` |
| 12 | `attractor` | `list`, `pin`, `score` | Read / Write (`<= 12`) | `--id`, `--title`, `--query`, `--wing-hint`, `--priority`, `--text`, `--sha`, `--top-k` |
| 13 | `logbook` | `append`, `quintus` | Write / Verify | `--epoch`, `--locus`, `--drift-hops`, `--reserve-pct`, `--summary`, `--wing-tip`, `--quintus-verified` |
| 14 | `wunderkammer` | `status`, `add` | Read / Write | `--theta`, `--min-open`, `--wing`, `--paradigm`, `--weight`, `--summary`, `--status`, `--sha` |
| 15 | `capsule` | `health`, `synthesize`, `batch`, `codex` | Loopback / Offline | `--id`, `--title`, `--domain`, `--problem`, `--ifr`, `--novelty`, `--feasibility`, `--benefit`, `--cost`, `--hours`, `--no-offline-fallback` |
| 16 | `operad` | `export`, `verify`, `import` | Read / Signed Write | `--wing`, `--out`, `--max-taint T0..T3`, `--file`, `--secret` |
| 17 | `sleep` | Exclusive `flock` maintenance | Maintenance write | `--no-rehearse-due`, `--unverified-ttl-days`, `--apoptosis-days`, `--evaporation-rho`, `--no-rebuild-cache` |
| 18 | `status` | Vault and worker health | Read-only | `--due-limit` |
| 19 | `mve` | `MVE-1..MVE-4` probes | Isolated self-test | `--suite all\|MVE-1..4`, `--evolve-zpd`, `--work-dir` |
| 20 | `mcp` | Stdio JSON-RPC 2.0 server | Persistent server | `--repo` |

### 16.2 All 19 Stdio MCP Tools (`git-cortex mcp`)

Every tool returns a JSON-RPC 2.0 `tools/call` payload bounded to `<= 8,000` characters (`_MCP_ENVELOPE_RESERVE = 256`):

| # | MCP Tool Name | Required Args | Mapped Capability |
| :-: | :--- | :--- | :--- |
| 1 | `cortex_init` | *(none)* | Initialize wings, `reftable`, hooks, preset, and optional seed |
| 2 | `cortex_remember` | `content` | Gate-0 verbatim commit + `INDEX.aaak` + attractor score |
| 3 | `cortex_switch` | `slot` | Zero-churn Cowan `4 +- 1` focus slot switch |
| 4 | `cortex_tunnel` | `action` (`link\|walk`) | Single-line tunnel edge append or hybrid PPR recall |
| 5 | `cortex_brainstorm` | `mode` (`dmn\|llull\|po\|octopus\|ecn`) | Associative wandering, SAE collisions, PO grafts, Pearl `do(X)` |
| 6 | `cortex_attractor` | *(none)* | List, pin, or score Feynman standing attractors |
| 7 | `cortex_logbook` | *(none)* | Append Captain's Logbook or run Quintus-Locus mod-5 check |
| 8 | `cortex_wunderkammer` | *(none)* | Query Kuhn anomaly crisis status or record anomaly |
| 9 | `cortex_capsule_synthesize` | *(none)* | Synthesize P.0-P.15 Diamond dossiers (loopback or offline) |
| 10 | `cortex_operad` | `action` (`export\|verify\|import`) | Export, verify, or import `.opcap.json` capsules |
| 11 | `cortex_sleep` | *(none)* | `flock`-locked worker shard merge, decay, cruft, cache rebuild |
| 12 | `cortex_status` | *(none)* | Active focus slots, ZPD due queue, Wunderkammer, Rust health |
| 13 | `cortex_mve` | *(none)* | Automated `MVE-1..MVE-4` falsification regression suite |
| 14 | `cortex_kg` | `action` (`add\|add_entity\|query\|timeline\|invalidate`) | Bi-temporal Knowledge Graph CRUD and `as_of` queries |
| 15 | `cortex_diary` | *(none)* | Gate-0-protected specialist agent diary read/write |
| 16 | `cortex_drawer` | `action` (`get\|list\|update\|delete\|dedup`) | Verbatim drawer inspection, supersession, tombstone, dedup |
| 17 | `cortex_wake_up` | *(none)* | Compact L0 identity + L1 essential memory brief |
| 18 | `cortex_migrate` | *(none)* | Read-only `?mode=ro` MemPalace keyset migration |
| 19 | `cortex_mine` | `paths` | 8-format transcript and `.gitignore`-aware codebase mining |

---

## 17. Rust NDJSON Request and Response Schemas

All requests and responses on `git-cortex-rs --worker` are single-line UTF-8 JSON objects terminated by `\n`. Selected normative payload contracts:

### 17.1 `q8_load_arena` and `q8_dot_topn`

```json
{"op":"q8_load_arena","arena_key":"repo-hash-v1","dim":384,"shas":["<sha1>","<sha2>"],"vectors_b64":"<base64_int8_concat>"}
```
Response:
```json
{"ok":true,"arena_key":"repo-hash-v1","count":2,"dim":384}
```

```json
{"op":"q8_dot_topn","arena_key":"repo-hash-v1","query_b64":"<base64_384_int8>","top_n":20,"min_score":0.15}
```
Response:
```json
{"ok":true,"results":[{"sha":"<sha1>","score":0.8742}]}
```

### 17.2 `smt_solve`

```json
{
  "op": "smt_solve",
  "constraints": [
    {"id": "git_split_sparse_mutex", "kind": "mutex", "vars": ["core_split_index", "sparse_index"]},
    {"id": "cowan_slot_bound", "kind": "le", "var": "active_focus_slots", "rhs": 4}
  ],
  "variables": {"active_focus_slots": [1, 4], "core_split_index": false, "sparse_index": true}
}
```
Response (`SAT` or `UNSAT` with exact `conflict_core`):
```json
{"ok":true,"status":"SAT","sat":true,"witness":{"active_focus_slots":1,"core_split_index":false,"sparse_index":true},"conflict_core":[]}
```

### 17.3 `causal_do`

```json
{
  "op": "causal_do",
  "nodes": [
    {"id": "X", "value": 0.0},
    {"id": "Y", "parents": [{"id": "X", "weight": -0.5}]}
  ],
  "intervention": {"node": "X", "value": 1.0},
  "baseline_value": 0.0,
  "target": "Y",
  "harm_threshold": 0.25
}
```
Response:
```json
{"ok":true,"baseline":0.0,"post_intervention":-0.5,"ace":-0.5,"counterfactual_harm":false}
```

---

## Appendix A: Normative Interoperability and Negative Test Vectors

Implementations claiming Profile A through D conformance MUST satisfy these golden positive and negative vectors:

### A.1 Positive Vectors (`V1`–`V6`)

| ID | Subsystem | Input Condition | Expected Deterministic Output |
| :-: | :--- | :--- | :--- |
| **V1** | `seal_quipu` | `payload = "abc"` | `sha256 = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"`, `quipu_knot` starts with `"QKP-ba7816bf-"` |
| **V2** | `hybrid_recall` | Query `"гіпокампальне барування"`, doc `d1 = "hippocampal barcoding episodic memory"` | `translit_query = "hipokampalne baruvannia"`, top hit `d1`, `anchor_overlap > 0.0` |
| **V3** | `ppr_walk` | Seed `["s1"]`, edges `s1->s2 (w=0.9, p=1.5)`, `s2->s3 (w=0.8, p=1.0)` | `score(s2) > score(s3) > 0.0` |
| **V4** | `q8_dot_topn` | `dim=4`, `vectors_b64="fwAAAAB/AAA="`, `query_b64="fwAAAA=="`, `top_n=1` | Top hit `s1` with `abs(score - 1.0) < 1e-6` |
| **V5** | `hook_gate` | Commit body containing synthetic `"cortex@test.local"` | `scan_secret_label = None` (PASS, exit `0`) |
| **V6** | `plan_weave_waves` | Tasks `A(W={f1})`, `B(W={f2})`, `C(R={f1,f2}, W={f3}, deps={A,B})` | Deterministic waves `[["A", "B"], ["C"]]` |

### A.2 Negative Vectors (`NEG-01`–`NEG-08`)

| ID | Subsystem | Invalid Input | Required Failure Behavior |
| :-: | :--- | :--- | :--- |
| **NEG-01** | Gate-0 | Content matching `ghp_` + 20 alphanumeric chars or `AKIA` + 16 uppercase alphanumeric chars | Blocked with `EXIT_GATE0_BLOCK = 3` (`github_token` / `aws_access_key`) |
| **NEG-02** | Gate-0 | Real email `user@example.com` or `+380501234567` | Blocked with `EXIT_GATE0_BLOCK = 3` (`email_pii` / `phone_intl`) |
| **NEG-03** | Focus Router | Activating 5th slot without `--force-evict` | Raises `CapacityError` (`EXIT_WIP_LIMIT = 5`) |
| **NEG-04** | SMT Solver | `core_split_index = true` AND `sparse_index = true` | `status = "UNSAT"`, `conflict_core = ["git_split_sparse_mutex"]` |
| **NEG-05** | Note Codec | Note containing embedded `\n`, `\x00`, or `w=NaN` | Raises `ValueError` before any `git notes` write |
| **NEG-06** | Operad Verify | Cyclic wiring `a -> b -> a` or missing HMAC signature | `wiring_valid = false` / `signature_valid = false`, `verified = false` |
| **NEG-07** | CLI Path Guard | Writable `--out /repo/.git/config` or path escaping allowed roots | Blocked with `EXIT_GATE0_BLOCK = 3` (`CWE-22`) |
| **NEG-08** | Epistemic Firewall | Retrieval-only receipt omitting `"end_to_end_qa": {"evaluated": false}` | Fails benchmark conformance check (`EARS-36`) |
