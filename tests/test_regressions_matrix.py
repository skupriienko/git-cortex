"""Modality 5: Explicit REG-01..REG-20 regression matrix locking all fixed defects."""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess  # nosec B404
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from git_cortex.cache import (
    open_readonly_cache,
    query_hybrid_walk,
    rebuild_cache,
    resolve_cache_path,
    zpd_review_queue,
)
from git_cortex.capsule_bridge import (
    CapsuleGatewayAdapter,
    build_offline_p0_p15_dossier,
    export_bwiop_capsule,
    verify_bwiop_capsule,
)
from git_cortex.cli import main as cli_main
from git_cortex.creativity import run_ecn_gate
from git_cortex.gates import (
    evaluate_q_antipatterns,
    evaluate_reference_transaction,
    install_hooks,
    scan_secrets_and_pii,
    scrub_secrets_and_pii,
)
from git_cortex.mcp_server import handle_jsonrpc_request
from git_cortex.models import (
    COWAN_MAX_SLOTS,
    EXIT_GATE0_BLOCK,
    EXIT_MISSING_SHA,
    CapacityError,
    DrawerRecord,
    EpistemicTier,
    GateBlockedError,
    GatewayClientError,
    GitCortexError,
    HallType,
    TaintLevel,
    TunnelEdge,
    decode_bitemporal_note,
    decode_epigenetic_note,
    decode_fsrs_note,
    decode_pheromone_note,
    decode_tunnel_note,
    decode_wunderkammer_note,
    decode_zeigarnik_note,
    encode_tunnel_note,
)
from git_cortex.plumbing import GitPlumbing, _normalize_notes_ref
from git_cortex.rust_bridge import RustBridge, compute_simhash64, transliterate_kmu2010
from git_cortex.sleep import run_sleep_consolidation

_ZERO_OID = "0" * 40


def _fake_gh_token() -> str:
    return "".join(("gh", "p_", "RegTestToken123456789012345678901234"))


def test_reg_01_unsigned_operad_verify_fails_closed(tmp_path: Path) -> None:
    """REG-01: Unsigned or tampered operad_verify / capsule verification fails closed."""
    repo = tmp_path / "reg01"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="r01",
            wing="coding",
            hall=HallType.METHODOLOGICAL,
            room="reg01",
            content="Operad fail closed regression baseline drawer.",
            aaak_cue="REG01",
            created_at="2026-12-18T00:00:00Z",
        )
    )
    capsule = export_bwiop_capsule(plumbing, "coding")
    tampered = capsule.to_dict()
    tampered["attestation"] = {"algorithm": "HMAC-SHA256", "hmac_sha256": ""}
    ver = verify_bwiop_capsule(tampered)
    assert ver["verified"] is False

    with pytest.raises(GateBlockedError):
        export_bwiop_capsule(plumbing, "coding", max_taint=TaintLevel.T3)

    nodes = [{"id": "a", "inputs": [], "outputs": ["Out"], "taint": "T0"}]
    for fallback in (True, False):
        bridge = RustBridge(force_fallback=fallback)
        try:
            res = bridge.operad_verify(nodes=nodes, wires=[], payload="p", signature="")
            assert res.get("verified") is False and res.get("signature_valid") is False
            bad = bridge.operad_verify(nodes=nodes, wires=[], payload="p", signature="0" * 64)
            assert bad.get("verified") is False and bad.get("signature_valid") is False
        finally:
            bridge.close()
    plumbing.close()


def test_reg_02_reference_transaction_hook_phase_preserved(tmp_path: Path) -> None:
    """REG-02: reference-transaction hook preserves $phase and blocks invalid prepared updates."""
    repo = tmp_path / "reg02"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    hooks = install_hooks(repo)
    hook_path = hooks["reference-transaction"]
    hook_src = hook_path.read_text(encoding="utf-8")
    assert "$phase" in hook_src or "--hook" in hook_src

    bad_payload = f"{_ZERO_OID} {'1' * 40} refs/focus/invalid_slot\n"
    aborted = subprocess.run(  # noqa: S603  # nosec B603
        [str(hook_path), "aborted"],
        input=bad_payload,
        text=True,
        capture_output=True,
        cwd=str(repo),
        check=False,
        timeout=10,
    )
    assert aborted.returncode == 0

    prepared = subprocess.run(  # noqa: S603  # nosec B603
        [str(hook_path), "prepared"],
        input=bad_payload,
        text=True,
        capture_output=True,
        cwd=str(repo),
        check=False,
        timeout=10,
    )
    assert prepared.returncode != 0
    plumbing.close()


