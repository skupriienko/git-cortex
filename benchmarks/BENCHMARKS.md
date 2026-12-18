# `git-cortex` Benchmarks and Competitive Evaluation (`v1.0.0`)

> **Epistemic Firewall (`EARS-36`):** Every benchmark receipt in this repository strictly separates **Retrieval Recall** (`R@1`, `R@5`, `R@10`, `NDCG@10`, `MRR`) from **End-to-End LLM QA Accuracy** (`token_f1`, `exact_match`, LLM-as-a-Judge $J$). All retrieval-only receipts under `benchmarks/results/` enforce `"end_to_end_qa": {"evaluated": false}`. Retrieval recall verifies whether the ground-truth session or drawer entered top-$K$ context. It is never equated with generative QA accuracy.

---

## 1. Executive Summary (`v1.0.0`, Audited `v0.3.2` Baseline `89d04196`)

Independent read-only audit over the frozen `v0.3.2` release-candidate snapshot (`89d04196`, whose core storage, retrieval, and Pure Safe Rust `#![forbid(unsafe_code)]` microkernel `git-cortex-rs` ship unchanged in `v1.0.0`) verified zero hard failures across external benchmarks, local arenas, concurrency stress tests, and security gates:

1. **Full `LongMemEval_S` (`500` questions, `23,867` sessions, `0` LLM calls)** — `git-cortex v1.0.0 [vectors]` reaches **`97.20%` R@5** and **`99.60%` R@10 (`498/500`)** (`R@1 = 81.20%`, `NDCG@10 = 0.8796`, `MRR = 0.8801`), exceeding MemPalace's published raw `96.6%` R@5 baseline while hitting **`100.00%` R@10** on five of six official categories. Zero-dependency `[stdlib]` achieves **`90.80%` R@5 / `93.00%` R@10** with `dependencies = []`.
2. **Full `LoCoMo` (`10` conversations, `1,986` QA pairs / `1,982` with evidence, `0` LLM calls)** — Zero-dependency `git-cortex v1.0.0 [stdlib]` reaches **`94.65%` R@10** (`R@1 = 63.17%`, `R@5 = 88.75%`, `NDCG@10 = 0.7709`, `MRR = 0.7426`, `p50 = 8.03 ms`, `p95 = 12.30 ms`), beating MemPalace's published `hybrid_v5` `88.9%` R@10 by **`+5.75 pp`** without external dependencies.
3. **Sub-100 ms Git Plumbing and Sub-15 ms Warm Recall (`MVE-2`)** — Single-stream `git -c core.fsync=none fast-import` lowers sequential `remember @ 1,000` drawers p50 by 3.3x to 4.6x, reaching **`64.46 ms`** (`stdlib`) and **`81.00 ms`** (`vectors`). Warm `MVE-2` (`1,000` drawers, `200` queries, `top_k=5`, full ONNX `dense_q8`) measures **`6.94 ms` p95** with `RustBridge` and **`11.09 ms` p95** with pure-Python fallback (`checksum_parity = true`).
4. **Zero-Daemon Safety, Memory Footprint, and Multi-Agent Concurrency** — An 8-worker concurrency stress test (`W5`) records **`0` lost updates** compared to `51.0%` (`49/96`) silent loss on unsharded `git notes`. Peak resident memory (`VmHWM`) stays at **`50.32 MB`** (`stdlib`) and **`308.37 MB`** (`vectors`) compared to **`810.88 MB`** on `MemPalace 3.12.0` (`ChromaDB 1.5.9`). Gate-0 blocks `4/4` secret/PII probes, Pearl `do(X)` blocks harmful grafts, and `HEAD` blob comparison detects `100%` of stale code references.

---

## 2. Full External Datasets (`LongMemEval_S 500q` and `LoCoMo 1,986q`)

Dataset integrity is pinned by SHA-256 in `benchmarks/data/MANIFEST.json`. Raw JSON datasets live out-of-tree at `~/.cache/git-cortex/benchmarks/data/` and are never committed to Git.

| Dataset | Bytes | SHA-256 | Scale |
| :--- | ---: | :--- | :--- |
| `longmemeval_s_cleaned.json` | `277,383,467` | `d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442` | `500` questions (`23,867` sessions) |
| `locomo10.json` | `2,805,274` | `79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4` | `10` conversations (`1,986` QA / `1,982` with evidence) |

