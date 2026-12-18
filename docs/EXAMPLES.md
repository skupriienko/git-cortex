# `git-cortex` Examples Cookbook (`v1.0.0`)

Copy-pasteable recipes covering the Python API, CLI workflows, Stdio MCP JSON-RPC 2.0 calls, multi-agent worker note sharding, bi-temporal Knowledge Graph `as_of` queries, MemPalace `?mode=ro` migration, 8-format transcript mining, Pearl Level-3 `do(X)` causal grafts, and opt-in Triad wire exports.

Runnable standalone Python scripts referenced below live in [`examples/`](../examples/):
- [`examples/01_basic_memory.py`](../examples/01_basic_memory.py)
- [`examples/02_vault_and_hooks.py`](../examples/02_vault_and_hooks.py)
- [`examples/03_rust_core_fallback.py`](../examples/03_rust_core_fallback.py)

---

## 1. Quickstart: Initialize, Remember, Switch Slot, and Recall (CLI)

Start a zero-daemon `reftable` cognitive vault, store a verbatim architectural decision, bind a Cowan working-memory slot without dirtying your workspace, and run a 2-hop hybrid walk.

```bash
# 1. Initialize a repository with Git reftable, wings, exclude rules, and Gate-0 hooks
git-cortex init --path /tmp/cortex-demo --preset coding --json

# 2. Commit a lossless verbatim drawer into refs/wings/architecture
git-cortex remember --repo /tmp/cortex-demo \
  --wing architecture --room storage --hall methodological \
  --id adr-001 \
  --aaak "STORAGE:REFTABLE:RO" \
  --why "Separate immutable Git blobs from ?mode=ro SQLite read projections." \
  --transfer "How do we avoid SQLite lock contention across concurrent readers?" \
  --content "Keep authoritative text in refs/wings/* blobs and rebuild .git/info/cortex_cache.sqlite3 atomically." \
  --json

# 3. Bind Cowan focus slot 1 without modifying any working-tree files
git-cortex switch --repo /tmp/cortex-demo --slot 1 --wing architecture --room storage --json

# 4. Run a 2-hop hybrid recall walk (FTS5 BM25 + anchors + PPR + optional dense_q8)
git-cortex tunnel walk --repo /tmp/cortex-demo "SQLite lock contention read-only cache" --hops 2 --top-k 5 --json

# 5. Boot a fresh session with a compact L0/L1 memory brief (<= 1,200 chars)
git-cortex wake-up --repo /tmp/cortex-demo --max-chars 1200 --json
```

---

## 2. Python API: Commit, Rebuild Cache, and Query Read-Only

Use `GitPlumbing` for writes and `ReadOnlyMemoryClient` for zero-lock `?mode=ro` reads.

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
    repo = Path(tmp) / "vault"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo(preset="coding")

    commit_sha, blob_sha = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="inc-042",
            wing="incidents",
            hall=HallType.EVIDENTIARY,
            room="concurrency",
            content="Naive unsharded git notes lost 51% of concurrent updates under 8 workers.",
            aaak_cue="CONCURRENCY:SHARD:NOTES",
            why_link="Motivates disjoint refs/notes/workers/<id>/* shards.",
        )
    )
    rebuild_cache(plumbing)

    reader = ReadOnlyMemoryClient(repo)
    hits = reader.search("concurrent git notes data loss", top_k=3)
    assert hits and hits[0].drawer_id == "inc-042"
    print(f"Committed {commit_sha[:8]} / blob {blob_sha[:8]} -> top hit: {hits[0].drawer_id}")
```

---

## 3. Multi-Agent Concurrency: Disjoint Worker Shards and `flock` Sleep Merge

When 8 parallel agents append associative tunnels or FSRS notes at the same time, direct writes to shared `refs/notes/tunnels` collide. Pass `--worker-id` so each agent writes to its own `refs/notes/workers/<id>/tunnels` shard, then merge atomically with `sleep`.

```bash
# Worker 1 and Worker 2 write concurrently to disjoint refs/notes/workers/* shards
git-cortex tunnel link --repo /tmp/cortex-demo "$SHA_A" "$SHA_B" \
  --hall methodological --boundary "reftable-cas" --worker-id agent-alpha --json &
git-cortex tunnel link --repo /tmp/cortex-demo "$SHA_B" "$SHA_C" \
  --hall verification_gate --boundary "mve-parity" --worker-id agent-beta --json &
wait

# Acquire exclusive flock, merge worker shards via cat_sort_uniq, evaporate pheromones, rebuild cache
git-cortex sleep --repo /tmp/cortex-demo --json
```

In Python, verify that concurrent sharding merges with zero loss:

```python
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from git_cortex import GitPlumbing, HallType, TunnelEdge, encode_tunnel_note
from git_cortex.sleep import run_sleep_consolidation


