"""Stage-1 & Stage-2 verification suite for git-cortex v0.3.0 ecosystem modules.

Zero SUT mocking: exercises real GitPlumbing, real SQLite FTS5/cache rebuilds,
real ?mode=ro MemPalace databases, all 8 transcript formats, and offline
reproducible benchmarks.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest

from git_cortex import cache as gc_cache
from git_cortex import cli, mcp_server
from git_cortex.migrators import CONVO_FORMATS, migrate_mempalace, mine_sources, strip_noise
from git_cortex.models import (
    EXIT_GATE0_BLOCK,
    EXIT_MISSING_SHA,
    EXIT_OK,
    MAX_OUTPUT_CHARS,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.triad_codec import (
    ENGLISH_SWE_LEXICON,
    SUPPORTED_FORMATS,
    WeaveTask,
    dump_qloom,
    dump_quipu,
    dump_syntex,
    encode_syntex_header,
    format_triad_output,
    parse_qloom,
    parse_quipu,
    parse_syntex,
    plan_weave_waves,
    verify_qloom,
    verify_quipu,
    verify_syntex,
)

_HERE = Path(__file__).resolve().parent
BENCH_DIR = _HERE / "benchmarks" if (_HERE / "benchmarks").is_dir() else _HERE.parent / "benchmarks"
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from run_competitor_benchmarks import (  # noqa: E402, I001
    main as bench_main,
    run_benchmark_suite,
)


def _fake_api_secret() -> str:
    # Constructed dynamically to avoid static credential false positives in test code.
    return "".join(["ghp_", "A1b2C3d4E5f6G7h8I9j0", "K1l2M3n4O5p6Q7r8"])


# ---------------------------------------------------------------------------
# Triad Codec tests (QUIPU/2.1, QLOOM/2.0, SYN-TEX/4.0, Markdown, JSON)
# ---------------------------------------------------------------------------


def test_triad_quipu_roundtrip_table_and_tamper_detection() -> None:
    payload: dict[str, Any] = {
        "ok": True,
        "count": 2,
        "hits": [
            {"id": "d1", "wing": "coding", "score": 0.91, "active": True},
            {"id": "d2", "wing": "science", "score": 0.84, "active": False},
        ],
        "meta": {"engine": "git-cortex", "note": 'escaped "quote" and #hash', "empty": None},
    }
    wire = dump_quipu(payload, doc_id="cortex.test")
    assert wire.startswith("~= QUIPU/2.1")
    assert "@table(" in wire
    assert "^count=2" in wire
    assert "=~ knot=" in wire

    verified = verify_quipu(wire)
    assert verified["ok"] is True, verified.get("findings")
    assert verified["valid"] is True
    assert verified["table_count"] == 1
    assert verified["data"] == payload

    parsed = parse_quipu(wire)
    assert parsed == payload

    tampered = wire.replace("0.91", "0.99")
    bad = verify_quipu(tampered)
    assert bad["ok"] is False
    assert bad["valid"] is False
    assert any("QUIPU" in f or "knot" in f.lower() or "sha" in f.lower() for f in bad["findings"])


def test_triad_quipu_alias_cycle_budget_and_safety() -> None:
    cyclic_body = '~= QUIPU/2.1 id="bad" mode="lax"\n\na: &x {\n  self: *x\n}\n'
    res = verify_quipu(cyclic_body)
    assert res["ok"] is False

    with pytest.raises(ValueError, match="control byte|NUL"):
        dump_quipu({"x": "bad\x00byte"})

    with pytest.raises(ValueError, match="Unsupported QUIPU mode"):
        dump_quipu({"x": 1}, mode="invalid")


def test_triad_qloom_weave_kahn_dag_and_bernstein_disjointness() -> None:
    tasks = [
        WeaveTask("t_docs", spin="S", face="R", deps=(), reads=("spec.md",), writes=("README.md",)),
        WeaveTask(
            "t_codec", spin="S", face="R", deps=(), reads=("models.py",), writes=("triad_codec.py",)
        ),
        WeaveTask(
            "t_cli",
            spin="S",
            face="R",
            deps=("t_codec",),
            reads=("triad_codec.py",),
            writes=("cli.py",),
        ),
        WeaveTask(
            "t_mcp",
            spin="S",
            face="R",
            deps=("t_codec",),
            reads=("triad_codec.py",),
            writes=("mcp_server.py",),
        ),
        WeaveTask("t_audit", spin="Z", face="R", deps=("t_cli", "t_mcp"), reads=("cli.py",)),
    ]
    waves = plan_weave_waves(tasks, mode="share")
    assert waves[0] == ["t_codec", "t_docs"]
    assert waves[1] == ["t_cli", "t_mcp"]
    assert waves[2] == ["t_audit"]

    # Conflict on shared write target forces sequential waves even with deps=().
    conflicting = [
        WeaveTask("a", spin="S", face="R", writes=("shared.py",)),
        WeaveTask("b", spin="S", face="R", writes=("shared.py",)),
    ]
    c_waves = plan_weave_waves(conflicting, mode="share")
    assert c_waves == [["a"], ["b"]]

    wire = dump_qloom({"goal": "Ship v0.3.0 safely", "state": "ready", "nodes": tasks})
    assert len(wire) <= MAX_OUTPUT_CHARS
    assert "@weave" in wire
    parsed = parse_qloom(wire)
    assert parsed["waves"] == waves
    assert verify_qloom(wire)["valid"] is True

    # Spin=Z or face=V writers must be rejected cleanly.
    with pytest.raises(ValueError, match="LAW_05"):
        plan_weave_waves([WeaveTask("z_writer", spin="Z", writes=("x.py",))])
    with pytest.raises(ValueError, match="LAW_05"):
        plan_weave_waves([WeaveTask("v_writer", spin="S", face="V", writes=("x.py",))])

    # Dependency cycle detection.
    with pytest.raises(ValueError, match="LAW_06"):
        plan_weave_waves(
            [
                WeaveTask("n1", deps=("n2",)),
                WeaveTask("n2", deps=("n1",)),
            ]
        )


def test_triad_syntex_english_only_l2_refs_and_guards() -> None:
    for sigil, desc in ENGLISH_SWE_LEXICON.items():
        assert all(ord(ch) < 128 for ch in desc), f"Non-ASCII term in {sigil}: {desc}"

    hdr = encode_syntex_header(
        {
            "wing": "coding",
            "room": "security",
            "content": "Gate-0 PII and secret check before Reftable CAS",
            "blob_sha": "abcdef1234567890",
        }
    )
    assert hdr.startswith("!0:")
    assert len(hdr) <= 250
    assert "[L2:abcdef123456]" in hdr

    wire = dump_syntex(
        [
            {
                "drawer_id": "d_01",
                "wing": "coding",
                "room": "kg",
                "content": "Bitemporal KG triple and 2-hop PPR walk",
                "blob_sha": "1111222233334444",
            }
        ]
    )
    assert len(wire) <= MAX_OUTPUT_CHARS
    parsed = parse_syntex(wire)
    assert parsed["ok"] is True
    assert parsed["l2_refs"][0]["blob_sha"] == "1111222233334444"
    assert verify_syntex(wire)["valid"] is True

    bad_wire = '~= SYNTEX/4.0 id="bad"\n@sig x1: !0: $(whoami) > UUU\n'
    bad_res = verify_syntex(bad_wire)
    assert bad_res["valid"] is False
    assert any("SLAW_01" in f for f in bad_res["findings"])


def test_format_triad_output_routes_all_five_formats_bounded() -> None:
    sample = {
        "ok": True,
        "command": "status",
        "hits": [
            {"id": f"h_{i}", "wing": "coding", "room": "cli", "content": "x" * 120}
            for i in range(60)
        ],
    }
    for fmt in SUPPORTED_FORMATS:
        out = format_triad_output(sample, fmt=fmt, max_chars=MAX_OUTPUT_CHARS)
        assert len(out) <= MAX_OUTPUT_CHARS
        assert isinstance(out, str) and out.strip()
    assert json.loads(format_triad_output({"ok": True, "n": 1}, fmt="json"))["n"] == 1
    assert "**ok**" in format_triad_output({"ok": True, "n": 1}, fmt="markdown")
    with pytest.raises(ValueError, match="Unsupported format"):
        format_triad_output({"ok": True}, fmt="xml")


# ---------------------------------------------------------------------------
# MemPalace ?mode=ro Keyset Migration tests
# ---------------------------------------------------------------------------


def _build_synthetic_mempalace(mp_dir: Path, secret: str) -> None:
    palace_dir = mp_dir / "palace"
    palace_dir.mkdir(parents=True, exist_ok=True)
    chroma_db = palace_dir / "chroma.sqlite3"
    conn = sqlite3.connect(str(chroma_db))
    conn.execute(
        "CREATE TABLE embeddings(id INTEGER PRIMARY KEY, segment_id TEXT, embedding_id TEXT)"
    )
    conn.execute(
        "CREATE TABLE embedding_metadata("
        "id INTEGER, key TEXT, string_value TEXT, int_value INTEGER, "
        "float_value REAL, bool_value INTEGER)"
    )
    rows = [
        (
            1,
            "eid_1",
            "coding",
            "architecture",
            "evidentiary",
            "Use Git reftables for zero-daemon CAS.",
            "",
        ),
        (
            2,
            "eid_2",
            "science",
            "experiments",
            "formal_isomorphism",
            "Benchmark retrieval separates recall from QA.",
            "",
        ),
        (
            3,
            "eid_3",
            "diary",
            "diary",
            "episodic_trace",
            "Agent reflection journal entry.",
            "agent_alpha",
        ),
        (
            4,
            "eid_4",
            "coding",
            "secrets",
            "evidentiary",
            f"Leak test token {secret} in drawer",
            "",
        ),
    ]
    for pk, eid, wing, room, hall, doc, agent in rows:
        conn.execute(
            "INSERT INTO embeddings(id, segment_id, embedding_id) VALUES (?, 'seg', ?)",
            (pk, eid),
        )
        meta_items = [
            ("chroma:document", doc),
            ("wing", wing),
            ("room", room),
            ("hall", hall),
            ("source_file", f"{room}.py"),
            ("filed_at", "2026-12-01T00:00:00Z"),
        ]
        if agent:
            meta_items.append(("added_by", agent))
        for k, v in meta_items:
            conn.execute(
                "INSERT INTO embedding_metadata(id, key, string_value) VALUES (?, ?, ?)",
                (pk, k, v),
            )
    conn.commit()
    conn.close()

    kg_db = mp_dir / "knowledge_graph.sqlite3"
    kconn = sqlite3.connect(str(kg_db))
    kconn.execute(
        "CREATE TABLE entities("
        "id TEXT PRIMARY KEY, name TEXT, type TEXT, properties TEXT, created_at TEXT)"
    )
    kconn.execute(
        "CREATE TABLE triples("
        "id TEXT PRIMARY KEY, subject TEXT, predicate TEXT, object TEXT, "
        "valid_from TEXT, valid_to TEXT, confidence REAL, source_closet TEXT, "
        "source_file TEXT, source_drawer_id TEXT, adapter_name TEXT, extracted_at TEXT)"
    )
    kconn.execute(
        "INSERT INTO entities VALUES ('e1', 'git-cortex', 'system', '{}', '2026-12-01T00:00:00Z')"
    )
    kconn.execute(
        "INSERT INTO triples VALUES ("
        "'t1', 'git-cortex', 'uses_storage', 'reftable', '2026-12-01T00:00:00Z', "
        "NULL, 0.99, '', 'arch.py', 'eid_1', 'manual', '2026-12-01T00:00:00Z')"
    )
    kconn.commit()
    kconn.close()

    (mp_dir / "tunnels.json").write_text(
        json.dumps(
            {
                "tunnels": [
                    {
                        "source": {"wing": "coding", "room": "architecture", "drawer_id": "eid_1"},
                        "target": {"wing": "science", "room": "experiments", "drawer_id": "eid_2"},
                        "label": "architecture<->benchmark",
                        "strength": 0.92,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (mp_dir / "hallways.json").write_text(
        json.dumps(
            {
                "hallways": [
                    {"wing": "coding", "entity_a": "reftable", "entity_b": "fts5", "strength": 0.88}
                ]
            }
        ),
        encoding="utf-8",
    )
    (mp_dir / "identity.txt").write_text(
        "Primary role: Principal Systems Architect.\n", encoding="utf-8"
    )


def test_migrate_mempalace_readonly_keyset_and_pii_policies(tmp_path: Path) -> None:
    secret = _fake_api_secret()
    mp_dir = tmp_path / "mempalace"
    _build_synthetic_mempalace(mp_dir, secret)

    chroma_db = mp_dir / "palace" / "chroma.sqlite3"
    kg_db = mp_dir / "knowledge_graph.sqlite3"
    chroma_db.chmod(0o444)
    kg_db.chmod(0o444)
    chroma_mtime = chroma_db.stat().st_mtime_ns
    kg_mtime = kg_db.stat().st_mtime_ns

    try:
        # 1. Dry-run leaves repo untouched and does not mutate source SQLite files.
        repo_dry = tmp_path / "repo_dry"
        dry = migrate_mempalace(mp_dir, repo_dry, pii_policy="redact", dry_run=True, batch_size=2)
        assert dry["dry_run"] is True
        assert dry["drawers_scanned"] == 4
        assert dry["drawers_committed"] == 0
        assert dry["keyset_batches"] >= 3
        assert not (repo_dry / ".git").exists()

        # 2. Live migration with pii_policy="redact" commits redacted items & identity.
        repo_redact = tmp_path / "repo_redact"
        res_r = migrate_mempalace(mp_dir, repo_redact, pii_policy="redact", batch_size=2)
        assert res_r["ok"] is True
        assert res_r["drawers_committed"] >= 4
        assert res_r["diaries_committed"] == 1
        assert res_r["triples_committed"] == 1
        assert res_r["tunnels_committed"] >= 1
        assert res_r["hallways_committed"] >= 1
        assert res_r["redacted_count"] >= 1
        assert secret not in (repo_redact / ".git" / "info" / "cortex_identity.txt").read_text(
            encoding="utf-8"
        )
        hits = gc_cache.query_hybrid_walk(repo_redact, "reftables", top_k=5)
        assert hits
        # Assert secret string never leaked into Git blobs.
        pl = GitPlumbing(repo_redact)
        try:
            for hit in gc_cache.query_hybrid_walk(repo_redact, "Leak test token", top_k=5):
                blob_txt = pl.cat_file_batch([hit.sha])[hit.sha].decode("utf-8", errors="replace")
                assert secret not in blob_txt
        finally:
            pl.close()

        # 3. pii_policy="quarantine_t3" quarantines secret drawer instead of committing it.
        repo_q = tmp_path / "repo_quarantine"
        res_q = migrate_mempalace(mp_dir, repo_q, pii_policy="quarantine_t3", batch_size=2)
        assert res_q["quarantined_t3_count"] >= 1
        assert res_q["drawers_committed"] < res_r["drawers_committed"]

        # Verify source DBs remain completely unmodified (?mode=ro + no WAL/SHM created).
        assert chroma_db.stat().st_mtime_ns == chroma_mtime
        assert kg_db.stat().st_mtime_ns == kg_mtime
        assert not (mp_dir / "palace" / "chroma.sqlite3-wal").exists()
        assert not (mp_dir / "knowledge_graph.sqlite3-wal").exists()
    finally:
        chroma_db.chmod(0o644)
        kg_db.chmod(0o644)


def test_migrate_mempalace_shadow_fts5_fallback(tmp_path: Path) -> None:
    mp_dir = tmp_path / "mp_shadow"
    mp_dir.mkdir()
    shadow_db = mp_dir / "palace_fts5_shadow.sqlite3"
    conn = sqlite3.connect(str(shadow_db))
    conn.execute(
        "CREATE TABLE palace_rows("
        "row_id INTEGER PRIMARY KEY, collection TEXT, embedding_id TEXT, wing TEXT, room TEXT, "
        "hall TEXT, source_file TEXT, filed_at TEXT, document TEXT, metadata_json TEXT)"
    )
    conn.execute(
        "INSERT INTO palace_rows VALUES ("
        "1, 'col', 'sh_1', 'coding', 'cache', 'evidentiary', 'cache.py', "
        "'2026-12-02T00:00:00Z', 'Shadow FTS5 keyset fallback works cleanly.', '{}')"
    )
    conn.commit()
    conn.close()

    repo = tmp_path / "repo_shadow"
    res = migrate_mempalace(mp_dir, repo, batch_size=1)
    assert res["shadow_db_present"] is True
    assert res["drawers_committed"] == 1
    assert res["cache"]["drawer_count"] >= 1


# ---------------------------------------------------------------------------
# 8-Format Conversation & .gitignore Repo Miner tests
# ---------------------------------------------------------------------------


def _write_eight_format_fixtures(src_dir: Path) -> dict[str, Path]:
    src_dir.mkdir(parents=True, exist_ok=True)
    # 1. claude_code
    p_cc = src_dir / "claude_code.jsonl"
    p_cc.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "user",
                        "uuid": "cc1",
                        "sessionId": "s_cc",
                        "timestamp": "2026-12-01T00:00:00Z",
                        "message": {
                            "content": (
                                "<system-reminder>ignore me</system-reminder>"
                                "How do we store Git drawers?"
                            )
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "assistant",
                        "uuid": "cc2",
                        "sessionId": "s_cc",
                        "timestamp": "2026-12-01T00:00:05Z",
                        "message": {
                            "content": [{"type": "text", "text": "Use plumbing hash-object."}]
                        },
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    # 2. codex
    p_cx = src_dir / "codex.jsonl"
    p_cx.write_text(
        "\n".join(
            [
                json.dumps({"type": "session_meta", "payload": {"id": "s_cx"}}),
                json.dumps(
                    {
                        "type": "response_item",
                        "timestamp": "2026-12-01T01:00:00Z",
                        "payload": {
                            "type": "message",
                            "role": "user",
                            "content": [{"text": "Explain Codex WAL batching."}],
                        },
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    # 3. gemini_cli
    p_gc = src_dir / "gemini_cli.json"
    p_gc.write_text(
        json.dumps(
            {
                "sessionId": "s_gc",
                "messages": [
                    {
                        "id": "g1",
                        "type": "user",
                        "timestamp": "2026-12-01T02:00:00Z",
                        "content": "Gemini CLI bitemporal query test.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    # 4. agy_transcript
    p_ag = src_dir / "agy.jsonl"
    p_ag.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "USER_INPUT",
                        "source": "USER_PROMPT",
                        "conversation_id": "conv_agy",
                        "step_index": 0,
                        "created_at": "2026-12-01T03:00:00Z",
                        "content": "AGY transcript mining support.",
                    }
                ),
                json.dumps(
                    {
                        "type": "MODEL_RESPONSE",
                        "source": "MODEL",
                        "conversation_id": "conv_agy",
                        "step_index": 1,
                        "created_at": "2026-12-01T03:00:04Z",
                        "content": "Verified AGY step parser.",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    # 5. claude_ai
    p_ca = src_dir / "claude_ai.json"
    p_ca.write_text(
        json.dumps(
            [
                {
                    "uuid": "ca_sess",
                    "chat_messages": [
                        {
                            "uuid": "m1",
                            "sender": "human",
                            "text": "Claude.ai JSON export parsing check.",
                            "created_at": "2026-12-01T04:00:00Z",
                        }
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )
    # 6. chatgpt
    p_cg = src_dir / "chatgpt.json"
    p_cg.write_text(
        json.dumps(
            [
                {
                    "id": "cg_sess",
                    "mapping": {
                        "root": {"id": "root", "parent": None, "children": ["n1"], "message": None},
                        "n1": {
                            "id": "n1",
                            "parent": "root",
                            "children": [],
                            "message": {
                                "id": "msg1",
                                "author": {"role": "user"},
                                "content": {"parts": ["ChatGPT tree export check."]},
                                "create_time": 1733011200,
                            },
                        },
                    },
                }
            ]
        ),
        encoding="utf-8",
    )
    # 7. slack
    p_sl = src_dir / "slack.json"
    p_sl.write_text(
        json.dumps(
            [
                {
                    "type": "message",
                    "user": "U12345",
                    "ts": "1733011201.000100",
                    "text": "Slack export thread check for memory.",
                }
            ]
        ),
        encoding="utf-8",
    )
    # 8. markdown transcript
    p_md = src_dir / "notes.md"
    p_md.write_text(
        "> Why avoid O(N log N) SQLite sorts?\n"
        "Use keyset pagination WHERE id > ? ORDER BY id LIMIT 1000.\n",
        encoding="utf-8",
    )
    return {
        "claude_code": p_cc,
        "codex": p_cx,
        "gemini_cli": p_gc,
        "agy_transcript": p_ag,
        "claude_ai": p_ca,
        "chatgpt": p_cg,
        "slack": p_sl,
        "markdown": p_md,
    }


def test_mine_sources_all_8_formats_gitignore_and_incremental_cursors(tmp_path: Path) -> None:
    fixtures_dir = tmp_path / "convos"
    paths = _write_eight_format_fixtures(fixtures_dir)

    assert "ignore me" not in strip_noise("<system-reminder>ignore me</system-reminder>keep me")

    repo = tmp_path / "cortex_repo"
    res1 = mine_sources(fixtures_dir, repo, preset="coding")
    assert res1["ok"] is True
    assert set(res1["formats_detected"].keys()) == set(CONVO_FORMATS)
    first_committed = res1["drawers_committed"]
    assert first_committed >= 8

    # Re-run without changes: cursor + item_key skip everything cleanly.
    res2 = mine_sources(fixtures_dir, repo, preset="coding")
    assert res2["drawers_committed"] == 0
    assert res2["skipped_existing"] > 0

    # Append 1 new line to claude_code JSONL -> ONLY that new turn is mined.
    with paths["claude_code"].open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "type": "user",
                    "uuid": "cc3",
                    "sessionId": "s_cc",
                    "timestamp": "2026-12-01T00:01:00Z",
                    "message": {"content": "Incremental cursor test appended turn."},
                }
            )
            + "\n"
        )
    res3 = mine_sources(fixtures_dir, repo, preset="coding")
    assert res3["drawers_committed"] == 1

    # Code directory with .gitignore + ignored artifacts.
    code_dir = tmp_path / "code_project"
    (code_dir / "src").mkdir(parents=True)
    (code_dir / "ignored_dir").mkdir()
    (code_dir / ".gitignore").write_text("*.log\nignored_dir/\n", encoding="utf-8")
    (code_dir / "src" / "app.py").write_text(
        "def hello() -> str:\n    return 'world'\n", encoding="utf-8"
    )
    (code_dir / "debug.log").write_text("should never be mined", encoding="utf-8")
    (code_dir / "ignored_dir" / "secret.py").write_text("should never be mined", encoding="utf-8")

    code_res = mine_sources(code_dir, tmp_path / "code_cortex", preset="research")
    assert code_res["files_scanned"] == 1
    assert code_res["drawers_committed"] == 1


# ---------------------------------------------------------------------------
# Reproducible Offline Benchmarks & Epistemic Firewall tests
# ---------------------------------------------------------------------------


def test_competitor_benchmark_harness_offline_and_epistemic_firewall(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = run_benchmark_suite(suite="all", limit=2)
    assert report["ok"] is True
    assert report["epistemic_firewall"] == "retrieval_recall_and_end_to_end_qa_strictly_separated"

    w_sec = report["sections"]["w1_w6"]
    for w_name in ("W1", "W2", "W3", "W4"):
        gc_m = w_sec["workloads"][w_name]["git_cortex"]
        assert 0.0 <= gc_m["recall_at_5"] <= 1.0
        assert 0.0 <= gc_m["ndcg_at_10"] <= 1.0

    for sec_name in ("longmemeval", "locomo"):
        sec = report["sections"][sec_name]
        assert sec["metric_family"] == "retrieval_recall_only"
        assert sec["end_to_end_qa"]["evaluated"] is False
        assert sec["end_to_end_qa"]["llm_judge_accuracy"] is None
        assert sec["retrieval_recall"]["recall_at_5"] >= 0.0

    out_quipu = tmp_path / "bench.quipu"
    rc = bench_main(["--suite", "w1_w6", "--format", "quipu", "--out", str(out_quipu)])
    assert rc == 0
    captured = capsys.readouterr().out
    assert "~= QUIPU/2.1" in captured
    assert verify_quipu(out_quipu.read_text(encoding="utf-8"))["valid"] is True


def _cli_json(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, Any]]:
    rc = cli.main(argv)
    out = capsys.readouterr().out
    assert len(out) <= MAX_OUTPUT_CHARS
    return rc, dict(json.loads(out))


def _verify_kg_and_diary_cli(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc, add_res = _cli_json(
        [
            "kg",
            "--repo",
            str(repo),
            "add",
            "--subject",
            "git-cortex",
            "--predicate",
            "targets_role",
            "--object",
            "local-first-memory",
            "--valid-from",
            "2026-01-01T00:00:00Z",
            "--json",
        ],
        capsys,
    )
    assert rc == EXIT_OK
    assert add_res["triple"]["subject"] == "git-cortex"

    rc, q_res = _cli_json(
        [
            "kg",
            "--repo",
            str(repo),
            "query",
            "git-cortex",
            "--as-of",
            "2026-06-01T00:00:00Z",
            "--json",
        ],
        capsys,
    )
    assert rc == EXIT_OK and q_res["count"] == 1

    rc, inv_res = _cli_json(
        [
            "kg",
            "--repo",
            str(repo),
            "invalidate",
            "--subject",
            "git-cortex",
            "--predicate",
            "targets_role",
            "--object",
            "local-first-memory",
            "--valid-to",
            "2026-05-01T00:00:00Z",
            "--json",
        ],
        capsys,
    )
    assert rc == EXIT_OK and inv_res["invalidated"] == 1

    rc, tl_res = _cli_json(["kg", "--repo", str(repo), "timeline", "git-cortex", "--json"], capsys)
    assert rc == EXIT_OK and tl_res["count"] == 1

    rc, dw_res = _cli_json(
        [
            "diary",
            "--repo",
            str(repo),
            "write",
            "--agent",
            "architect",
            "--content",
            "Session 1 diary observation cleanly saved.",
            "--json",
        ],
        capsys,
    )
    assert rc == EXIT_OK and dw_res["ok"] is True

    rc, dr_res = _cli_json(
        ["diary", "--repo", str(repo), "read", "--agent", "architect", "--json"], capsys
    )
    assert rc == EXIT_OK and dr_res["count"] == 1

    rc, blocked_diary = _cli_json(
        [
            "diary",
            "--repo",
            str(repo),
            "write",
            "--agent",
            "architect",
            "--content",
            f"Leaked {_fake_api_secret()} secret",
            "--json",
        ],
        capsys,
    )
    assert rc == EXIT_GATE0_BLOCK and blocked_diary["ok"] is False


def _verify_drawer_lifecycle_cli(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc, get_res = _cli_json(["drawer", "--repo", str(repo), "get", "drw-default", "--json"], capsys)
    assert rc == EXIT_OK and "reftable" in get_res["drawer"]["content"]

    rc, upd_res = _cli_json(
        [
            "drawer",
            "--repo",
            str(repo),
            "update",
            "drw-default",
            "--content",
            "Updated v0.3.0 Git reftable cognitive memory engine.",
            "--json",
        ],
        capsys,
    )
    assert rc == EXIT_OK and upd_res["new_sha"] != upd_res["old_sha"]

    _cli_json(
        [
            "remember",
            "--repo",
            str(repo),
            "--id",
            "drw-dup-1",
            "--content",
            "Deterministic local keyset pagination prevents O(N log N) SQLite sort.",
            "--json",
        ],
        capsys,
    )
    _cli_json(
        [
            "remember",
            "--repo",
            str(repo),
            "--id",
            "drw-dup-2",
            "--content",
            "Deterministic local keyset pagination prevents O(N log N) sqlite sort.",
            "--json",
        ],
        capsys,
    )
    rc, dedup_res = _cli_json(["drawer", "--repo", str(repo), "dedup", "--json"], capsys)
    assert rc == EXIT_OK and dedup_res["tombstoned"] >= 1

    rc, del_res = _cli_json(
        ["drawer", "--repo", str(repo), "delete", "drw-default", "--json"], capsys
    )
    assert rc == EXIT_OK and del_res["tombstoned"] is True

    rc, list_res = _cli_json(["drawer", "--repo", str(repo), "list", "--json"], capsys)
    assert rc == EXIT_OK
    assert all(d["drawer_id"] != "drw-default" for d in list_res["drawers"])

    rc, missing_res = _cli_json(
        ["drawer", "--repo", str(repo), "get", "nonexistent-id", "--json"], capsys
    )
    assert rc == EXIT_MISSING_SHA and missing_res["ok"] is False


def test_v03_cli_and_mcp_new_surface_end_to_end(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "v03_repo"
    rc, init_res = _cli_json(["init", "--path", str(repo), "--preset", "coding", "--json"], capsys)
    assert rc == EXIT_OK and init_res["ok"] is True

    rc, rem_res = _cli_json(
        [
            "remember",
            "--repo",
            str(repo),
            "--id",
            "drw-default",
            "--content",
            "Zero-daemon Git reftable cognitive memory engine.",
            "--json",
        ],
        capsys,
    )
    assert rc == EXIT_OK
    assert rem_res["wing"] == "coding"
    assert rem_res["room"] == "general"
    assert rem_res["hall"] == "evidentiary"

    _verify_kg_and_diary_cli(repo, capsys)
    _verify_drawer_lifecycle_cli(repo, capsys)

    rc, wake_res = _cli_json(["wake-up", "--repo", str(repo), "--format", "json"], capsys)
    assert rc == EXIT_OK and "brief" in wake_res

    rc_q = cli.main(["status", "--repo", str(repo), "--format", "quipu"])
    assert rc_q == EXIT_OK and verify_quipu(capsys.readouterr().out)["valid"] is True

    rc_s = cli.main(["wake-up", "--repo", str(repo), "--format", "syntex"])
    assert rc_s == EXIT_OK and verify_syntex(capsys.readouterr().out)["valid"] is True

    rc_md = cli.main(["wake-up", "--repo", str(repo)])
    assert rc_md == EXIT_OK and "L0:" in capsys.readouterr().out

    convo_src = tmp_path / "mine_src"
    _write_eight_format_fixtures(convo_src)
    rc, mine_res = _cli_json(["mine", "--repo", str(repo), str(convo_src), "--json"], capsys)
    assert rc == EXIT_OK and mine_res["drawers_committed"] >= 8

    mp_src = tmp_path / "mp_cli"
    _build_synthetic_mempalace(mp_src, _fake_api_secret())
    rc, mig_res = _cli_json(
        [
            "migrate",
            "--repo",
            str(repo),
            "mempalace",
            "--source",
            str(mp_src),
            "--dry-run",
            "--json",
        ],
        capsys,
    )
    assert rc == EXIT_OK and mig_res["drawers_scanned"] == 4

    mcp_wake = mcp_server.handle_jsonrpc_request(
        {
            "jsonrpc": "2.0",
            "id": 91,
            "method": "tools/call",
            "params": {"name": "cortex_wake_up", "arguments": {"limit": 5}},
        },
        repo_path=repo,
    )
    wake_body = json.loads(mcp_wake["result"]["content"][0]["text"])
    assert wake_body["ok"] is True and wake_body["essential_count"] >= 1