### 2.1 `LongMemEval_S` (`500` Questions, Retrieval Recall Only, `end_to_end_qa.evaluated = false`)

| Category | `n` | `[vectors]` R@1 / R@5 / R@10 | `[vectors]` NDCG@10 / MRR | `[stdlib]` R@1 / R@5 / R@10 | `[stdlib]` NDCG@10 / MRR |
| :--- | :-: | :---: | :---: | :---: | :---: |
| **`knowledge-update`** | `78` | `0.9103` / `0.9872` / **`1.0000`** | `0.9421` / `0.9431` | **`0.9615`** / `0.9872` / `0.9872` | `0.9524` / `0.9744` |
| **`multi-session`** | `133` | `0.8722` / **`0.9925`** / **`1.0000`** | `0.8860` / `0.9257` | `0.7669` / `0.9023` / `0.9398` | `0.7498` / `0.8273` |
| **`single-session-assistant`** | `56` | `0.8393` / `0.9821` / **`1.0000`** | `0.9196` / `0.8935` | `0.7500` / `0.8214` / `0.8393` | `0.7984` / `0.7850` |
| **`single-session-preference`** | `30` | `0.5000` / `0.8667` / **`1.0000`** | `0.7410` / `0.6591` | `0.4333` / `0.7000` / `0.8000` | `0.6277` / `0.5714` |
| **`single-session-user`** | `70` | `0.7000` / `0.9857` / **`1.0000`** | `0.8604` / `0.8140` | **`0.8714`** / `0.9714` / `0.9857` | `0.9273` / `0.9087` |
| **`temporal-reasoning`** | `133` | `0.8120` / `0.9549` / `0.9850` | `0.8612` / `0.8766` | `0.6767` / `0.9173` / `0.9248` | `0.7367` / `0.7720` |
| **Overall (`500q`)** | **`500`** | **`0.8120` / `0.9720` / `0.9960`** | **`0.8796` / `0.8801`** | **`0.7660` / `0.9080` / `0.9300`** | **`0.8009` / `0.8268`** |

- Cold single-query repo latency (building a fresh ~48-session repo per question and executing one cold query): `p50 = 366.47 ms` (`p95 = 1,650.02 ms`) for `[vectors]` and `p50 = 232.01 ms` (`p95 = 1,271.84 ms`) for `[stdlib]`.
- Published reference baseline: MemPalace `3.12.0` reports `96.6%` R@5 (`0.889` NDCG@10) raw no-LLM and `98.4%` R@5 (`99.8%` R@10) `hybrid_v4` on a 450-question held-out split.

### 2.2 `LoCoMo` (`1,986` QA / `1,982` With Evidence, Retrieval Recall Only, `end_to_end_qa.evaluated = false`)

| Category | `n` | `[stdlib]` R@1 / R@5 / R@10 | `[stdlib]` p50 / p95 (ms) | `[vectors]` R@1 / R@5 / R@10 | `[vectors]` p50 / p95 (ms) |
| :--- | :-: | :---: | :---: | :---: | :---: |
| **1 - Multi-hop** | `282` | `0.5177` / `0.8582` / **`0.9468`** | `7.60` / `12.47` | `0.4610` / `0.8262` / `0.9326` | `7.44` / `12.52` |
| **2 - Temporal** | `321` | `0.6106` / `0.8505` / **`0.9097`** | `7.94` / `13.10` | `0.5265` / `0.7445` / `0.8598` | `7.61` / `13.05` |
| **3 - Open-domain** | `92` | `0.2935` / `0.6848` / **`0.7826`** | `8.22` / `15.19` | `0.3152` / `0.6304` / `0.7500` | `8.00` / `15.57` |
| **4 - Single-hop** | `841` | `0.6813` / `0.9108` / **`0.9643`** | `8.20` / `12.19` | `0.5054` / `0.7872` / `0.8763` | `8.65` / `14.61` |
| **5 - Adversarial** | `446` | `0.6951` / `0.9305` / **`0.9731`** | `7.81` / `11.49` | `0.5448` / `0.8206` / `0.8767` | `8.59` / `12.56` |
| **Overall (`1,982q`)** | **`1,982`** | **`0.6317` / `0.8875` / `0.9465`** | **`8.03` / `12.30`** | `0.5025` / `0.7861` / `0.8759` | `8.26` / `13.70` |

