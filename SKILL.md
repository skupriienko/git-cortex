---
name: git-cortex
description: Store, query, shard, migrate, and verify lossless Git-native cognitive memory, bi-temporal knowledge graphs, Cowan 4+-1 focus slots, FSRS v5 ZPD sleep consolidation, and Pearl do(X) causal grafts via the git-cortex CLI, Python API, or 19-tool Stdio MCP server. Use when giving AI coding agents zero-daemon persistent memory, migrating MemPalace vaults read-only, mining 8 transcript formats, or coordinating multi-agent Git note shards without data loss.
license: MIT
---

# `git-cortex` Agent Skill (`v1.0.0`)

Use `git-cortex` to give AI coding agents deterministic, zero-daemon, zero-PyPI-dependency persistent memory backed by Git `>= 2.45` (`reftable`), an ephemeral read-only (`?mode=ro`) SQLite FTS5 + 2-hop PPR + optional `int8` dense vector cache, and a Pure Safe Rust (`#![forbid(unsafe_code)]`) microkernel.

## Prerequisites and Setup

Ensure Python `3.11+` and Git `>= 2.45` are installed:

```bash
pip install "git+https://github.com/skupriienko/git-cortex.git"
# Optional offline dense semantic vectors (int8 quantized ONNX MiniLM, zero ChromaDB)
pip install "git-cortex[vectors]"

# Optional Pure Safe Rust accelerator (1:1 Python fallback activates automatically if absent)
cargo build --release --manifest-path rust/Cargo.toml
```

Connect MCP clients (Claude Desktop, Cursor, Windsurf, Cline, Zed) via `git-cortex mcp --repo /path/to/cortex` (Stdio JSON-RPC 2.0, 19 tools).

## When to Use

- Storing verbatim architectural decisions, incident postmortems, or coding discoveries in Git blobs (`refs/wings/*`) without lossy write-time LLM summarization.
- Running sub-15 ms warm hybrid recall (`tunnel walk`, `cortex_tunnel`) with bilingual anchors, 2-hop PPR, and optional offline `int8` dense vectors.
- Tracking point-in-time facts in an append-only bi-temporal Knowledge Graph (`kg add`, `kg query --as-of`, `kg invalidate`).
- Switching agent working-memory focus across up to four Cowan slots (`refs/focus/slot_1..4`) without dirtying tracked workspace files.
- Coordinating concurrent multi-agent swarms via disjoint worker note shards (`refs/notes/workers/<id>/*`) merged atomically during `sleep`.
- Migrating legacy MemPalace stores non-destructively (`migrate mempalace` via `?mode=ro` keyset pagination) or mining 8 conversation formats (`mine`).

## When Not to Use

- High-throughput OLTP or streaming telemetry workloads requiring thousands of mutable writes per second (use Postgres, Redis, or Kafka).
- Multi-region active-active distributed consensus across geo-replicated writers (Git `reftable` is local-first).
- Storing large binary assets, videos, or model weights (use object storage or Git LFS).

## Task Routing and Ordered Workflow

| Task | CLI / MCP Tool | Ordered Action |
| :--- | :--- | :--- |
| **Initialize Vault** | `git-cortex init --preset coding` / `cortex_init` | Create `reftable` repo, wings, `.git/info/exclude`, and Gate-0 hooks |
| **Compact Context Boot** | `git-cortex wake-up --max-chars 1200` / `cortex_wake_up` | Load compact L0 identity + L1 essential memory brief (`<= 8,000` chars) |
| **Store Verbatim Drawer** | `git-cortex remember --wing architecture ...` / `cortex_remember` | Pass Gate-0 PII/secret scan, commit verbatim UTF-8 blob + `INDEX.aaak` |
| **Hybrid Recall Walk** | `git-cortex tunnel walk "query" --hops 2` / `cortex_tunnel` | Query `?mode=ro` SQLite FTS5 + 2-hop PPR + optional `dense_q8` RRF |
| **Switch Working Slot** | `git-cortex switch --slot 1 --wing codebase` / `cortex_switch` | Bind `GIT_INDEX_FILE` + `--sparse-index` without working-tree churn |
| **Bitemporal KG** | `git-cortex kg add\|query --as-of\|invalidate` / `cortex_kg` | Record and query point-in-time facts without destructive overwrites |
| **Agent Diary** | `git-cortex diary write\|read --agent planner` / `cortex_diary` | Log specialist reflections protected by Gate-0 secret scanning |
| **Migrate & Mine** | `git-cortex migrate mempalace` / `git-cortex mine` | Import `?mode=ro` vaults or 8 transcript formats with PII redaction |
| **Consolidate & Audit** | `git-cortex sleep` & `git-cortex mve --suite all` | Acquire `flock`, merge worker shards, rebuild cache, run `MVE-1..4` |
| **Triad Wire Export** | `--format markdown\|json\|quipu\|qloom\|syntex` | Emit Markdown/JSON by default, or opt-in zero-dep Triad wire payloads |