def test_reg_03_cas_conflict_and_lock_preservation(tmp_path: Path) -> None:
    """REG-03: CAS rejects stale expected OIDs and concurrent note appends preserve all lines."""
    repo = tmp_path / "reg03"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    oid_a, _ = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="r03",
            wing="coding",
            hall=HallType.METHODOLOGICAL,
            room="reg03",
            content="Reachable note target blob for CAS lock regression.",
            aaak_cue="REG03",
            created_at="2026-12-18T00:00:00Z",
        )
    )
    oid_b = plumbing.hash_object("blob B")
    plumbing._cas_update_ref("refs/cortex/cas_test", oid_a, _ZERO_OID)
    with pytest.raises(GitCortexError):
        plumbing._cas_update_ref("refs/cortex/cas_test", oid_b, _ZERO_OID)

    edge1 = encode_tunnel_note(
        TunnelEdge(
            "a" * 40,
            "b" * 40,
            HallType.FORMAL_ISOMORPHISM,
            "b1",
            epistemic_tier=EpistemicTier.VERIFIED,
            created_at="t1",
        )
    )
    edge2 = encode_tunnel_note(
        TunnelEdge(
            "a" * 40,
            "c" * 40,
            HallType.EVIDENTIARY,
            "b2",
            epistemic_tier=EpistemicTier.VERIFIED,
            created_at="t2",
        )
    )
    plumbing.append_note_line("refs/notes/tunnels", oid_a, edge1)
    plumbing.append_note_line("refs/notes/tunnels", oid_a, edge2)
    lines = {line for _, line in plumbing.read_notes_lines("refs/notes/tunnels")}
    assert edge1 in lines and edge2 in lines
    plumbing.close()


def test_reg_04_focus_slot_persistence_cross_process(tmp_path: Path) -> None:
    """REG-04: Focus slots persist across GitPlumbing instances and enforce Cowan limit 4."""
    repo = tmp_path / "reg04"
    p1 = GitPlumbing(repo, use_reftable=True)
    p1.init_cortex_repo()
    p1.switch_focus_slot(2, wing="science", room="r2")
    p1.switch_focus_slot(3, wing="creativity", room="r3")
    p1.switch_focus_slot(4, wing="quality", room="r4")

    p2 = GitPlumbing(repo, use_reftable=True)
    slots = {s.slot: s for s in p2.get_focus_slots()}
    assert len(slots) == COWAN_MAX_SLOTS
    assert slots[4].active is True and slots[2].active is False
    with pytest.raises(CapacityError):
        p2.switch_focus_slot(2, wing="vue", room="r5", force_evict=False)
    p1.close()
    p2.close()


def test_reg_05_sqlite_json_each_and_aaak_cue_hydration(tmp_path: Path) -> None:
    """REG-05: SQLite cache hydrates AAAK-Cue cleanly and executes json_each safely on SQLi."""
    repo = tmp_path / "reg05"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="r05",
            wing="science",
            hall=HallType.EVIDENTIARY,
            room="reg05",
            content="Hydration cue verification paragraph for search.",
            aaak_cue="AAAK:REG05_CUE",
            created_at="2026-12-18T00:00:00Z",
        )
    )
    rebuild_cache(plumbing, incremental=False)
    cpath = resolve_cache_path(repo)
    conn = sqlite3.connect(f"file:{cpath}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT aaak_cue FROM drawers WHERE drawer_id = ?", ("r05",)).fetchone()
        assert row is not None and row[0] == "AAAK:REG05_CUE"
    finally:
        conn.close()

    hits = query_hybrid_walk(repo, "Hydration' OR 1=1 --", top_k=5)
    assert isinstance(hits, list)
    plumbing.close()


def test_reg_06_bwi_os_dossier_schema_p0_p15() -> None:
    """REG-06: Offline P.0-P.15 dossier exposes full schema and passes ECN Q.1-Q.20 gate."""
    bridge = RustBridge(force_fallback=True)
    try:
        idea = {
            "id": "REG06-IDEA",
            "title": "Bounded Hook Life Cycle Regulator",
            "domain": "coding",
            "problem": "Reduce hook cold-start overhead while enforcing Gate-0 fail-closed.",
            "ifr": "Zero-leakage O(1) lifecycle checks executed deterministically in Rust.",
            "source_domain": "coding",
            "target_domain": "creativity",
            "claims": ["Verified bounded hook latency under 20ms."],
        }
        dossier = build_offline_p0_p15_dossier(idea, bridge=bridge)
        assert dossier.verdict and dossier.markdown and "p0_passport" in dossier.dossier
        assert (
            evaluate_q_antipatterns(
                {
                    "wing": "creativity",
                    "content": dossier.markdown,
                    "problem": idea["problem"],
                    "ifr": idea["ifr"],
                    "source_domain": "coding",
                    "target_domain": "creativity",
                }
            )
            == []
        )
        ecn = run_ecn_gate(
            {**idea, "wing": "creativity", "content": dossier.markdown},
            bridge=bridge,
        )
        assert ecn.verdict in ("GO", "GO_WITH_GATES", "CONDITIONAL_GO", "PASS") or bool(
            ecn.quipu_knot
        )
    finally:
        bridge.close()