> **Honest Mode-Split Caveat (128-Token MiniLM Window on `LoCoMo`):** Multi-turn `LoCoMo` session drawers exceed `all-MiniLM-L6-v2`'s `128`-token input cap. Truncating mid-session and late-session turns weakens the dense vector (`87.59%` R@10), whereas `[stdlib]` FTS5 BM25 + concept anchors + trigrams index **100% of every session's text** (`94.65%` R@10, `+7.06 pp`). Conversely, `LongMemEval_S` poses heavy lexical paraphrases across ~48 diverse sessions where dense similarity lifts `single-session-preference` (`80.0% -> 100.0%` R@10) and `single-session-assistant` (`83.93% -> 100.0%` R@10). Neither single mode clears both external benchmarks simultaneously yet. Windowed multi-chunk passage pooling is the primary planned improvement for `v1.1`.

---

## 3. Local Arena Benchmarks (`W1..W6`) and Known Caveats

Measured in isolated temporary arenas comparing `git-cortex v1.0.0` against `MemPalace 3.12.0` (`ChromaDB 1.5.9`, `onnxruntime 1.30.0`, offline `all-MiniLM-L6-v2`), raw `SQLite FTS5`, and `Naive Git-Notes`:

| Metric (`W1..W6`, Local Arena) | `git-cortex v1.0.0` (`stdlib` / `vectors`) | `MemPalace 3.12.0` | `SQLite FTS5` | `Naive Git-Notes` |
| :--- | :---: | :---: | :---: | :---: |
| **`W1` Overall R@1 / R@5 / NDCG@10** | `0.600`/`0.733`/`0.688` \| **`0.800`/`0.967`/`0.898`** | `0.667`/`0.967`/`0.867` (`raw`) | `0.433`/`0.700`/`0.602` | `0.367`/`0.533`/`0.485` |
| **`W1a` Paraphrase R@5 / R@1** | `0.417`/`0.167` \| **`0.917`/`0.500`** | `0.917`/`0.750` (`raw`) | `0.333`/`0.250` | `0.083`/`0.000` |
| **`W1c` Pref Update R@1 / Stale Top-1** | `0.750`/`0.000` \| **`1.000`/`0.000`** | `0.125` / **`0.875`** | `0.000` / **`1.000`** | `0.125` / `0.750` |
| **`W2a` Relative Temporal R@1 / R@5** | **`1.000` / `1.000`** (both) | `0.917` / `1.000` (`hybrid_v2`) | `0.667` / `0.917` | `0.667` / `0.833` |
| **`W2b` Bitemporal KG `as_of`** (`n=10`) | **`1.000`** (`0` bugs) | `1.000` *(unitemporal)* | N/A | N/A |
| **`W3a` UK/EN In-Anchor & OOB R@5** | **`1.000` / `1.000`** (both) | `0.000` / `0.200` | `0.000` / `0.000` | `0.000` / `0.000` |
| **`W3b` 2-Hop Tunnel PPR R@5** (`n=12`) | **`1.000` / `1.000`** (both) | `0.000` | `0.000` | `0.000` |
| **`W4b` Staleness / Gate-0 / Pearl `do(X)`** | **`true` / `4/4` / `true`** | `false` / `0/4` / `false` | `false` / `0/4` / `false` | `false` / `0/4` / `false` |
| **`W5` 8-Worker Silent Data Loss** | **`0`** | `0` *(prior HNSW segfaults)* | `0` | **`49/96` (`51.0%` LOST)** |
| **`W6` Seq `remember @ 1k` p50 (ms)** | **`64.46`** / **`81.00`** | N/A | N/A | N/A |
| **`W6` Query p50 / p95 @ 1k (ms)** | **`6.15`/`8.91`** \| `18.27`/`25.58` | `321.51` / **`465.07`** | `0.73` / `1.31` | `137.44` / `153.94` |
| **`W6` Bulk Ingest 1k (ms)** | **`693.76`** / `10,929.08` | `94,612.98` | `4.53` | `6,411.04` |
| **`W6` Peak RSS (`VmHWM`, MB)** | **`50.32`** / `308.37` | **`810.88`** | `30.39` | `30.88` |

### Transparent Latency and Audit Notes

