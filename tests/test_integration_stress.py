"""Modality 2: Concurrent CAS/sleep, hook violation, SQLite self-heal, and 200-req MCP stress."""

from __future__ import annotations

import io
import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from git_cortex import mcp_server
from git_cortex.cache import (
    compute_cache_checksum,
    open_readonly_cache,
    query_hybrid_walk,
    rebuild_cache,
    resolve_cache_path,
    zpd_review_queue,
)
from git_cortex.models import (
    MAX_OUTPUT_CHARS,
    DrawerRecord,
    EpistemicTier,
    FSRSState,
    HallType,
    TunnelEdge,
    encode_fsrs_note,
    encode_tunnel_note,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import RustBridge
from git_cortex.sleep import run_sleep_consolidation


def _synth_token(prefix: str, body: str) -> str:
    return "".join((prefix, body))


def _run_concurrent_worker(
    repo: Path,
    wid: int,
    b_base: str,
    now_iso: str,
    barrier: threading.Barrier,
    errors: list[str],
    committed_blobs: list[str],
    lock: threading.Lock,
) -> None:
    wings = ("science", "coding", "creativity", "quality")
    local_pl = GitPlumbing(repo, use_reftable=True)
    try:
        barrier.wait(timeout=15.0)
        if wid % 2 == 0:
            wing = wings[(wid // 2) % len(wings)]
            blob_s, _ = local_pl.commit_drawer(
                DrawerRecord(
                    drawer_id=f"w_{wid}_cas",
                    wing=wing,
                    hall=HallType.METHODOLOGICAL,
                    room="cas_room",
                    content=f"Concurrent CAS worker {wid} durable trace",
                    aaak_cue=f"CONC:W{wid}",
                    created_at=now_iso,
                )
            )
            with lock:
                committed_blobs.append(blob_s)
        else:
            local_pl.switch_focus_slot((wid % 4) + 1)

        t_line = encode_tunnel_note(
            TunnelEdge(
                src_sha=b_base,
                dst_sha=b_base,
                hall=HallType.FORMAL_ISOMORPHISM,
                boundary_object=f"stress_w_{wid}",
                epistemic_tier=EpistemicTier.VERIFIED,
                created_at=now_iso,
            )
        )
        local_pl.append_note_line("refs/notes/tunnels", b_base, t_line, worker_id=f"w{wid}")
        f_line = encode_fsrs_note(
            FSRSState(sha=b_base, stability=float(wid + 2), reps=wid + 1, last_review=now_iso)
        )
        local_pl.append_note_line("refs/notes/fsrs", b_base, f_line, worker_id=f"w{wid}")
    except Exception as exc:  # noqa: BLE001
        with lock:
            errors.append(f"w{wid}:{exc}")
    finally:
        local_pl.close()


def test_integration_8worker_concurrent_cas_and_sleep_consolidation(tmp_path: Path) -> None:
    repo = tmp_path / "concurrent_8w"
    pl = GitPlumbing(repo, use_reftable=True)
    pl.init_cortex_repo()
    now_iso = datetime.now(UTC).isoformat()
    b_base, _ = pl.commit_drawer(
        DrawerRecord(
            drawer_id="base_0",
            wing="science",
            hall=HallType.EVIDENTIARY,
            room="concurrency",
            content="Base anchor for 8-worker concurrency stress",
            aaak_cue="CONC:BASE",
            created_at=now_iso,
        )
    )

    barrier = threading.Barrier(9)
    errors: list[str] = []
    lock = threading.Lock()
    committed_blobs: list[str] = []
    sleep_outcomes: list[dict[str, Any]] = []

    def _sleep_worker() -> None:
        sleep_pl = GitPlumbing(repo, use_reftable=True)
        with RustBridge(force_fallback=True) as rb:
            try:
                barrier.wait(timeout=15.0)
                sleep_outcomes.append(
                    run_sleep_consolidation(sleep_pl, rebuild_cache=True, bridge=rb)
                )
            except Exception as exc:  # noqa: BLE001
                with lock:
                    errors.append(f"sleep:{exc}")
            finally:
                sleep_pl.close()

    threads = [
        threading.Thread(
            target=_run_concurrent_worker,
            args=(repo, idx, b_base, now_iso, barrier, errors, committed_blobs, lock),
        )
        for idx in range(8)
    ]
    threads.append(threading.Thread(target=_sleep_worker))
    for thr in threads:
        thr.start()
    for thr in threads:
        thr.join(timeout=30.0)

    with RustBridge(force_fallback=True) as drain_rb:
        drain = run_sleep_consolidation(pl, rebuild_cache=True, bridge=drain_rb)

    assert errors == []
    assert sleep_outcomes and sleep_outcomes[0]["ok"] is True
    assert drain["ok"] is True
    assert len(committed_blobs) == 4
    assert pl.run_git(["for-each-ref", "refs/notes/workers/"], check=False).stdout.strip() == ""

    t_bodies = [txt for _, txt in pl.read_notes_lines("refs/notes/tunnels")]
    f_bodies = [txt for _, txt in pl.read_notes_lines("refs/notes/fsrs")]
    for wid in range(8):
        assert any(f"stress_w_{wid}" in line for line in t_bodies)
        assert any(f"reps={wid + 1}" in line for line in f_bodies)

    hits = query_hybrid_walk(repo, "Concurrent CAS worker 6 durable trace", top_k=5)
    assert any(h.sha in committed_blobs for h in hits)
    assert len(compute_cache_checksum(resolve_cache_path(repo))) == 64
    pl.close()


def test_integration_reference_transaction_hook_blocks(tmp_path: Path) -> None:
    repo = tmp_path / "hook_blocks"
    pl = GitPlumbing(repo, use_reftable=True)
    pl.init_cortex_repo()
    _, c1 = pl.commit_drawer(
        DrawerRecord("clean1", "coding", HallType.EVIDENTIARY, "base", "Clean baseline payload")
    )
    coding_tip_before = pl.run_git(["rev-parse", "refs/wings/coding"]).stdout.strip()

    assert pl.run_git(["update-ref", "refs/wings/protected/seal", c1], check=False).returncode != 0
    for bad_slot in ("refs/focus/slot_0", "refs/focus/slot_5", "refs/focus/bad_name"):
        assert pl.run_git(["update-ref", bad_slot, c1], check=False).returncode != 0
    act_proc = pl.run_git(["symbolic-ref", "refs/focus/active", "refs/focus/slot_9"], check=False)
    assert act_proc.returncode != 0

    secret_val = _synth_token("ghp_", "Zx98Yu76Wt54Sr32Qp10Nm98Lk76Ji54Hg32")
    bad_blob = pl.hash_object(f"leaked={secret_val}", write=True)
    bad_tree = pl.run_git(["mktree"], stdin_text=f"100644 blob {bad_blob}\tbad.md\n").stdout.strip()
    bad_commit = pl.run_git(
        ["commit-tree", bad_tree, "-p", c1], stdin_text="bad commit\n"
    ).stdout.strip()
    pii_proc = pl.run_git(["update-ref", "refs/wings/coding", bad_commit, c1], check=False)
    assert pii_proc.returncode != 0

    pl.commit_drawer(
        DrawerRecord("p1", "coding", HallType.METHODOLOGICAL, "temp", "palace route alpha text"),
        ref_name="refs/palaces/temp/r1",
    )
    pal_blob = pl.hash_object("palace route alpha text", write=True)
    pal_tree = pl.run_git(["mktree"], stdin_text=f"100644 blob {pal_blob}\tp.md\n").stdout.strip()
    pal_commit = pl.run_git(["commit-tree", pal_tree], stdin_text="reused\n").stdout.strip()
    ghost_proc = pl.run_git(["update-ref", "refs/palaces/temp/r1", pal_commit], check=False)
    assert ghost_proc.returncode != 0

    note_txt = "T:aaa<->bbb|evidentiary|x|w=0.5|dir=bi|tier=verified"
    dangling_blob = pl.hash_object(note_txt, write=True)
    dangling_tree = pl.run_git(
        ["mktree"], stdin_text=f"100644 blob {dangling_blob}\t{'f' * 40}\n"
    ).stdout.strip()
    dangling_commit = pl.run_git(["commit-tree", dangling_tree], stdin_text="d\n").stdout.strip()
    dng_proc = pl.run_git(["update-ref", "refs/notes/tunnels", dangling_commit], check=False)
    assert dng_proc.returncode != 0

    bad_note_blob = pl.hash_object('{"json":"forbidden"}\n', write=True)
    bad_note_tree = pl.run_git(
        ["mktree"], stdin_text=f"100644 blob {bad_note_blob}\t{c1}\n"
    ).stdout.strip()
    bad_note_commit = pl.run_git(["commit-tree", bad_note_tree], stdin_text="bn\n").stdout.strip()
    bn_proc = pl.run_git(["update-ref", "refs/notes/tunnels", bad_note_commit], check=False)
    assert bn_proc.returncode != 0

    pl.run_git(["config", "core.splitIndex", "true"])
    assert pl.run_git(["update-ref", "refs/focus/slot_1", c1], check=False).returncode != 0
    pl.run_git(["config", "core.splitIndex", "false"])

    assert pl.run_git(["rev-parse", "refs/wings/coding"]).stdout.strip() == coding_tip_before
    pl.close()


def test_integration_corrupt_sqlite_self_healing_rebuild(tmp_path: Path) -> None:
    repo = tmp_path / "self_heal"
    pl = GitPlumbing(repo, use_reftable=True)
    pl.init_cortex_repo()
    now_iso = datetime.now(UTC).isoformat()

    shas: list[str] = []
    for wing, text in (
        ("science", "Hippocampal barcoding deterministic memory anchor"),
        ("coding", "Git reftable concurrent isolation substrate"),
        ("creativity", "Koestler bisociation synthesis graph"),
    ):
        b_sha, _ = pl.commit_drawer(
            DrawerRecord(
                drawer_id=f"heal_{wing}",
                wing=wing,
                hall=HallType.EVIDENTIARY,
                room="heal",
                content=text,
                aaak_cue=f"HEAL:{wing.upper()}",
                created_at=now_iso,
            )
        )
        shas.append(b_sha)

    with RustBridge(force_fallback=True) as rb:
        rebuild_cache(pl, incremental=False, bridge=rb, enable_qvec=True)
        cpath = resolve_cache_path(repo)
        orig_bytes = cpath.read_bytes()
        orig_chk = compute_cache_checksum(cpath)
        orig_hits = [h.sha for h in query_hybrid_walk(repo, "Hippocampal barcoding", bridge=rb)]
        assert shas[0] in orig_hits

        corrupt_modes: list[bytes] = [
            b"",
            b"CORRUPT_SQLITE_GARBAGE_" * 32,
            orig_bytes[: max(16, len(orig_bytes) // 3)],
        ]
        for payload in corrupt_modes:
            cpath.write_bytes(payload)
            assert open_readonly_cache(cpath) is None
            assert query_hybrid_walk(repo, "Hippocampal barcoding", bridge=rb) == []
            assert zpd_review_queue(repo) == []

            walk_resp = mcp_server.handle_jsonrpc_request(
                {
                    "jsonrpc": "2.0",
                    "id": 99,
                    "method": "tools/call",
                    "params": {
                        "name": "cortex_tunnel",
                        "arguments": {"action": "walk", "query": "Hippocampal barcoding"},
                    },
                },
                repo_path=repo,
                bridge=rb,
            )
            body = json.loads(walk_resp["result"]["content"][0]["text"])
            assert body["ok"] is True and body["count"] >= 1
            assert compute_cache_checksum(cpath) == orig_chk

        cpath.unlink()
        bad_conn = sqlite3.connect(str(cpath))
        bad_conn.execute("CREATE TABLE unrelated(x TEXT)")
        bad_conn.commit()
        bad_conn.close()
        assert query_hybrid_walk(repo, "Hippocampal barcoding", bridge=rb) == []
        rebuilt = rebuild_cache(pl, incremental=True, bridge=rb, enable_qvec=True)
        assert rebuilt["rebuilt"] is True
        assert compute_cache_checksum(cpath) == orig_chk
    pl.close()


def _build_mcp_batch_requests(wings: tuple[str, ...]) -> tuple[list[str], int]:
    reqs: list[dict[str, Any]] = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2026-07-28"},
        },
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "ping"},
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "cortex_init", "arguments": {}},
        },
    ]
    req_id = 5
    for idx in range(60):
        wing = wings[idx % len(wings)]
        reqs.append(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {
                    "name": "cortex_remember",
                    "arguments": {
                        "wing": wing,
                        "room": f"r_{idx % 5}",
                        "hall": "evidentiary",
                        "drawer_id": f"mcp_b_{idx}",
                        "content": f"MCP stress payload #{idx} hippocampal routing {wing}",
                        "aaak_cue": f"MCP:{idx}",
                    },
                },
            }
        )
        req_id += 1
    for idx in range(40):
        reqs.append(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {"name": "cortex_switch", "arguments": {"slot": (idx % 4) + 1}},
            }
        )
        req_id += 1
    for idx in range(40):
        reqs.append(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {
                    "name": "cortex_tunnel",
                    "arguments": {
                        "action": "walk",
                        "query": f"hippocampal routing #{idx}",
                        "top_k": 5,
                    },
                },
            }
        )
        req_id += 1
    ops = ("cortex_status", "cortex_wunderkammer", "cortex_attractor", "cortex_logbook")
    for idx in range(40):
        tool_name = ops[idx % 4]
        args_map: dict[str, dict[str, Any]] = {
            "cortex_status": {"due_limit": 5},
            "cortex_wunderkammer": {"action": "status"},
            "cortex_attractor": {"action": "list"},
            "cortex_logbook": {
                "action": "append",
                "epoch_id": "mcp-batch",
                "locus_index": (idx // 4) + 1,
            },
        }
        reqs.append(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": args_map[tool_name]},
            }
        )
        req_id += 1
    for idx in range(16):
        if idx % 2 == 0:
            idea = {"id": f"B-{idx}", "title": "Stress", "problem": "Latency"}
            params: dict[str, Any] = {
                "name": "cortex_capsule_synthesize",
                "arguments": {"action": "synthesize", "idea": idea},
            }
        else:
            params = {
                "name": "cortex_operad",
                "arguments": {"action": "export", "wing": "science"},
            }
        reqs.append({"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": params})
        req_id += 1

    lines = [json.dumps(r, ensure_ascii=False) for r in reqs]
    return lines, len(lines)


def test_integration_200_request_mcp_stdio_batch_stress(tmp_path: Path) -> None:
    repo = tmp_path / "mcp_200"
    lines, total = _build_mcp_batch_requests(("research", "codebase", "architecture", "security"))
    assert total == 200

    in_stream = io.StringIO("\n".join(lines) + "\n")
    out_stream = io.StringIO()
    exit_code = mcp_server.serve_stdio(repo, stdin=in_stream, stdout=out_stream)
    assert exit_code == 0

    raw_responses = [ln for ln in out_stream.getvalue().splitlines() if ln.strip()]
    assert len(raw_responses) == 200
    for idx, raw_line in enumerate(raw_responses, start=1):
        assert len(raw_line) <= MAX_OUTPUT_CHARS
        parsed = json.loads(raw_line)
        assert parsed["id"] == idx
        assert "result" in parsed
        if idx >= 4:
            text_payload = parsed["result"]["content"][0]["text"]
            assert len(text_payload) <= MAX_OUTPUT_CHARS
            inner = json.loads(text_payload)
            assert inner["ok"] is True
