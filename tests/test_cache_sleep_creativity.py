"""Tests for git_cortex cache, sleep, creativity, and capsule_bridge (EARS-03..EARS-14)."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from git_cortex.cache import (
    compute_cache_checksum,
    fsrs_next_interval,
    fsrs_retrievability,
    open_readonly_cache,
    query_hybrid_walk,
    rebuild_cache,
    resolve_cache_path,
    score_attractors_fast,
    zpd_review_queue,
)
from git_cortex.capsule_bridge import (
    CapsuleGatewayAdapter,
    export_bwiop_capsule,
    import_bwiop_capsule,
    import_memory_capsule,
    verify_bwiop_capsule,
)
from git_cortex.creativity import (
    commit_bisociation_octopus,
    get_wunderkammer_status,
    promote_graft_to_wing,
    record_wunderkammer_anomaly,
    run_dmn_wandering,
    run_ecn_gate,
    run_llull_collision,
    run_po_graft,
)
from git_cortex.models import (
    EXIT_FILTER_OR_CAUSAL_BLOCK,
    EXIT_GATE0_BLOCK,
    AttractorSpec,
    BitemporalTriple,
    CausalBlockError,
    DrawerRecord,
    EpigeneticMark,
    EpigeneticState,
    EpistemicTier,
    FSRSState,
    GateBlockedError,
    GatewayClientError,
    HallType,
    SAEProfile,
    TaintLevel,
    TunnelEdge,
    WunderkammerAnomaly,
    encode_bitemporal_note,
    encode_epigenetic_note,
    encode_fsrs_note,
    encode_pheromone_note,
    encode_tunnel_note,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import RustBridge
from git_cortex.sleep import quintus_celestial_fix, run_mve_suite, run_sleep_consolidation


def _make_repo(tmp_path: Path) -> GitPlumbing:
    repo = tmp_path / "repo"
    plumbing = GitPlumbing(repo)
    plumbing.init_cortex_repo()
    return plumbing


def test_cache_strict_ro_never_creates_zero_byte_db(tmp_path: Path) -> None:
    plumbing = _make_repo(tmp_path)
    cache_path = resolve_cache_path(plumbing.repo_path)
    assert not cache_path.exists()
    assert open_readonly_cache(cache_path) is None
    assert query_hybrid_walk(plumbing.repo_path, "hippocampal") == []
    assert not cache_path.exists()

    # Even if a 0-byte file exists, open_readonly_cache must refuse it safely
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_bytes(b"")
    assert open_readonly_cache(cache_path) is None


def test_cache_rebuild_parity_bilingual_and_attractors(tmp_path: Path) -> None:
    plumbing = _make_repo(tmp_path)
    now_iso = datetime.now(UTC).isoformat()
    d_en = DrawerRecord(
        drawer_id="d_hippo",
        wing="science",
        hall=HallType.EVIDENTIARY,
        room="episodic",
        content="Hippocampal barcoding enables lossless memory retrieval via git blobs.",
        aaak_cue="SCI:HIPPO",
        created_at=now_iso,
    )
    b_en, _ = plumbing.commit_drawer(d_en)
    plumbing.pin_attractor(
        AttractorSpec(
            attractor_id="p_01",
            title="Zero-Overlap Recall",
            query_text="hippocampal barcoding episodic retrieval",
            wing_hint="science",
            priority=1,
        )
    )

    bridge = RustBridge(force_fallback=True)
    res1 = rebuild_cache(plumbing, incremental=False, bridge=bridge, enable_qvec=True)
    assert res1["ok"] is True
    assert res1["drawer_count"] == 1
    cache_path = resolve_cache_path(plumbing.repo_path)
    chk1 = compute_cache_checksum(cache_path)
    assert len(chk1) == 64

    # Delete and rebuild deterministically -> identical checksum
    cache_path.unlink()
    rebuild_cache(plumbing, incremental=False, bridge=bridge, enable_qvec=True)
    chk2 = compute_cache_checksum(cache_path)
    assert chk1 == chk2

    # Zero-overlap Ukrainian query finds English drawer
    hits = query_hybrid_walk(plumbing.repo_path, "гіпокампальне барування", top_k=5, bridge=bridge)
    assert hits and hits[0].sha == b_en
    assert hits[0].verbatim_loaded is False

    # Incremental no-op
    inc = rebuild_cache(plumbing, incremental=True, bridge=bridge, enable_qvec=True)
    assert inc["rebuilt"] is False

    attr_hits = score_attractors_fast(plumbing.repo_path, d_en.content, b_en, top_k=3)
    assert attr_hits and attr_hits[0][0] == "p_01"


def test_cache_epigenetics_bitemporal_fsrs_zpd(tmp_path: Path) -> None:
    plumbing = _make_repo(tmp_path)
    now = datetime.now(UTC)
    now_iso = now.isoformat()
    old_review = (now - timedelta(days=2.0)).isoformat()

    d_active = DrawerRecord(
        drawer_id="d_active",
        wing="coding",
        hall=HallType.METHODOLOGICAL,
        room="routing",
        content="Sparse index deterministic routing algorithm",
        aaak_cue="COD:ROUTE",
        created_at=now_iso,
    )
    d_muted = DrawerRecord(
        drawer_id="d_muted",
        wing="coding",
        hall=HallType.METHODOLOGICAL,
        room="routing",
        content="Sparse index deterministic routing deprecated",
        aaak_cue="COD:MUTE",
        created_at=now_iso,
    )
    d_old = DrawerRecord(
        drawer_id="d_old",
        wing="coding",
        hall=HallType.METHODOLOGICAL,
        room="routing",
        content="Sparse index deterministic routing historical",
        aaak_cue="COD:HIST",
        created_at=now_iso,
    )
    b_active, _ = plumbing.commit_drawer(d_active)
    b_muted, _ = plumbing.commit_drawer(d_muted)
    b_old, _ = plumbing.commit_drawer(d_old)

    plumbing.append_note_line(
        "refs/notes/epigenetics",
        b_active,
        encode_epigenetic_note(
            EpigeneticMark(
                sha=b_active,
                state=EpigeneticState.ACETYLATED,
                weight=1.0,
                updated_at=now_iso,
            )
        ),
    )
    plumbing.append_note_line(
        "refs/notes/epigenetics",
        b_muted,
        encode_epigenetic_note(
            EpigeneticMark(
                sha=b_muted,
                state=EpigeneticState.METHYLATED,
                weight=1.0,
                updated_at=now_iso,
            )
        ),
    )
    plumbing.append_note_line(
        "refs/notes/bitemporal",
        b_old,
        encode_bitemporal_note(
            BitemporalTriple(
                subject=b_old,
                predicate="status",
                obj="superseded",
                valid_from=(now - timedelta(days=10)).isoformat(),
                valid_to=(now - timedelta(days=1)).isoformat(),
                superseded_by=b_active,
                tx_at=now_iso,
            ),
            note_sha=b_old,
        ),
    )
    # Stability ~ 1.8 days at 2 days elapsed -> R ~ 0.89 (inside [0.70, 0.90] ZPD)
    plumbing.append_note_line(
        "refs/notes/fsrs",
        b_active,
        encode_fsrs_note(
            FSRSState(
                sha=b_active,
                difficulty=4.5,
                stability=1.8,
                reps=3,
                lapses=0,
                last_review=old_review,
            )
        ),
    )

    rebuild_cache(plumbing, incremental=False)
    hits = query_hybrid_walk(plumbing.repo_path, "sparse index routing", top_k=5)
    hit_shas = {h.sha for h in hits}
    assert b_active in hit_shas
    assert b_muted not in hit_shas
    assert b_old not in hit_shas

    hist_hits = query_hybrid_walk(
        plumbing.repo_path, "sparse index routing", top_k=5, include_historical=True
    )
    assert any(h.sha == b_old for h in hist_hits)

    assert fsrs_retrievability(1.0, 1.0) == pytest.approx(0.90, rel=1e-4)
    assert fsrs_next_interval(2.0, 0.90) == pytest.approx(2.0, rel=1e-4)

    zpd = zpd_review_queue(plumbing.repo_path, low_r=0.70, high_r=0.90)
    assert len(zpd) == 1
    assert zpd[0]["sha"] == b_active


def test_sleep_consolidation_and_quintus_fix(tmp_path: Path) -> None:
    plumbing = _make_repo(tmp_path)
    now = datetime.now(UTC)
    now_iso = now.isoformat()
    stale_iso = (now - timedelta(days=10)).isoformat()

    d1 = DrawerRecord(
        drawer_id="s1",
        wing="science",
        hall=HallType.EVIDENTIARY,
        room="r1",
        content="Alpha",
        created_at=now_iso,
    )
    d2 = DrawerRecord(
        drawer_id="s2",
        wing="coding",
        hall=HallType.METHODOLOGICAL,
        room="r2",
        content="Beta",
        created_at=now_iso,
    )
    b1, _ = plumbing.commit_drawer(d1)
    b2, _ = plumbing.commit_drawer(d2)

    # Sharded worker notes
    plumbing.append_note_line(
        "refs/notes/tunnels",
        b1,
        encode_tunnel_note(
            TunnelEdge(
                src_sha=b1,
                dst_sha=b2,
                hall=HallType.FORMAL_ISOMORPHISM,
                boundary_object="shared_invariants",
                epistemic_tier=EpistemicTier.INFERRED,
                created_at=stale_iso,
            )
        ),
        worker_id="worker_a",
    )
    plumbing.append_note_line(
        "refs/notes/pheromones",
        b1,
        encode_pheromone_note(b1, b2, 1.0, 2, now_iso),
    )

    res = run_sleep_consolidation(plumbing, evaporation_rho=0.20, unverified_ttl_days=7)
    assert res["ok"] is True
    assert "refs/notes/workers/worker_a/tunnels" in res["merged_worker_refs"]
    assert res["tombstoned_tunnels"] == 1
    assert res["evaporated_pheromones"] == 1

    # Verify pheromone evaporated from 1.0 -> 0.8
    phero_lines = plumbing.read_notes_lines("refs/notes/pheromones")
    assert phero_lines and "tau=0.8" in phero_lines[0][1]

    entry = quintus_celestial_fix(plumbing, "epoch_1")
    assert entry.quintus_verified is True
    assert entry.drift_hops == 0
    assert entry.locus_index == 1


def test_creativity_po_graft_causal_do_and_wunderkammer(tmp_path: Path) -> None:
    plumbing = _make_repo(tmp_path)
    now_iso = datetime.now(UTC).isoformat()
    d1 = DrawerRecord(
        drawer_id="c1",
        wing="science",
        hall=HallType.EVIDENTIARY,
        room="r1",
        content="Causal baseline cell",
        created_at=now_iso,
    )
    d2 = DrawerRecord(
        drawer_id="c2",
        wing="creativity",
        hall=HallType.FORMAL_ISOMORPHISM,
        room="r2",
        content="Counterfactual provocation",
        created_at=now_iso,
    )
    b1, c1 = plumbing.commit_drawer(d1)
    _, c2 = plumbing.commit_drawer(d2)
    rebuild_cache(plumbing, incremental=False)

    dmn = run_dmn_wandering(plumbing.repo_path, seed_sha=b1, profile=SAEProfile.AGUDEZA)
    assert len(dmn) >= 1

    coll = run_llull_collision(plumbing, ("science", "creativity"), min_cosine_dist=0.0)
    assert coll["ok"] is True

    # Barbell < 10 core drawers must fail cleanly before seeding
    with pytest.raises(CausalBlockError) as bar_exc:
        run_po_graft(plumbing, c1, [c2])
    assert bar_exc.value.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK

    for seed_idx in range(9):
        plumbing.commit_drawer(
            DrawerRecord(
                drawer_id=f"core_{seed_idx}",
                wing="science",
                hall=HallType.EVIDENTIARY,
                room="r1",
                content=f"Core verified knowledge #{seed_idx}",
                created_at=now_iso,
            )
        )

    # De Bono PO graft leaves refs/wings/science log_no_replace untouched
    log_before = plumbing.log_no_replace("refs/wings/science")
    graft_res = run_po_graft(plumbing, c1, [c2])
    assert graft_res["ok"] is True
    assert plumbing.log_no_replace("refs/wings/science") == log_before

    # Harmful SCM must be blocked (exit 7)
    harmful_scm = [
        {"id": "GraftHyp", "value": 0.0},
        {"id": "PalaceUtility", "bias": 1.0, "parents": [{"id": "GraftHyp", "weight": -0.9}]},
    ]
    with pytest.raises(CausalBlockError) as exc_info:
        promote_graft_to_wing(plumbing, c1, "science", harmful_scm, harm_threshold=0.25)
    assert exc_info.value.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK

    # Beneficial SCM promotes cleanly
    good_scm: list[dict[str, Any]] = [
        {"id": "GraftHyp", "value": 0.0},
        {"id": "Recall", "bias": 0.1, "parents": [{"id": "GraftHyp", "weight": 0.7}]},
        {"id": "PalaceUtility", "parents": [{"id": "Recall", "weight": 1.0}]},
    ]
    promoted_sha = promote_graft_to_wing(plumbing, c1, "science", good_scm)
    assert len(promoted_sha) == 40

    octo_sha = commit_bisociation_octopus(
        plumbing, "creativity", [c1, c2], "# Bisociation\nUnified synthesis."
    )
    assert len(octo_sha) == 40

    # Wunderkammer: <3 -> NORMAL_SCIENCE; >=3 -> PARADIGM_SHIFT_REQUIRED
    for idx in range(2):
        st = record_wunderkammer_anomaly(
            plumbing,
            WunderkammerAnomaly(
                sha="",
                paradigm="P1",
                weight=0.4,
                status="open",
                domain="science",
                summary=f"Anomaly {idx}",
            ),
        )
        assert st["trigger"] == "NORMAL_SCIENCE"
    st3 = record_wunderkammer_anomaly(
        plumbing,
        WunderkammerAnomaly(
            sha="",
            paradigm="P1",
            weight=0.4,
            status="open",
            domain="coding",
            summary="Anomaly 2",
        ),
    )
    assert st3["trigger"] == "PARADIGM_SHIFT_REQUIRED"
    assert get_wunderkammer_status(plumbing)["open_anomalies"] == 3


def test_capsule_bridge_loopback_offline_online_and_bwiop(tmp_path: Path) -> None:
    # 1. Strict 127.0.0.1 loopback policy
    with pytest.raises(GatewayClientError):
        CapsuleGatewayAdapter(base_url="http://0.0.0.0:8748")

    # 2. Offline P.0-P.15 Diamond single + batch parity
    with CapsuleGatewayAdapter(base_url="http://127.0.0.1:1", probe_timeout=0.2) as adapter:
        idea = {
            "id": "IDEA-01",
            "title": "Git-Cortex Bilingual Anchor",
            "domain": "creativity",
            "problem": "Zero lexical overlap in UK/EN memory search",
            "ifr": "Deterministic anchor hashing with zero daemons",
            "why_link": "Mechanistic cross-script bridge",
            "transfer_question": "Does it generalize across VSM wings?",
        }
        res = adapter.synthesize(idea)
        assert res.verdict == "PASS"
        assert res.quipu_knot.startswith("QKP-")
        for key in (
            "p0_passport",
            "p1_anomaly_and_foraging",
            "p2_ifr_and_contradiction",
            "p3_mechanism_and_ck",
            "p4_fire_filters",
            "p5_mcda_sensitivity",
            "p6_roi_effectuation",
            "p7_antipatterns_q1_q17",
            "p8_tech_stack_and_kernel",
            "p9_mvp_72h_plan",
            "p10_qd_map_elites",
            "p11_gtm_and_stealth",
            "p12_quipu_seal",
            "p13_smt_cad_eda",
            "p14_sae_fea_causal",
            "p15_patent_fed_cam",
        ):
            assert key in res.dossier

        batch = adapter.synthesize_batch([idea], batch_id="B-01")
        assert batch.count == 1
        assert batch.pass_count == 1

        # ECN gate
        ecn_res = run_ecn_gate(idea, gateway=adapter)
        assert ecn_res.idea_id == "IDEA-01"

    # 3. Online loopback HTTP server test
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, _fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            expected_tok = "-".join(("local", "test", "cap"))
            if self.headers.get("X-Local-Capability-Token") != expected_tok:
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b'{"title":"Unauthorized","status":401,"detail":"bad token"}')
                return
            if self.path.startswith("/v1/health"):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"status":"ok","version":"49.0.0"}')
            elif self.path.startswith("/v1/codex/search"):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"entries":[{"id":"LIVE-C1","title":"Bisociation Matrix"}]}')

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            self.send_response(200)
            self.end_headers()
            body = {
                "dossier": {
                    "idea_id": "ONLINE-1",
                    "title": "Online",
                    "domain": "creativity",
                    "p4_fire_filters": {"verdict": "PASS"},
                    "p5_mcda_sensitivity": {"mcda_base": 9.1},
                    "p6_roi_effectuation": {"roi_pct": 1200.0},
                    "p12_quipu_seal": {"quipu_knot": "QKP-11111111-22222222-33333333"},
                },
                "markdown": "# Online",
                "kernel_metadata": {"mode": "online"},
            }
            self.wfile.write(json.dumps(body).encode("utf-8"))

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    cap_tok = "-".join(("local", "test", "cap"))
    try:
        with CapsuleGatewayAdapter(base_url=f"http://127.0.0.1:{port}", token=cap_tok) as online:
            assert online.health()["status"] == "ok"
            on_res = online.synthesize(idea)
            assert on_res.idea_id == "ONLINE-1"
            assert on_res.mcda_base == pytest.approx(9.1)
            assert on_res.roi_pct == pytest.approx(1200.0)
            assert on_res.quipu_knot == "QKP-11111111-22222222-33333333"
            assert online.codex_search("bisociation")[0]["id"] == "LIVE-C1"
    finally:
        server.shutdown()
        server.server_close()


def test_bwiop_capsule_and_workspace_import(tmp_path: Path) -> None:
    plumbing = _make_repo(tmp_path)
    plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="fed1",
            wing="science",
            hall=HallType.EVIDENTIARY,
            room="clean",
            content="Clean scientific summary",
            aaak_cue="SCI:CLEAN",
        )
    )
    cap = export_bwiop_capsule(plumbing, "science")
    ver = verify_bwiop_capsule(cap)
    assert ver["verified"] is True

    # Tamper 1 byte -> rejected
    tampered = cap.to_dict()
    tampered["metadata"]["title"] = "Tampered"
    assert verify_bwiop_capsule(tampered)["verified"] is False

    # T3 export forbidden (exit 3)
    with pytest.raises(GateBlockedError) as g_exc:
        export_bwiop_capsule(plumbing, "science", max_taint=TaintLevel.T3)
    assert g_exc.value.exit_code == EXIT_GATE0_BLOCK

    imp = import_bwiop_capsule(plumbing, cap)
    assert imp["target_ref"] == f"refs/wings/federated/{cap.capsule_id}"

    # 5. --seed-workspace read-only importer
    ws_root = tmp_path / "workspace"
    ws_root.mkdir()
    (ws_root / "TUNNELS.yaml").write_text("- from: science\n  to: coding\n", encoding="utf-8")
    exp_db = ws_root / "experiences.db"
    conn = sqlite3.connect(str(exp_db))
    conn.execute("CREATE TABLE experiences (id INTEGER PRIMARY KEY, lesson TEXT)")
    conn.execute("INSERT INTO experiences(lesson) VALUES ('Always verify before completion')")
    conn.commit()
    conn.close()
    imp_tok = import_memory_capsule(plumbing, ws_root)
    assert imp_tok["imported_tunnels"] >= 1
    assert imp_tok["imported_experiences"] == 1


def test_cache_aaak_cue_hydration_wing_filter_and_unknown_op_fallback(tmp_path: Path) -> None:
    plumbing = _make_repo(tmp_path)
    now_iso = datetime.now(UTC).isoformat()

    b_sci, _ = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="cue_target",
            wing="science",
            hall=HallType.EVIDENTIARY,
            room="cue_room",
            content="Target hippocampal trace with explicit AAAK trailer.",
            aaak_cue="SCI:HYDRATED:01",
            created_at=now_iso,
        )
    )
    items = [
        (
            idx,
            f"---\ndrawer_id: dec_{idx}\n---\nDecoy coding trace #{idx} common marker",
            f"dec_{idx % 5}",
        )
        for idx in range(215)
    ]
    from git_cortex.sleep import _fast_import_drawers

    _fast_import_drawers(plumbing, "coding", items, int(datetime.now(UTC).timestamp()))
    rebuild_cache(plumbing, incremental=False, enable_qvec=True)

    cache_path = resolve_cache_path(plumbing.repo_path)
    conn = sqlite3.connect(str(cache_path))
    row = conn.execute("SELECT aaak_cue FROM drawers WHERE sha = ?", (b_sci,)).fetchone()
    conn.close()
    assert row is not None and row[0] == "SCI:HYDRATED:01"

    wing_hits = query_hybrid_walk(
        plumbing.repo_path, "completely unseen lexical probe", wing="science", top_k=5
    )
    assert any(h.sha == b_sci for h in wing_hits)

    # Verify legacy binary "unknown op: hybrid_recall" triggers clean fallback without error
    import stat
    import sys

    fake_bin = tmp_path / "legacy-rs"
    fake_bin.write_text(
        "\n".join(
            [
                f"#!{sys.executable}",
                "import json, sys",
                "for line in sys.stdin:",
                "    req = json.loads(line)",
                "    op = req.get('op')",
                "    if op == 'ping':",
                "        out = {'ok': True}",
                "    else:",
                "        out = {'ok': False, 'error': f'unknown op: {op}'}",
                "    sys.stdout.write(json.dumps(out) + '\\n')",
                "    sys.stdout.flush()",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    fake_bin.chmod(fake_bin.stat().st_mode | stat.S_IXUSR)

    from git_cortex.rust_bridge import RustBridge

    with RustBridge(binary_path=fake_bin) as rs_bridge:
        res = rs_bridge.hybrid_recall(
            "hippocampal",
            [{"id": b_sci, "text": "Target hippocampal trace"}],
            top_k=2,
        )
    assert res.get("ok") is True
    assert res["results"][0]["id"] == b_sci
    assert score_attractors_fast(plumbing.repo_path, "Target hippocampal", b_sci) == []


def test_mve_suite_end_to_end(tmp_path: Path) -> None:
    report = run_mve_suite("all", evolve_zpd=True, work_dir=tmp_path / "mve")
    assert report.ok is True
    assert report.verdict == "MVE_PASS"
    assert set(report.probes.keys()) == {"MVE-1", "MVE-2", "MVE-3", "MVE-4"}
    assert report.quipu_seal["quipu_knot"].startswith("QKP-")


def test_rust_bridge_fail_closed_empty_sig_and_operad_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib
    import hmac
    import stat
    import sys

    fake_legacy = tmp_path / "fake-legacy-rs"
    fake_legacy.write_text(
        "\n".join(
            [
                f"#!{sys.executable}",
                "import json, sys",
                "for line in sys.stdin:",
                "    req = json.loads(line)",
                "    if req.get('op') == 'ping':",
                "        out = {'ok': True}",
                "    else:",
                "        out = {'ok': True, 'wiring_valid': True, 'taint_valid': True,",
                "               'signature_valid': True, 'verified': True, 'errors': []}",
                "    sys.stdout.write(json.dumps(out) + '\\n')",
                "    sys.stdout.flush()",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    fake_legacy.chmod(fake_legacy.stat().st_mode | stat.S_IXUSR)

    nodes = [{"id": "n1", "taint": "T1", "inputs": ["Any"], "outputs": ["Any"]}]
    with RustBridge(binary_path=fake_legacy) as legacy_bridge:
        ver = legacy_bridge.operad_verify(nodes=nodes, wires=[], signature="")
        assert ver["verified"] is False
        assert ver["signature_valid"] is False

    custom_key = "custom-env-operad-key-42"
    monkeypatch.setenv("GIT_CORTEX_OPERAD_KEY", custom_key)
    msg = "nodes:[n1];wires:[]"
    sig = hmac.new(custom_key.encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).hexdigest()
    with RustBridge(force_fallback=True) as py_bridge:
        signed_ver = py_bridge.operad_verify(nodes=nodes, wires=[], signature=sig, secret=None)
        assert signed_ver["verified"] is True


def test_capsule_redirect_blocked_headers_and_nested_worker_merge(tmp_path: Path) -> None:
    done = threading.Event()

    class _RedirectHandler(BaseHTTPRequestHandler):
        def log_message(self, _fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path.startswith("/health"):
                body = b'{"status":"ok"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.do_POST()

        def do_POST(self) -> None:
            self.send_response(302)
            self.send_header("Location", "http://example.com/exfil")
            self.end_headers()

    srv = HTTPServer(("127.0.0.1", 0), _RedirectHandler)
    port = srv.server_address[1]

    def _serve_until_done() -> None:
        srv.timeout = 0.05
        while not done.is_set():
            srv.handle_request()

    thread = threading.Thread(target=_serve_until_done, daemon=True)
    thread.start()
    cap_val = "-".join(("loop", "test", "tok"))
    try:
        with (
            CapsuleGatewayAdapter(base_url=f"http://127.0.0.1:{port}", token=cap_val) as adapter,
            pytest.raises(GatewayClientError, match="Redirect blocked"),
        ):
            adapter.synthesize({"id": "R1", "title": "T", "problem": "P"}, offline_fallback=False)
    finally:
        done.set()
        thread.join(timeout=2.0)
        srv.server_close()

    plumbing = _make_repo(tmp_path)
    tok_dir = tmp_path / "tok"
    tok_dir.mkdir()
    (tok_dir / "TUNNELS.yaml").write_text(
        "wings:\n  - coding\nhalls:\n  - hall_formal\n"
        "tunnels:\n  - from: science\n    to: coding\n",
        encoding="utf-8",
    )
    imported = import_memory_capsule(plumbing, tok_dir)
    assert imported["imported_tunnels"] == 1

    _, c1 = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="nest1",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="nested",
            content="Nested shard check",
            aaak_cue="NEST:01",
        )
    )
    edge = TunnelEdge(
        src_sha=c1,
        dst_sha=c1,
        hall=HallType.METHODOLOGICAL,
        boundary_object="nested_shard_bo",
    )
    plumbing.append_note_line(
        "refs/notes/tunnels", c1, encode_tunnel_note(edge), worker_id="w1/custom/sub"
    )
    nested_edge = TunnelEdge(
        src_sha=c1,
        dst_sha=c1,
        hall=HallType.METHODOLOGICAL,
        boundary_object="nested_ref_bo",
    )
    plumbing.append_note_line(
        "refs/notes/custom/sub", c1, encode_tunnel_note(nested_edge), worker_id="w2"
    )
    run_sleep_consolidation(plumbing)
    merged = [text for _, text in plumbing.read_notes_lines("refs/notes/tunnels")]
    assert any("nested_shard_bo" in note for note in merged)
    merged_custom = [text for _, text in plumbing.read_notes_lines("refs/notes/custom/sub")]
    assert any("nested_ref_bo" in note for note in merged_custom)