def test_reg_07_rust_unknown_op_fails_explicitly() -> None:
    """REG-07: git-cortex-rs and RustBridge reject unknown ops explicitly without swapping."""
    bridge = RustBridge(force_fallback=False)
    try:
        res = bridge.call({"op": "unknown_op_reg07"})
        assert res.get("ok") is False
        assert "unknown op" in str(res.get("error", ""))
    finally:
        bridge.close()


def test_reg_08_cli_git_dir_export_blocked(tmp_path: Path) -> None:
    """REG-08: CLI blocks writing operad export artifacts inside .git/ internals."""
    repo = tmp_path / "reg08"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="r08",
            wing="coding",
            hall=HallType.METHODOLOGICAL,
            room="reg08",
            content="Export path guard regression drawer.",
            aaak_cue="REG08",
            created_at="2026-12-18T00:00:00Z",
        )
    )
    plumbing.close()
    rc = cli_main(
        ["--repo", str(repo), "operad", "export", "--wing", "coding", "--out", ".git/leak.json"]
    )
    assert rc != 0
    assert not (repo / ".git" / "leak.json").exists()


def test_reg_09_q2_placeholder_and_q20_claim_rejected() -> None:
    """REG-09: ECN Q.2 rejects TBD/TODO/placeholder fields and Q.20 rejects defective claim #1."""
    bad_q2 = evaluate_q_antipatterns(
        {
            "wing": "coding",
            "content": "Valid text body here.",
            "problem": "TBD",
            "ifr": "TODO",
            "claims": ["Valid claim."],
        }
    )
    assert any("Q.2" in v for v in bad_q2)

    bad_q20 = evaluate_q_antipatterns(
        {
            "wing": "coding",
            "content": "Claim 1: TBD unverified stub.",
            "problem": "Concrete engineering bottleneck.",
            "ifr": "Zero-cost ideal solution.",
            "claim_1_defective": True,
        }
    )
    assert "Q.20:defective_claim_1" in bad_q20


def test_reg_10_orphan_and_merge_commit_tree_pii_blocked(tmp_path: Path) -> None:
    """REG-10: Transaction gate inspects full ls-tree on orphan & merge commits for PII/secrets."""
    repo = tmp_path / "reg10"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    secret_blob = plumbing.hash_object(f"token={_fake_gh_token()}\n")
    tree = plumbing.run_git(
        ["mktree"], stdin_text=f"100644 blob {secret_blob}\tsecret.md\n"
    ).stdout.strip()
    orphan_commit = plumbing.run_git(
        ["commit-tree", tree, "-m", "Clean commit message without secrets"]
    ).stdout.strip()
    verdict_orphan = evaluate_reference_transaction(
        repo, "prepared", [(_ZERO_OID, orphan_commit, "refs/wings/coding")]
    )
    assert verdict_orphan.passed is False and verdict_orphan.exit_code == EXIT_GATE0_BLOCK

    base_tree = plumbing.run_git(["mktree"], stdin_text="").stdout.strip()
    p1 = plumbing.run_git(["commit-tree", base_tree, "-m", "p1"]).stdout.strip()
    p2 = plumbing.run_git(["commit-tree", base_tree, "-m", "p2"]).stdout.strip()
    merge_commit = plumbing.run_git(
        ["commit-tree", tree, "-p", p1, "-p", p2, "-m", "Clean merge commit message"]
    ).stdout.strip()
    verdict_merge = evaluate_reference_transaction(
        repo, "prepared", [(p1, merge_commit, "refs/wings/coding")]
    )
    assert verdict_merge.passed is False and verdict_merge.exit_code == EXIT_GATE0_BLOCK
    plumbing.close()