- Warm `MVE-2` (`1,000` drawers, `200` queries, `top_k=5`, full ONNX `dense_q8`) passes below `15 ms` at `6.94 ms` p95 (`RustBridge`) and `11.09 ms` p95 (pure-Python fallback), with identical cache checksums.
- Single-pass `W6` 1k `[vectors]` queries at `top_k=10` measure `25.58 ms` p95 in arena (`53.25 ms` with cold first-query ONNX warmup) because per-query ONNX inference adds roughly `11-18 ms`. Zero-dependency `[stdlib]` queries stay at `8.91 ms` p95.

---

## 4. Honest 19-Competitor Market Matrix (`2025-2027`)

All published scores retain their original metric family (Retrieval Recall vs End-to-End LLM QA Accuracy) without cross-family conflation:

| # | System | Storage & Architecture | Retrieval Recall (`R@K` / `NDCG`) | End-to-End LLM QA (`J` / `F1` / Acc) | Write LLM Cost / Git Coupling | Documented Failure Modes & Limits |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **`git-cortex v1.0.0`** | Git `reftable` + `?mode=ro` SQLite `FTS5`/PPR/`dense_q8` + Safe Rust (`0` deps) | **LongMemEval (500q):** **`97.2%` R@5 / `99.6%` R@10** (`vec`), `90.8%` (`std`). **LoCoMo (1,982q):** **`94.65%` R@10** (`std`), `87.59%` (`vec`). | `evaluated: false` *(strictly separated)* | **`$0`** / **Native Git** | Mode-split (`vec` wins LongMemEval, `std` wins LoCoMo due to 128-tok MiniLM); `W6` 1k `vec` `top_k=10` p95 `25.58 ms` |
| **2** | **MemPalace (`3.12.0`)** | ChromaDB HNSW + ONNX MiniLM + SQLite KG | LongMemEval `96.6%` raw / `98.4%` held-out R@5; LoCoMo `88.9%` `hybrid_v5`; MemBench `43.4%` noisy | Not published | `$0` *(opt. Haiku)* / None | `811 MB` RSS, HNSW `SIGSEGV`/`.corrupt`, unlocked MCP writes, `AAAK` `-12.4 pp` loss |
| **3** | **Mem0 / OpenMemory** | Qdrant + Neo4j/Memgraph + LLM extraction | ConvoMem `30-45%` (<150 convs, `arXiv:2511.10523`) | LoCoMo `66.88%` / `68.44%` $J$ (`arXiv:2504.19413`) | High / None | Lossy write extraction, async races (`#8254`, `#5577`, `#7303`) |
| **4** | **Zep / Graphiti** | Bitemporal KG (Neo4j / FalkorDB / Neptune) | Hybrid vector + BM25 + BFS | DMR `94.8%`; LongMemEval `71.2%` (`GPT-4o`) | Very High / None | Heavy graph daemon, multi-tenant `group_id` race (`#1331`, `#1676`) |
| **5** | **Letta / Letta Code `MemFS`** | Postgres+`pgvector` or Git Markdown `MemFS` | Not published separately | DMR `93.4%`; LoCoMo `74.0%` (FS baseline) | Moderate-High / `MemFS` in Git | No static Gate-0 secret scanner, agent tool-call overhead |
| **6** | **Supermemory / ASMR** | Postgres (`pgvector`) + Cloudflare Workers/DO | ~`95%+` vendor claim | LongMemEval `81.6-85.2%` (`ASMR` `~99%` experimental) | High-Extreme / None | CF Worker limits; `ASMR` 8-12 agent passes unviable in prod |
| **7** | **Mastra Obs. Memory** | Zero-vector-DB Observer + Reflector in-context log | N/A (in-context buffer) | LongMemEval `94.87%` (`GPT-5-mini`), `84.23%` (`GPT-4o`) | Moderate (prompt cache) / None | Multi-session ceiling (`~87.2%`), base64 token spirals (`#15883`) |
| **8** | **Cognee** | Poly-store (`LanceDB`/`Qdrant` + `Ladybug`/`Neo4j`) | HotpotQA `~0.63-0.65` F1 | LoCoMo `~90.7-91.3%` (self-reported) | High / None | `30+` dependencies, Neo4j `collect(n)` OOM (`#4832`) |
| **9** | **LangMem** | LangGraph `BaseStore` (`PostgresStore`+`pgvector`) | Not published | LoCoMo `58.10%` $J$ (`arXiv:2504.19413`) | High / None | Pre-1.0 cadence, `MemoryStoreManager.ainvoke()` races |
| **10** | **Hindsight** | 4-network Postgres+`pgvector` (TEMPR/CARA) | Fused in pipeline | LongMemEval `91.4%`; LoCoMo `89.61%` (`arXiv:2512.12818`) | High / IDE hooks only | Irreversible embedding dimension lock-in |
| **11** | **HippoRAG 2** | `python-igraph` + offline OpenIE KG + PPR | MuSiQue `74.7%` R@5; 2Wiki `90.4%` R@5 | Multi-hop F1/EM | High (OpenIE) / None | Static single-process research pipeline, OpenIE dead ends |
| **12** | **Beads** | Dolt (Git-for-SQL) task DAG (`bd ready`) | SQL DAG queries | N/A | `$0` / `refs/dolt/data` | Dolt connection exhaustion and journal corruption on crashes |
| **13** | **Entire CLI** | `refs/entire/checkpoints/*` + commit trailers | Transcript search | N/A | `$0` / Native Git | Shell `rm`/`mv` blind spots, no pre-capture Gate-0 scrubber |
| **14** | **git-ai** | Rust Git extension (`refs/notes/ai`) | Deterministic line-blame | N/A | `$0` / Native Git | Web UI squash-merge drops attribution without CI sync |
| **15** | **Basic Memory** | Local Markdown + SQLite `FTS5`/`sqlite-vec` | Hybrid `FTS5` + `sqlite-vec` RRF | Not published | `$0` / Loose | Concurrent MCP `config.json` races, `vec0` query crashes |
| **16** | **git-notes-memory / subcog** | `refs/notes/mem` + `sqlite-vec` / Rust `subcog` | Self-reported dogfooding | Not published | `$0` / Native Git | Multi-writer `git notes` merge conflicts without sharding |
| **17** | **GitMem (`gitmem-mcp`)** | `.gitmem/` directory (scars/wins/decisions) | Self-reported (`~3 s` recall) | Not published | Low / Directory only | No formal CAS/multi-writer locking |
| **18** | **Aider RepoMap** | Tree-sitter AST + PPR (`1,024`-token budget) | Code-symbol packing | SWE pass depends on LLM | `$0` / Read-only | Stateless; no episodic, causal, or bitemporal memory |
| **19** | **Sourcegraph SCIP / code-review-graph** | Compiler Protobuf / Tree-sitter SQLite blast radius | 100% symbol precision / `8.2x` token cut | N/A | `$0` / Commit-linked | V8 OOM on SCIP; no episodic or bitemporal memory |