def write_worker_edge(repo: Path, worker_idx: int, src_sha: str, dst_sha: str) -> None:
    plumbing = GitPlumbing(repo, use_reftable=True)
    line = encode_tunnel_note(
        TunnelEdge(
            src_sha=src_sha,
            dst_sha=dst_sha,
            hall=HallType.EVIDENTIARY,
            boundary_object=f"shard-{worker_idx}",
            weight=0.90,
            created_at="2026-12-18T12:00:00Z",
        )
    )
    plumbing.append_note(
        "refs/notes/tunnels",
        src_sha,
        line,
        worker_id=f"worker-{worker_idx}",
    )


# After parallel writes complete, consolidate under exclusive flock:
# summary = run_sleep_consolidation(Path("/tmp/cortex-demo"))
```

---

## 4. Bi-Temporal Knowledge Graph (`as_of`, Timeline, and Non-Destructive Invalidation)

Unlike unitemporal SQLite stores that overwrite `valid_to` in place, `git-cortex` appends `B:` notes with full `tx_at` audit trails so historical point-in-time queries remain reproducible.

```bash
# 1. Register entities and an initial temporal fact
git-cortex kg add-entity --repo /tmp/cortex-demo "payments-api" --type service --json
git-cortex kg add --repo /tmp/cortex-demo \
  --subject "payments-api" --predicate "uses_db" --object "postgres-15" \
  --valid-from "2025-01-01T00:00:00Z" --confidence 1.0 --json

# 2. Invalidate the old fact and record the upgrade without deleting history
git-cortex kg invalidate --repo /tmp/cortex-demo \
  --subject "payments-api" --predicate "uses_db" --object "postgres-15" \
  --valid-to "2026-06-01T00:00:00Z" --json

git-cortex kg add --repo /tmp/cortex-demo \
  --subject "payments-api" --predicate "uses_db" --object "postgres-17" \
  --valid-from "2026-06-01T00:00:00Z" --confidence 1.0 --json

# 3. Point-in-time query: what database ran in March 2026 vs December 2026?
git-cortex kg query --repo /tmp/cortex-demo "payments-api" --as-of "2026-03-15T00:00:00Z" --json
git-cortex kg query --repo /tmp/cortex-demo "payments-api" --as-of "2026-12-15T00:00:00Z" --json

# 4. Inspect full chronological audit timeline
git-cortex kg timeline --repo /tmp/cortex-demo "payments-api" --limit 20 --json
```

---

## 5. Read-Only MemPalace Migration (`?mode=ro` Keyset Pagination)

Migrate an existing MemPalace directory into `git-cortex` without opening ChromaDB write locks or touching the source SQLite files. Always run `--dry-run` first to inspect PII redaction counts.

```bash
# 1. Preview migration counts and PII redaction hits strictly in ?mode=ro
git-cortex migrate mempalace --repo /tmp/cortex-migrated \
  --source ~/.mempalace \
  --pii-policy redact \
  --batch-size 1000 \
  --dry-run --json

# 2. Execute full keyset-paginated import (or use --pii-policy quarantine_t3)
git-cortex migrate mempalace --repo /tmp/cortex-migrated \
  --source ~/.mempalace \
  --pii-policy redact \
  --batch-size 1000 --json

# 3. Consolidate and verify cache checksum parity
git-cortex sleep --repo /tmp/cortex-migrated --json
git-cortex status --repo /tmp/cortex-migrated --json
```

---

## 6. Mining 8 Conversation Formats and `.gitignore`-Aware Codebases

`git-cortex mine` auto-detects `claude_code`, `codex`, `gemini_cli`, `agy_transcript`, `claude_ai`, `chatgpt`, `slack`, and `markdown` transcripts alongside source trees, tracking incremental JSONL byte offsets in `--state-db` so repeated sweeps ingest only new turns.

```bash
# Dry-run over an exported chat archive and a local project directory
git-cortex mine --repo /tmp/cortex-demo \
  ./transcripts ./src \
  --preset coding \
  --state-db /tmp/cortex-demo/.git/info/mine_cursors.sqlite3 \
  --pii-policy redact \
  --dry-run --json

# Commit mined drawers with Gate-0 secret scrubbing enabled
git-cortex mine --repo /tmp/cortex-demo \
  ./transcripts ./src \
  --preset coding \
  --state-db /tmp/cortex-demo/.git/info/mine_cursors.sqlite3 \
  --pii-policy redact --json
