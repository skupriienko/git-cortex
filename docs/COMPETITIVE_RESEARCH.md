# Competitive Research — `git-cortex`

## Executive Summary

Across the 2025–2026 AI agent memory landscape, competing systems split into two camps: (1) **daemon-backed semantic memory platforms** (`Mem0`, `Zep / Graphiti`, `Letta`, `Cognee`, `LangMem`) that require external vector/graph databases and spend LLM tokens summarizing writes, and (2) **local-first / Git-native tools** (`MemPalace`, `Basic Memory`, `Entire CLI`, `git-notes-memory`) that eliminate cloud dependencies but lack formal multi-writer shard merging, static Gate-0 secret scanning, or causal `do(X)` promotion gates.

**`git-cortex`** (`v1.1.0`, `dependencies = []`) is the only architecture uniting lossless Git `>= 2.45` (`reftable`) verbatim storage, append-only `cat_sort_uniq`-safe `refs/notes/*` plasticity, ephemeral `?mode=ro` SQLite `FTS5` + 2-hop Personalized PageRank + optional `int8` `dense_q8` RRF, sharded multi-agent note concurrency (`0` lost updates under 8 workers), and a Pure Safe Rust (`#![forbid(unsafe_code)]`) microkernel.

> **Epistemic Metric Firewall:** Retrieval Recall (`R@5`, `R@10`, `NDCG@10`) measures whether the gold session entered top-$K$ context and is strictly separated from End-to-End LLM QA Accuracy (`J`, `F1`, `EM`). `git-cortex` external benchmark receipts record `"end_to_end_qa": {"evaluated": false}`.

## Key Research Findings (With Verified Primary Citations)