## Critical Rules for AI Agents

1. **Respect Gate-0 PII and secret blocks (`exit 3`)**: Never commit raw API keys, private keys, tokens, or real email addresses. Use synthetic domains (`@test.local`, `@localhost.localdomain`) in tests and fixtures.
2. **Never mutate Wing history**: Update or retire drawers through `git-cortex drawer update` / `drawer delete` (non-destructive supersession and tombstoning) rather than rewriting Git commits.
3. **Shard concurrent writes**: When multiple agents write notes in parallel, pass `--worker-id <unique_id>` (`refs/notes/workers/<id>/*`) and run `git-cortex sleep` to merge via `cat_sort_uniq`.
4. **Stay inside Cowan capacity (`<= 4` slots)**: Evict explicitly with `--force-evict` instead of forcing a fifth active slot (`exit 5`).
5. **Separate Retrieval Recall from End-to-End QA**: Report `R@5`/`R@10`/`NDCG@10` separately from generative LLM QA scores (`J`/`F1`/`EM`).
6. **Honor the `8,000`-character output ceiling**: All CLI and MCP responses truncate cleanly at `MAX_OUTPUT_CHARS = 8000`; use `wake-up` and `top_k` filters to keep context lean.
7. **Gate speculative grafts with Pearl `do(X)`**: Promote `refs/replace/*` creative grafts only through `brainstorm --mode po --promote-graft <oid>` so counterfactual harm (`harm_threshold = 0.25`) and Taleb Barbell limits (`<= 10%`, `WIP <= 10`) are checked.

## Exit Code Diagnostics

| Exit Code | Constant | Root Cause and Fix |
| :-: | :--- | :--- |
| `0` | `EXIT_OK` | Command succeeded |
| `2` | `EXIT_INVALID_ARGS` | Bad CLI flags or unreadable path; verify arguments and CWD/`$HOME`/temp containment |
| `3` | `EXIT_GATE0_BLOCK` | Secret, PII, `T3` export, or `.git` path escape blocked; scrub secrets before retry |
| `4` | `EXIT_GHOSTING_COOLDOWN` | Palace ghosting cooldown (`604,800 s`) or SMT hook block triggered; wait or fix ref config |
| `5` | `EXIT_WIP_LIMIT` | Cowan `4 +- 1` focus slot cap exceeded; pass `--force-evict` to replace an existing slot |
| `6` | `EXIT_MISSING_SHA` | Referenced Git object SHA does not exist; verify commit/blob OID with `drawer list` |
| `7` | `EXIT_FILTER_OR_CAUSAL_BLOCK` | SMT `UNSAT`, `Q.1-Q.20` failure, Barbell cap, Pearl `do(X)` harm block, or bad capsule |
| `8` | `EXIT_MVE_FAIL` | One or more `MVE-1..MVE-4` falsification probes failed; inspect `mve --json` report |

## Output Contract

When executing `git-cortex` operations for a user or coordinator:
1. Prefer `--json` (or explicit `--format quipu|qloom|syntex` when requested) so results stay machine-parseable and within `8,000` characters.
2. After bulk writes, migrations, or multi-agent waves, run `git-cortex sleep --json` and `git-cortex status --json` to confirm cache checksum parity and zero unmerged worker shards.

## Limitations

- Single-mode cross-benchmark convergence is still open: `[vectors]` leads `LongMemEval_S` (`97.20%` R@5 / `99.60%` R@10), while `[stdlib]` leads multi-turn `LoCoMo` (`94.65%` R@10) because `all-MiniLM-L6-v2` truncates inputs beyond `128` tokens.
- Per-query ONNX inference adds roughly `11-18 ms` on cold `top_k=10` queries (`W6` 1k `[vectors]` p95 `25.58 ms` vs `8.91 ms` in `[stdlib]`).
- `SYN-TEX/4.0` wire headers are bounded symbolic L0/L1 pointers (`<= 250` chars) referencing lossless L2 Git blobs, not general-purpose text compressors.