```

---

## 7. Speculative PO Grafts and Pearl Level-3 `do(X)` Causal Promotion

Creative hypotheses live safely inside `refs/replace/*` under Taleb Barbell limits (`speculative_graft_ratio <= 0.10`, `WIP <= 10`). Promotion into a canonical Wing requires passing a Pearl `do(X)` structural causal check (`harm_threshold = 0.25`).

```bash
# 1. Create a speculative PO graft combining two parent architecture commits
git-cortex brainstorm --repo /tmp/cortex-demo \
  --mode po \
  --target "$TARGET_SHA" \
  --parents "$PARENT_1,$PARENT_2" --json

# 2. Promote the graft only if counterfactual harm under do(X) stays below 0.25
git-cortex brainstorm --repo /tmp/cortex-demo \
  --mode po \
  --promote-graft "$GRAFT_OID" \
  --wing architecture \
  --harm-threshold 0.25 \
  --scm-json '[{"id":"batch_fast_import","value":1.0},{"id":"write_latency_ms","parents":[{"id":"batch_fast_import","weight":-0.75}]}]' \
  --json
```

In Python, invoke `RustBridge.causal_do()` directly (transparently using Rust or pure-Python fallback):

```python
from git_cortex import RustBridge

bridge = RustBridge()
result = bridge.causal_do(
    nodes=[
        {"id": "sharded_notes", "value": 0.0},
        {"id": "lost_updates", "parents": [{"id": "sharded_notes", "weight": -0.51}]},
    ],
    intervention={"node": "sharded_notes", "value": 1.0},
    baseline_value=0.0,
    target="lost_updates",
    harm_threshold=0.25,
)
assert result["ok"] is True
assert result["counterfactual_harm"] is False
```

---

## 8. Stdio JSON-RPC 2.0 MCP Server Workflow

`git-cortex mcp` speaks newline-delimited JSON-RPC 2.0 over stdin/stdout and bounds every response to `<= 8,000` characters.

```bash
# Send initialize, tools/list, and a cortex_wake_up call over stdio
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"demo","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"cortex_wake_up","arguments":{"max_chars":1200,"format":"markdown"}}}' \
  | git-cortex mcp --repo /tmp/cortex-demo
```

---

## 9. Opt-In Zero-Dependency Triad Wire Exports (`quipu`, `qloom`, `syntex`)

Plain Markdown and JSON are default. Pass `--format quipu|qloom|syntex` on any CLI command or call the pure-stdlib codecs in Python when you need sealed tabular receipts, Kahn-DAG swarm schedules, or compact symbolic headers:

```bash
# Emit a SHA-256 sealed QUIPU/2.1 tabular status receipt
git-cortex status --repo /tmp/cortex-demo --format quipu

# Emit a 100%-English SYN-TEX/4.0 L0/L1 symbolic header pointing to L2 blobs
git-cortex wake-up --repo /tmp/cortex-demo --format syntex
```

```python
from git_cortex import (
    WeaveTask,
    dump_qloom,
    dump_quipu,
    plan_weave_waves,
    verify_quipu,
)

# 1. Seal a tabular retrieval receipt in QUIPU/2.1 (zero external dependencies)
receipt = {
    "release": "1.0.0",
    "benchmarks": [
        {"suite": "LongMemEval_S", "mode": "vectors", "r_at_5": 0.972, "r_at_10": 0.996},
        {"suite": "LoCoMo", "mode": "stdlib", "r_at_5": 0.8875, "r_at_10": 0.9465},
    ],
}
wire = dump_quipu(receipt, doc_id="cortex.bench.v1", mode="sealed")
assert verify_quipu(wire)["valid"] is True

# 2. Schedule Bernstein-disjoint multi-agent tasks with QLOOM/2.0 Kahn-DAG waves
tasks = [
    WeaveTask(task_id="docs", reads=("src/cli.py",), writes=("docs/SPECIFICATION.md",)),
    WeaveTask(task_id="bench", reads=("src/cache.py",), writes=("benchmarks/BENCHMARKS.md",)),
    WeaveTask(
        task_id="verify",
        reads=("docs/SPECIFICATION.md", "benchmarks/BENCHMARKS.md"),
        writes=("receipt.json",),
        depends_on=("docs", "bench"),
    ),
]
waves = plan_weave_waves(tasks)
assert waves == [["bench", "docs"], ["verify"]]
qloom_wire = dump_qloom({"charter": {"goal": "v1.0.0 release"}, "waves": waves})
```

---

## 10. Gate-0 Secret Blocking and Code-Blob Staleness Detection

Verify that Gate-0 stops credential leaks before commit (`exit 3`) and that code-linked memories flag drift automatically when source files change:

```bash
# 1. Confirm Gate-0 rejects raw tokens with exit code 3 (assemble synthetic token at runtime)
SYNTH_TOKEN=$(printf 'ghp_%s' 'example1234567890abcd')
git-cortex remember --repo /tmp/cortex-demo \
  --wing security --room audit \
  --content "leaked token $SYNTH_TOKEN" --json
echo "Exit code: $?"  # -> 3

# 2. Bind a memory drawer to a tracked source file's exact Git blob SHA
SRC_BLOB=$(git -C /tmp/cortex-demo hash-object src/app.py)
git-cortex remember --repo /tmp/cortex-demo \
  --wing codebase --room auth \
  --source-path src/app.py \
  --source-blob-sha "$SRC_BLOB" \
  --content "Token refresh validates audience claim before rotating session keys." --json
```

Whenever `src/app.py` changes on `HEAD`, subsequent `tunnel walk` hits on that drawer automatically report `stale: true` alongside the drifted `source_blob_sha`.