1. **Benchmark Scores Depend Heavily on Evaluation Harnesses & Metric Definitions:** Industry comparisons across `Mem0`, `Zep / Graphiti`, `Letta`, and `Cognee` use `LongMemEval`, `LoCoMo`, and `BEAM`, but vendor-published LLM QA scores fluctuate across harnesses and cannot be equated with raw retrieval recall ([Mnemoverse analysis](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFYKwRWxEdsSoRniiHrQyowX5LCy6UbT4T8NwQDdgHF6kXXziKy-EFWZUFHW-syxMEwxZJDPD79IOBJFbTmlLq2z0b_7cUuGJVl7huDTe9vUlrKiU8KQV2EVY09U5N4Xs1vo_idSz6Xw8lnVuRnns5GXpyT9SI=); [Cognee benchmark discussion](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEvHle32Aodnar0oEVxoSymjUd4ajcezn3QMV4w1mfz0AzFT-CkC-ni-UrLtsE4F-SXBtLmbdSMk4xpC2O_HzxjiIV_6KyRVxctlmGzL4D_xR3_PBt7T-ybZx5V_SmLylQ2KOBddBhc0q5Cw==)).
2. **Shift from Lossy Write-Time Summarization to Verbatim Storage:** Early memory layers extracted LLM summaries on write, discarding exact code identifiers and debugging paths. Systems like **MemPalace** (`wings`/`rooms`/`drawers`) and **Basic Memory** (Markdown + YAML frontmatter + SQLite `FTS5`) popularized preserving verbatim source-grounded artifacts ([MemPalace](https://github.com/milla-jovovich/mempalace) / [mempalace.tech](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFomlIRXgWnn9wDMujdctK4FqSU_LRceuEy20Zg1NZoON8xufGBc4YFwHur9gwmDnxBNTNdD941fG2EArZsCW48T3WeiTwb6tZFoD1yLV9Y_uA=); [Basic Memory](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEnjJxKvTP_46NMgs50MQVktcP9gAwMqYhqcYy6YhsyqcqGZY0JYAZsoid2aH6o53xXi41TGmqBjHOaEI1snboxvilntT9routWs6Ci-MgfLQRBQ3mXQSVVBPSExgBRqP4oayX_tHhR2UBPSPrzx42xe6uMq29Ke0D8jrFGQXJ7)).
3. **Personalized PageRank (PPR) Over Knowledge Graphs Unlocks Multi-Hop Recall:** **HippoRAG** (2024) and **HippoRAG 2** (2025) demonstrated that hippocampal-inspired indexing combining passage integration with PPR resolves multi-hop associative recall gaps without sacrificing single-hop factual precision ([HippoRAG, arXiv](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEYvxZqdDhIz2r_QjEfsiINKOKdW8lK6KaQy9OoCNCeaV-inWqkrF3L0fyiZYX-bHaJfn3Yw-JE0ZCLaC4fjtRfuGqZwm8t48vZvmiEjsnfuYbfH4Wj7O0YEw==); [HippoRAG 2, arXiv](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFaRmXxn8aptxMVsUYZaMSFR_8Q-JY_-j8rFRekeGkdElS5Sao9dvfx5y3wLpAh8ffMyggPgsR6NK081t2fuGbj51MA2jKvVJTVgvIYCzDsVeoEm9uYA==)).
4. **Git 2.45+ `reftable` Eliminates Reference-Scaling Bottlenecks:** Replacing loose-file / packed-ref storage with LSM-inspired `reftable` enables fast atomic transactions over millions of refs, making Git plumbing viable for sharded multi-agent notes and Wing refs without external databases.
5. **SQLite `FTS5` Remains the Gold Standard for Zero-Daemon Lexical Recall:** Embedded BM25 ranking, prefix queries, and phrase matching inside a disposable `?mode=ro` sidecar deliver single-digit millisecond latency with zero background processes ([SQLite FTS5 literature](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQGSEoWKXDKXNgU8en1m3DQHllI3oOjp7g1ARy4kSmdrE4fQif0NO6cIb5j4kArVb8b6UAUVHtipt3-_4-jvE5blQUbD75Zilrnq77hzLy7R84ZDozj77v9eTQ==)).
6. **Bi-Temporal Fact Validity Solves Contradiction Drift:** **Zep / Graphiti** highlighted that tracking valid time alongside transaction time prevents stale facts from overwriting updated state in long-horizon enterprise workflows ([Context Studios comparison](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHABV1-J9T7OSLfHbk5oF05lv4fxAYSmetOr8UscfiPzfAOgA0k2ggJaz6oC40HpVbGF2B-ZpPEViKNBH-uMhAiQVNcsi0bt3ynm8g5m_50y-Cshc-nQcsaA69mB9zlbygrE2kwB9cQsmX-vb17QiUW1zSWpv0BoQ_T8Q==)).
7. **Git-Native Provenance Anchors Agent Work to Repository History:** **Entire CLI** captures session transcripts in Git commits for line-level AI-vs-human attribution, reinforcing developer preference for version-controlled local truth ([Entire CLI overview](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHUWrCUkJ8--Mqrm_3QDMk_IYYJncs7vZctWfCXnW7lapJ3O7tPmb1WW6M5TRAXJhg7lzUEBuH0yLp1Re3YwzvVwzfBLMTovZvY2q3SIv7JitCfbzrpFmGrTiBOsuaR1L8mlUutYJURsILXz2w-GLR88q6N2FU8kRiu2gXZfw==)).

## Named Competitor Profiles

### 1. Mem0 / OpenMemory
- **Architecture:** Drop-in universal memory layer combining vector storage (Qdrant) and optional graph DB (Neo4j/Memgraph) with LLM-driven fact extraction and deduplication.
- **Strengths:** Broad Python/TypeScript SDK ecosystem, managed cloud option, easy chatbot onboarding.
- **Weaknesses:** High write-time LLM token cost, lossy extraction can drop exact code symbols, requires running vector/graph daemons, async write races reported in multi-writer setups.

### 2. Zep / Graphiti
- **Architecture:** Temporal knowledge-graph engine (Neo4j / FalkorDB / Neptune) modeling fact validity intervals and contradiction tracking.
- **Strengths:** Strong temporal state-change tracking and enterprise CRM/support workflow fit.
- **Weaknesses:** Heavy graph-database infrastructure, high write-time LLM extraction cost, not Git-native and lacks built-in Gate-0 secret scanning.

### 3. Letta (formerly MemGPT)
- **Architecture:** OS-inspired tiered memory (core, recall, archival) backed by Postgres+`pgvector` or Git Markdown `MemFS`, where the agent edits its own memory in-loop.
- **Strengths:** High autonomy for long-running self-editing agents; `MemFS` aligns with Git-based workflows.
- **Weaknesses:** Requires server infrastructure for Postgres mode; lacks static Gate-0 secret scanning and sharded `cat_sort_uniq` note merging.

### 4. MemPalace (`3.12`)
- **Architecture:** Verbatim hierarchical storage (`wings`/`rooms`/`drawers`) backed by ChromaDB HNSW, ONNX MiniLM embeddings, and SQLite KG with 19+ MCP tools.
- **Strengths:** Zero-LLM verbatim preservation, strong `LongMemEval` recall (`96.6%` raw), cross-platform agent hooks.
- **Weaknesses:** Higher memory footprint (`810.88 MB` RSS in `W6` baseline vs `50.32 MB` `git-cortex` `[stdlib]` / `308.37 MB` `[vectors]`), HNSW corruption risk, unlocked concurrent MCP writes.

### 5. Basic Memory (`bm`)
- **Architecture:** Local-first Markdown files with YAML frontmatter as source of truth, paired with a derived SQLite `FTS5` index and rich CLI/MCP tooling.
- **Strengths:** Human-readable, Obsidian-compatible, zero-LLM indexing, multi-project CLI (`bm project add`).
- **Weaknesses:** Loose directory layout without Git `reftable` atomic transactions, no sharded multi-agent merge guarantees, no Pearl `do(X)` causal promotion gate.

### 6. Cognee
- **Architecture:** Graph-native local-first memory pipeline ingesting documents/codebases into poly-store backends (LanceDB/Qdrant + Ladybug/Neo4j).
- **Strengths:** Deep relationship mapping across heterogeneous enterprise files and codebases.
- **Weaknesses:** Heavy dependency tree (`30+` packages), Neo4j memory overhead, high write-time ingestion cost.

### 7. Entire CLI
- **Architecture:** Git-native provenance tracker anchoring AI coding session transcripts inside Git commits for line-level AI-vs-human attribution.
- **Strengths:** Native Git history integration across Claude Code, Codex, and Gemini CLI.
- **Weaknesses:** Focused on session attribution rather than hybrid `FTS5` + PPR + bi-temporal cognitive recall.

## 10-Dimension Competitive Comparison Matrix

| Dimension | **`git-cortex` (`v1.1.0`)** | **Mem0** | **Zep / Graphiti** | **Letta** | **MemPalace** | **Basic Memory** | **Cognee** | **Entire CLI** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Primary Storage** | Git `reftable` + `?mode=ro` SQLite | Qdrant + Neo4j | Neo4j / FalkorDB | Postgres / `MemFS` | ChromaDB + SQLite | Markdown + SQLite | Poly-store (Lance/Neo4j) | Git commits |
| **2. Background Daemons Required** | `0` | Yes (DBs) | Yes (Graph DB) | Yes (server) | Embedded | `0` | Yes (multi-store) | `0` |
| **3. Write-Time LLM Cost** | `$0` (verbatim) | High | Very High | Mod-High | `$0` (opt. Haiku) | `$0` | High | `$0` |
| **4. Hybrid Recall (`FTS5` + PPR + Vec)** | Yes (RRF `k=60`) | Vector + Graph | Vector + BM25 + BFS | Tiered | HNSW + KG | `FTS5` | Vector + Graph | Log/blame |
| **5. Bi-Temporal `as_of` Queries** | Yes (`B:` notes) | No | Yes (core) | No | No | No | Partial | Commit time |
| **6. Multi-Agent Concurrency Loss** | `0` (`W5`, sharded) | Async races | Hist. races | Server locks | Unlocked MCP | `config.json` races | DB locks | Git commits |
| **7. Static Gate-0 Secret/PII Firewall** | Yes (11 classes) | No | No | No | No | No | No | No |
| **8. Causal `do(X)` Promotion Gate** | Yes (`exit 7`) | No | No | No | No | No | No | No |
| **9. Runtime Python Dependencies** | `0` (stdlib) | Heavy | Heavy | Heavy | ChromaDB/ONNX | Moderate | `30+` deps | Local CLI |
| **10. Stdio MCP Tool Surface** | Yes (19 tools) | Optional | Optional | Optional | Yes (19+ tools) | Yes | Optional | CLI-first |

## Benchmark Separation Summary (`v1.0.0` / Audited `89d04196` Baseline)

- **`LongMemEval_S` (`500q`, `23,867` sessions):** `[stdlib]` `90.80%` R@5 / `93.00%` R@10 (`NDCG@10 0.8009`); `[vectors]` `97.20%` R@5 / `99.60%` R@10 (`NDCG@10 0.8796`).
- **`LoCoMo` (`1,986q`):** `[stdlib]` `94.65%` R@10 (`88.75%` R@5, `p95 12.30 ms`); `[vectors]` `87.59%` R@10 due to `all-MiniLM-L6-v2` 128-token truncation.
- **Latency & RSS (`W6`, `1k` drawers):** `[stdlib]` `8.91 ms` p95 / `50.32 MB` RSS; `[vectors]` `25.58 ms` p95 (`top_k=10` arena) / `308.37 MB` RSS; MemPalace `3.12.0` measured `465.07 ms` p95 / `810.88 MB` RSS.

## When Competitors Are Strictly Superior

- **Choose `Mem0` (managed cloud)** when you want zero-ops SaaS memory extraction with turnkey TypeScript/Python SDKs and no local Git repository.
- **Choose `Zep / Graphiti`** when your workload is dominated by fast-changing enterprise CRM entities requiring managed temporal graph queries over a dedicated graph cluster.
- **Choose `Letta`** when you want a full stateful agent runtime where the LLM autonomously manages core, recall, and archival memory blocks via a server loop.
- **Choose `Basic Memory`** when human Obsidian browsing of plain Markdown files in a flat directory matters more than Git `reftable` atomic refs, sharded multi-agent writes, or Gate-0 security hooks.
- **Choose `Postgres` / `Redis` / `Kafka`** for high-throughput OLTP or multi-region active-active mutable state exceeding Git `reftable` local-first throughput.

## Detailed Trade-Off Analysis by Workload

### 1. Multi-Agent Coding Swarms
- When 4–8 parallel coding agents annotate shared repositories, naive unsharded `git notes` loses `51.0%` of updates under contention (`W5`).
- `git-cortex` isolates writes to `refs/notes/workers/<id>/<kind>` and merges atomically under exclusive `flock` during `sleep` (`0` lost updates).
- Cloud memory layers (`Mem0`, `Supermemory`) avoid Git lock contention via external databases, at the cost of running daemons and paying write-time LLM extraction tokens.

### 2. Long Multi-Turn Conversational Recall
- On `LoCoMo` (`1,986q`), `git-cortex` `[stdlib]` reaches `94.65%` R@10 because SQLite `FTS5` indexes 100% of every session's text.
- `all-MiniLM-L6-v2` truncates inputs past `128` tokens, lowering `[vectors]` `LoCoMo` recall to `87.59%` R@10 while boosting `LongMemEval_S` paraphrase recall to `97.20%` R@5 / `99.60%` R@10.
- Teams needing single-mode dense vector dominance across 1,000-token dialogue windows should pair `[vectors]` with `[stdlib]` RRF or wait for multi-chunk pooling.

### 3. Security & Secret Hygiene
- Agent memories frequently capture terminal logs, stack traces, and config snippets that accidentally contain API keys or PII.
- `git-cortex` enforces an 11-class deterministic Gate-0 firewall at both `remember` and Git `reference-transaction [prepared]` (`exit 3`).
- Competing local-first tools (`MemPalace`, `Basic Memory`, `GitMem`) do not enforce native Git ref-transaction secret scanning out of the box.

### 4. Causal & Temporal Correctness
- Standard vector stores return semantically similar stale facts without distinguishing valid time from transaction time.
- `git-cortex` combines `B:` bi-temporal triples (`as_of` queries) with Pearl Level-3 `do(X)` counterfactual gating (`harm_threshold = 0.25`, `exit 7`) before promoting speculative `refs/replace/*` grafts.

## Migration & Evaluation Recommendations

1. **From `MemPalace`:** Run `git-cortex migrate mempalace` (`?mode=ro` keyset pagination with `--pii-policy redact|quarantine_t3`).
2. **From Raw Transcripts:** Run `git-cortex mine` across `claude_code`, `codex`, `gemini_cli`, `agy_transcript`, `claude_ai`, `chatgpt`, `slack`, and `markdown`.
3. **Evaluate on Your Own Corpus:** Separate retrieval recall (`R@5`/`R@10`) from end-to-end LLM QA accuracy (`J`/`F1`/`EM`) when benchmarking against `Mem0`, `Zep`, or `Letta`.
4. **Keep `[stdlib]` as Baseline:** Measure `W6` latency (`8.91 ms` p95 / `50.32 MB` RSS) before enabling optional `[vectors]` (`onnxruntime`, `tokenizers`, `numpy`).

## References Index

- [Mem0 vs Zep vs Letta vs Cognee — Mnemoverse](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFYKwRWxEdsSoRniiHrQyowX5LCy6UbT4T8NwQDdgHF6kXXziKy-EFWZUFHW-syxMEwxZJDPD79IOBJFbTmlLq2z0b_7cUuGJVl7huDTe9vUlrKiU8KQV2EVY09U5N4Xs1vo_idSz6Xw8lnVuRnns5GXpyT9SI=)
- [AI Agent Memory Architecture Comparison — Context Studios](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHABV1-J9T7OSLfHbk5oF05lv4fxAYSmetOr8UscfiPzfAOgA0k2ggJaz6oC40HpVbGF2B-ZpPEViKNBH-uMhAiQVNcsi0bt3ynm8g5m_50y-Cshc-nQcsaA69mB9zlbygrE2kwB9cQsmX-vb17QiUW1zSWpv0BoQ_T8Q==)
- [Benchmark Scrutiny — Cognee](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEvHle32Aodnar0oEVxoSymjUd4ajcezn3QMV4w1mfz0AzFT-CkC-ni-UrLtsE4F-SXBtLmbdSMk4xpC2O_HzxjiIV_6KyRVxctlmGzL4D_xR3_PBt7T-ybZx5V_SmLylQ2KOBddBhc0q5Cw==)
- [HippoRAG — arXiv (2024)](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEYvxZqdDhIz2r_QjEfsiINKOKdW8lK6KaQy9OoCNCeaV-inWqkrF3L0fyiZYX-bHaJfn3Yw-JE0ZCLaC4fjtRfuGqZwm8t48vZvmiEjsnfuYbfH4Wj7O0YEw==)
- [HippoRAG 2 — arXiv (2025)](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFaRmXxn8aptxMVsUYZaMSFR_8Q-JY_-j8rFRekeGkdElS5Sao9dvfx5y3wLpAh8ffMyggPgsR6NK081t2fuGbj51MA2jKvVJTVgvIYCzDsVeoEm9uYA==)
- [MemPalace](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQFomlIRXgWnn9wDMujdctK4FqSU_LRceuEy20Zg1NZoON8xufGBc4YFwHur9gwmDnxBNTNdD941fG2EArZsCW48T3WeiTwb6tZFoD1yLV9Y_uA=)
- [Basic Memory](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQEnjJxKvTP_46NMgs50MQVktcP9gAwMqYhqcYy6YhsyqcqGZY0JYAZsoid2aH6o53xXi41TGmqBjHOaEI1snboxvilntT9routWs6Ci-MgfLQRBQ3mXQSVVBPSExgBRqP4oayX_tHhR2UBPSPrzx42xe6uMq29Ke0D8jrFGQXJ7)
- [Entire CLI Overview](https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQHUWrCUkJ8--Mqrm_3QDMk_IYYJncs7vZctWfCXnW7lapJ3O7tPmb1WW6M5TRAXJhg7lzUEBuH0yLp1Re3YwzvVwzfBLMTovZvY2q3SIv7JitCfbzrpFmGrTiBOsuaR1L8mlUutYJURsILXz2w-GLR88q6N2FU8kRiu2gXZfw==)

## Appendix: Version & Maintenance Cadence

- **Last Verified Against:** `git-cortex v1.1.0` (`pyproject.toml`, `requires-python = ">=3.11"`, `dependencies = []`).
- **Next Review Trigger:** Multi-chunk pooling for `all-MiniLM-L6-v2` (resolving the 128-token `LoCoMo` caveat) or new Git `reftable` / `MemPalace` releases.
- **Evidence Standard:** Every benchmark claim cites its exact metric (`R@5`, `R@10`, `NDCG@10`, `W5`, `W6`) and keeps retrieval recall strictly separated from end-to-end LLM QA accuracy.