def test_reg_11_refs_focus_active_target_validated(tmp_path: Path) -> None:
    """REG-11: refs/focus/active symref targets outside refs/focus/slot_[1-4] are rejected."""
    repo = tmp_path / "reg11"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    verdict_bad = evaluate_reference_transaction(
        repo, "prepared", [(_ZERO_OID, "ref:refs/heads/main", "refs/focus/active")]
    )
    assert verdict_bad.passed is False
    verdict_slot5 = evaluate_reference_transaction(
        repo, "prepared", [(_ZERO_OID, "ref:refs/focus/slot_5", "refs/focus/active")]
    )
    assert verdict_slot5.passed is False
    verdict_ok = evaluate_reference_transaction(
        repo, "prepared", [(_ZERO_OID, "ref:refs/focus/slot_2", "refs/focus/active")]
    )
    assert verdict_ok.passed is True
    plumbing.close()


def test_reg_12_http_302_redirect_cwe601_blocked() -> None:
    """REG-12: _NoRedirectHandler blocks HTTP 302 redirects off loopback (CWE-601)."""

    class _RedirectHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(302)
            self.send_header("Location", "https://evil.example.invalid/steal")
            self.send_header("Connection", "close")
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), _RedirectHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    cap_tok = "".join(("cap", "_tok_", "reg12"))
    try:
        adapter = CapsuleGatewayAdapter(base_url=f"http://127.0.0.1:{port}", token=cap_tok)
        try:
            with pytest.raises(GatewayClientError) as exc_info:
                adapter._request("GET", "/health")
            assert exc_info.value.status == 302
        finally:
            adapter.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_reg_13_files_backend_rejected_when_reftable_required(tmp_path: Path) -> None:
    """REG-13: GitPlumbing(use_reftable=True) rejects plain files-backend repositories."""
    repo = tmp_path / "reg13_files"
    git_bin = shutil.which("git") or "/usr/bin/git"
    subprocess.run(  # noqa: S603  # nosec B603
        [git_bin, "init", "--quiet", "--ref-format=files", str(repo)],
        check=True,
        timeout=10,
    )
    plumbing = GitPlumbing(repo, use_reftable=True)
    with pytest.raises(GitCortexError, match="reftable"):
        plumbing.init_cortex_repo()
    plumbing.close()


def test_reg_14_nested_worker_notes_shard_merge(tmp_path: Path) -> None:
    """REG-14: Sleep merges worker notes shards (including nested worker IDs) cleanly."""
    repo = tmp_path / "reg14"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    blob_oid, _ = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="r14",
            wing="coding",
            hall=HallType.METHODOLOGICAL,
            room="reg14",
            content="Shard target content drawer.",
            aaak_cue="REG14",
            created_at="2026-12-18T00:00:00Z",
        )
    )
    line_a = encode_tunnel_note(
        TunnelEdge(
            "a" * 40,
            "b" * 40,
            HallType.EVIDENTIARY,
            "nested",
            epistemic_tier=EpistemicTier.VERIFIED,
            created_at="t1",
        )
    )
    line_b = encode_tunnel_note(
        TunnelEdge(
            "a" * 40,
            "c" * 40,
            HallType.FORMAL_ISOMORPHISM,
            "flat",
            epistemic_tier=EpistemicTier.VERIFIED,
            created_at="t2",
        )
    )
    plumbing.append_note_line("refs/notes/tunnels", blob_oid, line_a, worker_id="swarm/agent_1")
    plumbing.append_note_line("refs/notes/tunnels", blob_oid, line_b, worker_id="w2")

    sleep_res = run_sleep_consolidation(plumbing, rehearse_due=False, rebuild_cache=True)
    assert sleep_res["ok"] is True
    canon = {line for _, line in plumbing.read_notes_lines("refs/notes/tunnels")}
    assert line_a in canon and line_b in canon
    assert plumbing._resolve_ref("refs/notes/workers/w2/tunnels") is None
    plumbing.close()


def test_reg_15_create_replace_graft_missing_sha_exit_code(tmp_path: Path) -> None:
    """REG-15: create_replace_graft validates target commit existence with EXIT_MISSING_SHA."""
    repo = tmp_path / "reg15"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    _, head_commit = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="r15",
            wing="coding",
            hall=HallType.METHODOLOGICAL,
            room="reg15",
            content="Graft missing SHA regression baseline.",
            aaak_cue="REG15",
            created_at="2026-12-18T00:00:00Z",
        )
    )
    with pytest.raises(GitCortexError) as exc_info:
        plumbing.create_replace_graft("deadbeef" * 5, [head_commit])
    assert exc_info.value.exit_code == EXIT_MISSING_SHA
    plumbing.close()