---

## 5. Exact Reproduction Commands

```bash
# 1. Built-in offline W1..W6 suite (vectors + zero-dep stdlib)
python benchmarks/run_competitor_benchmarks.py --suite w1_w6 --out benchmarks/results/v100_w1_w6_vectors.json
python benchmarks/run_competitor_benchmarks.py --suite w1_w6 --stdlib-only --out benchmarks/results/v100_w1_w6_stdlib.json

# 2. Full LoCoMo (10 conversations, 1,986 QA pairs / 1,982 with evidence)
python benchmarks/run_competitor_benchmarks.py --suite locomo \
  --locomo-path ~/.cache/git-cortex/benchmarks/data/locomo10.json \
  --stdlib-only --out benchmarks/results/v100_locomo_1986q_stdlib.json
python benchmarks/run_competitor_benchmarks.py --suite locomo \
  --locomo-path ~/.cache/git-cortex/benchmarks/data/locomo10.json \
  --out benchmarks/results/v100_locomo_1986q_vectors.json

# 3. Full LongMemEval_S (500 questions, 23,867 sessions)
python benchmarks/run_competitor_benchmarks.py --suite longmemeval \
  --longmemeval-path ~/.cache/git-cortex/benchmarks/data/longmemeval_s_cleaned.json \
  --out benchmarks/results/v100_longmemeval_500q_vectors.json
python benchmarks/run_competitor_benchmarks.py --suite longmemeval \
  --longmemeval-path ~/.cache/git-cortex/benchmarks/data/longmemeval_s_cleaned.json \
  --stdlib-only --out benchmarks/results/v100_longmemeval_500q_stdlib.json

# 4. Automated MVE-1..MVE-4 falsification suite
git-cortex mve --repo /tmp/my-cortex --suite all --json
```