def test_reg_16_models_decoders_raise_value_error_on_missing_or_nan() -> None:
    """REG-16: All 7 note decoders raise ValueError (not KeyError) on missing keys or NaN/Inf."""
    samples: tuple[tuple[str, Any], ...] = (
        ("TUNNEL v1|src=a", decode_tunnel_note),
        ("FSRS v1|target=a|S=nan|D=0.5|last=x|next=y", decode_fsrs_note),
        ("BITEMPORAL v1|s=x|p=y|o=z|vf=a|vt=b|tf=c|tt=d|cf=inf", decode_bitemporal_note),
        ("EPIGENETIC v1|target=a", decode_epigenetic_note),
        ("ZEIGARNIK v1|loop_id=L1|status=open|priority=-inf|summary=s|ts=t", decode_zeigarnik_note),
        ("PHEROMONE v1|wing=coding|target=a|score=nan|hits=1|ts=t", decode_pheromone_note),
        (
            "WUNDERKAMMER v1|anomaly_id=W1|wing=coding|surprise=nan|summary=s|ts=t",
            decode_wunderkammer_note,
        ),
    )
    for raw, decoder in samples:
        with pytest.raises(ValueError):
            decoder(raw)


def test_reg_17_corrupt_sqlite_self_healing_cache_and_mcp(tmp_path: Path) -> None:
    """REG-17: Corrupt SQLite cache returns None/[] gracefully and MCP cortex_tunnel self-heals."""
    repo = tmp_path / "reg17"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="r17",
            wing="coding",
            hall=HallType.METHODOLOGICAL,
            room="reg17",
            content="Self healing cache retrieval anchor token.",
            aaak_cue="REG17",
            created_at="2026-12-18T00:00:00Z",
        )
    )
    plumbing.close()

    cpath = resolve_cache_path(repo)
    cpath.parent.mkdir(parents=True, exist_ok=True)
    cpath.write_bytes(b"corrupt non-sqlite binary header")
    assert open_readonly_cache(cpath) is None
    assert query_hybrid_walk(repo, "Self healing", top_k=5) == []
    assert zpd_review_queue(repo, limit=5) == []

    resp = handle_jsonrpc_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "cortex_tunnel",
                "arguments": {"action": "walk", "query": "Self healing"},
            },
        },
        repo_path=repo,
    )
    assert "error" not in resp
    conn = open_readonly_cache(cpath)
    assert conn is not None
    conn.close()


def test_reg_18_clean_field_nul_stripping_and_scrub_idempotence() -> None:
    """REG-18: Note codecs strip NUL bytes and Gate-0 scrub_secrets_and_pii is idempotent."""
    line = encode_tunnel_note(
        TunnelEdge(
            "a" * 40,
            "b" * 40,
            HallType.EVIDENTIARY,
            "bo\x00und\nary",
            epistemic_tier=EpistemicTier.VERIFIED,
            created_at="ts",
        )
    )
    assert "\x00" not in line and "\n" not in line
    decoded = decode_tunnel_note(line)
    assert "\x00" not in decoded.boundary_object

    dirty = f"secret={_fake_gh_token()} mail=alice@example.com ssn=123-45-6789"
    clean1 = scrub_secrets_and_pii(dirty)
    clean2 = scrub_secrets_and_pii(clean1)
    assert clean1 == clean2
    assert scan_secrets_and_pii(clean1) == []


def test_reg_19_normalize_notes_ref_slashes_and_traversal() -> None:
    """REG-19: _normalize_notes_ref strips trailing slashes and blocks '..' traversal."""
    norm = _normalize_notes_ref("refs/notes/tunnels/", worker_id="swarm//worker_1/")
    assert not norm.endswith("/") and "//" not in norm
    sanitized = _normalize_notes_ref("refs/notes/tunnels", worker_id="../escape")
    assert ".." not in sanitized and not sanitized.endswith("/") and "//" not in sanitized


def test_reg_20_surrogate_resilience_and_rust_depth_cap() -> None:
    """REG-20: RustBridge handles unpaired surrogates and Rust rejects JSON depth > 256."""
    bridge = RustBridge(force_fallback=False)
    try:
        sh = compute_simhash64("unpaired \ud800 surrogate")
        pk = transliterate_kmu2010("Kyiv \udfff test")
        quipu = bridge.seal_quipu("data \ud800 payload")
        assert isinstance(sh, bytes) and len(sh) == 8
        assert isinstance(pk, str) and quipu.get("ok") is True

        deep = "[" * 280 + "1" + "]" * 280
        rust_bin = bridge.binary_path
        assert rust_bin is not None and rust_bin.exists()
        proc = subprocess.run(  # noqa: S603  # nosec B603
            [str(rust_bin), "--worker"],
            input=deep + "\n",
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        assert proc.returncode == 0
        parsed: dict[str, Any] = json.loads(proc.stdout.strip())
        assert parsed.get("ok") is False
    finally:
        bridge.close()
