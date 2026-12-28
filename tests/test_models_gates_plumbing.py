"""Unit and integration tests for models, rust_bridge, gates, and plumbing."""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess  # noqa: S404  # nosec B404
import time
from pathlib import Path
from typing import Any

import pytest

from git_cortex.gates import (
    check_barbell_budget,
    check_plumbing_smt,
    detect_palace_ghosting,
    evaluate_q_antipatterns,
    evaluate_reference_transaction,
    evaluate_remember_gate,
    scan_secrets_and_pii,
    validate_conceptual_transfer,
    validate_single_line_note,
    validate_tinbergen_trailers,
)
from git_cortex.models import (
    EXIT_FILTER_OR_CAUSAL_BLOCK,
    EXIT_GATE0_BLOCK,
    EXIT_GHOSTING_COOLDOWN,
    EXIT_OK,
    EXIT_WIP_LIMIT,
    AttractorSpec,
    BatchDiamondResult,
    BitemporalTriple,
    CapacityError,
    CaptainLogEntry,
    DrawerRecord,
    EpigeneticMark,
    EpigeneticState,
    EpistemicTier,
    FSRSState,
    GitCortexError,
    HallType,
    IdeaDiamondResult,
    MveSuiteReport,
    OperadCapsule,
    TaintLevel,
    TunnelEdge,
    WunderkammerAnomaly,
    ZeigarnikLoop,
    ZeigarnikStatus,
    decode_bitemporal_note,
    decode_epigenetic_note,
    decode_fsrs_note,
    decode_pheromone_note,
    decode_tunnel_note,
    decode_wunderkammer_note,
    decode_zeigarnik_note,
    encode_bitemporal_note,
    encode_epigenetic_note,
    encode_fsrs_note,
    encode_pheromone_note,
    encode_tunnel_note,
    encode_wunderkammer_note,
    encode_zeigarnik_note,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import (
    RustBridge,
    compute_simhash64,
    extract_concept_anchors,
    transliterate_kmu2010,
)


def test_note_codecs_roundtrip_and_single_line_safety() -> None:
    edge = TunnelEdge(
        src_sha="a" * 40,
        dst_sha="b" * 40,
        hall=HallType.FORMAL_ISOMORPHISM,
        boundary_object="merkletree_engram",
        weight=0.92,
        direction="bi",
        epistemic_tier=EpistemicTier.VERIFIED,
        pheromone=2.25,
        created_at="2026-12-18T00:00:00Z",
    )
    t_line = encode_tunnel_note(edge)
    assert "\n" not in t_line
    assert validate_single_line_note(t_line) == []
    t_dec = decode_tunnel_note(t_line)
    assert t_dec.src_sha == edge.src_sha
    assert t_dec.dst_sha == edge.dst_sha
    assert t_dec.hall == edge.hall
    assert t_dec.boundary_object == edge.boundary_object
    assert t_dec.pheromone == pytest.approx(2.25)

    fsrs = FSRSState(
        sha="c" * 40,
        difficulty=4.2,
        stability=12.5,
        reps=3,
        lapses=1,
        last_review="2026-12-17",
    )
    f_line = encode_fsrs_note(fsrs)
    assert validate_single_line_note(f_line) == []
    assert decode_fsrs_note(f_line) == fsrs

    bt = BitemporalTriple(
        subject="slot_1",
        predicate="tracks",
        obj="science",
        valid_from="2026-12-01T00:00:00Z",
        valid_to=None,
        superseded_by=None,
        tx_at="2026-12-18T00:00:00Z",
    )
    b_line = encode_bitemporal_note(bt)
    assert validate_single_line_note(b_line) == []
    assert decode_bitemporal_note(b_line, note_sha="deadbeef") == BitemporalTriple(
        subject="slot_1",
        predicate="tracks",
        obj="science",
        valid_from="2026-12-01T00:00:00Z",
        valid_to=None,
        superseded_by=None,
        tx_at="2026-12-18T00:00:00Z",
        note_sha="deadbeef",
    )

    epi = EpigeneticMark(
        sha="d" * 40, state=EpigeneticState.ACETYLATED, slot_tag="slot_1", weight=1.5
    )
    assert decode_epigenetic_note(encode_epigenetic_note(epi)) == epi

    zeig = ZeigarnikLoop(sha="e" * 40, status=ZeigarnikStatus.OPEN, tension=0.75, schema_mismatch=3)
    assert decode_zeigarnik_note(encode_zeigarnik_note(zeig)) == zeig

    p_line = encode_pheromone_note("a" * 40, "b" * 40, 1.45, 7, "2026-12-18T00:00:00Z")
    assert validate_single_line_note(p_line) == []
    assert decode_pheromone_note(p_line) == ("a" * 40, "b" * 40, 1.45, 7, "2026-12-18T00:00:00Z")

    anom = WunderkammerAnomaly(
        sha="f" * 40,
        paradigm="P1",
        weight=0.65,
        status="open",
        domain="science",
        summary="Unexpected drift across wings",
        created_at="2026-12-18T00:00:00Z",
    )
    w_line = encode_wunderkammer_note(anom)
    assert validate_single_line_note(w_line) == []
    assert decode_wunderkammer_note(w_line) == anom

    assert validate_single_line_note('{"bad":\n"json"}') != []
    with pytest.raises(ValueError):
        decode_tunnel_note("T:bad\nline|x")


def test_capsule_response_and_capsule_models() -> None:
    idea = IdeaDiamondResult.from_response(
        {
            "dossier": {
                "p0_passport": {"id": "IDEA-1", "title": "Cortex", "domain": "coding"},
                "p12_mcda": {"verdict": "GREEN_LIGHT", "mcda_base": 9.1},
                "p13_roi": {"roi_pct": 450.0},
            },
            "markdown": "# Idea",
            "kernel_metadata": {"quipu_knot": "QKP-12345678-87654321-abcdef12"},
        }
    )
    assert idea.idea_id == "IDEA-1"
    assert idea.mcda_base == pytest.approx(9.1)
    assert idea.quipu_knot.startswith("QKP-")

    live_idea = IdeaDiamondResult.from_response(
        {
            "dossier": {
                "idea_id": "CAP-LIVE",
                "title": "Live Dossier",
                "domain": "science",
                "p4_fire_filters": {"verdict": "PASS"},
                "p5_mcda_sensitivity": {"mcda_base": 9.45},
                "p6_roi_effectuation": {"roi_pct": 880.0},
                "p12_quipu_seal": {"quipu_knot": "QKP-aaaaaaaa-bbbbbbbb-cccccccc"},
            },
            "markdown": "# Live",
            "kernel_metadata": {},
        }
    )
    assert live_idea.verdict == "PASS"
    assert live_idea.mcda_base == pytest.approx(9.45)
    assert live_idea.roi_pct == pytest.approx(880.0)
    assert live_idea.quipu_knot == "QKP-aaaaaaaa-bbbbbbbb-cccccccc"

    batch = BatchDiamondResult.from_response(
        {
            "batch": {
                "batch_id": "B1",
                "count": 1,
                "mean_mcda": 9.1,
                "portfolio_qd_score": 0.88,
                "pass_count": 1,
                "portfolio_ranking": [{"id": "IDEA-1"}],
                "dossiers": [
                    {
                        "idea_id": "IDEA-1",
                        "title": "Cortex",
                        "domain": "coding",
                        "verdict": "GREEN_LIGHT",
                        "mcda_base": 9.1,
                        "roi_pct": 450.0,
                        "quipu_knot": "QKP-12345678-87654321-abcdef12",
                    }
                ],
            }
        }
    )
    assert batch.count == 1
    assert len(batch.dossiers) == 1

    cap = OperadCapsule(
        schema="QUIPU/2.0",
        format="opcap",
        version="49.0.0",
        capsule_id="OPCAP-1",
        domain="science",
        max_taint=TaintLevel.T2,
        nodes=[],
        wires=[],
        metadata={},
        attestation={},
    )
    assert cap.to_dict()["max_taint"] == "T2"
    mve = MveSuiteReport(ok=True, verdict="MVE_PASS", probes={}, omni_epic={}, quipu_seal={})
    assert mve.to_dict()["verdict"] == "MVE_PASS"


def test_rust_and_python_bridge_parity_and_bilingual_recall() -> None:
    assert transliterate_kmu2010("гіпокампальне барування") == "hipokampalne baruvannia"
    anchors_uk = extract_concept_anchors("гіпокампальне барування")
    anchors_en = extract_concept_anchors("hippocampal barcoding")
    assert set(anchors_uk) & set(anchors_en)
    assert len(compute_simhash64("hippocampal barcoding")) == 8

    docs = [
        {"id": "d1", "text": "hippocampal barcoding episodic engram memory"},
        {"id": "d2", "text": "financial ledger quarterly taxes"},
    ]
    with RustBridge() as rs, RustBridge(force_fallback=True) as py:
        assert rs.using_rust is True
        assert py.using_rust is False
        assert rs.ping()["ok"] is True
        assert py.ping()["ok"] is True

        r_hr = rs.hybrid_recall("гіпокампальне барування", docs, top_k=5)
        p_hr = py.hybrid_recall("гіпокампальне барування", docs, top_k=5)
        assert r_hr["results"][0]["id"] == "d1"
        assert p_hr["results"][0]["id"] == "d1"
        assert r_hr["results"][0]["anchor_overlap"] == pytest.approx(
            p_hr["results"][0]["anchor_overlap"]
        )

        r_sae = rs.sae_steer(
            "transthalamic context switch", profile="anti_consensus", sparsity_k=7, strength=1.35
        )
        p_sae = py.sae_steer(
            "transthalamic context switch", profile="anti_consensus", sparsity_k=7, strength=1.35
        )
        assert r_sae["top_indices"] == p_sae["top_indices"]
        assert r_sae["steering_norm"] == pytest.approx(p_sae["steering_norm"], rel=1e-5)

        nodes: list[dict[str, Any]] = [
            {"id": "GraftHyp", "value": 0.0},
            {"id": "CrossWingRecall", "bias": 0.1, "parents": [{"id": "GraftHyp", "weight": 0.65}]},
            {"id": "PalaceUtility", "parents": [{"id": "CrossWingRecall", "weight": 1.0}]},
        ]
        r_cd = rs.causal_do(nodes, {"node": "GraftHyp", "value": 1.0}, target="PalaceUtility")
        p_cd = py.causal_do(nodes, {"node": "GraftHyp", "value": 1.0}, target="PalaceUtility")
        assert r_cd["ace"] == pytest.approx(p_cd["ace"])
        assert r_cd["counterfactual_harm"] == p_cd["counterfactual_harm"] is False

        cyc_nodes = [
            {"id": "a", "inputs": ["X"], "outputs": ["X"], "taint": "T0"},
            {"id": "b", "inputs": ["X"], "outputs": ["X"], "taint": "T0"},
        ]
        cyc_wires = [
            {"from_node": "a", "from_port": 0, "to_node": "b", "to_port": 0},
            {"from_node": "b", "from_port": 0, "to_node": "a", "to_port": 0},
        ]
        assert rs.operad_verify(cyc_nodes, cyc_wires)["wiring_valid"] is False
        assert py.operad_verify(cyc_nodes, cyc_wires)["wiring_valid"] is False

        t3_nodes = [{"id": "a", "inputs": [], "outputs": ["X"], "taint": "T3"}]
        assert rs.operad_verify(t3_nodes, [], max_taint="T2")["taint_valid"] is False
        assert py.operad_verify(t3_nodes, [], max_taint="T2")["taint_valid"] is False

        ok_nodes = [{"id": "a", "inputs": [], "outputs": ["X"], "taint": "T0"}]
        sig_key = "test-sign-key"
        sig_msg = "nodes:[a];wires:[]"
        sig_hex = str(rs.seal_quipu(sig_msg, secret=sig_key)["hmac_sha256"])
        assert sig_hex == str(py.seal_quipu(sig_msg, secret=sig_key)["hmac_sha256"])
        r_sig = rs.operad_verify(ok_nodes, [], payload=sig_msg, secret=sig_key, signature=sig_hex)
        p_sig = py.operad_verify(ok_nodes, [], payload=sig_msg, secret=sig_key, signature=sig_hex)
        assert r_sig["verified"] is True and p_sig["verified"] is True

        fsrs_res = rs.fsrs_batch([{"sha": "a1", "elapsed_days": 1.0, "stability": 1.0, "grade": 3}])
        assert fsrs_res["results"][0]["stability"] > 1.0
        ppr_res = rs.ppr_walk(["s1"], [{"src": "s1", "dst": "s2", "weight": 0.9, "pheromone": 1.2}])
        assert ppr_res["scores"]["s2"] > 0.0


def test_operad_verify_fail_closed_unsigned_and_invalid_signature() -> None:
    ok_nodes = [{"id": "a", "inputs": [], "outputs": ["X"], "taint": "T0"}]
    with RustBridge() as rs, RustBridge(force_fallback=True) as py:
        r_unsig = rs.operad_verify(ok_nodes, [], signature="")
        p_unsig = py.operad_verify(ok_nodes, [], signature="")
        assert r_unsig["verified"] is False
        assert r_unsig["signature_valid"] is False
        assert p_unsig["verified"] is False
        assert p_unsig["signature_valid"] is False
        assert not r_unsig.get("hmac_sha256")
        assert not p_unsig.get("hmac_sha256")
        assert rs.operad_verify(ok_nodes, [], signature="bad-sig")["verified"] is False
        assert py.operad_verify(ok_nodes, [], signature="bad-sig")["verified"] is False


def test_gates_pii_tinbergen_barbell_smt_and_q() -> None:
    assert scan_secrets_and_pii("safe engram content") == []
    sample_sk = "".join(("sk-", "abcdefghijklmnopqrstuvwxyz123456"))
    sample_bot = "@".join(("admin", "service_bot"))
    assert scan_secrets_and_pii(f"token {sample_sk}") != []
    assert scan_secrets_and_pii(f"{sample_bot} leaked") != []

    assert validate_tinbergen_trailers({"Mechanism": "m", "Ontogeny": "o", "Function": "f"}) != []
    assert (
        validate_tinbergen_trailers(
            {"Mechanism": "m", "Ontogeny": "o", "Function": "f", "Phylogeny": "p"},
            required=True,
        )
        == []
    )
    assert validate_conceptual_transfer("why", "how", wing="research") == []
    assert validate_conceptual_transfer("", "", wing="invalid_wing") != []

    assert check_barbell_budget(100, 10).passed is True
    v_barbell = check_barbell_budget(100, 11)
    assert v_barbell.passed is False
    assert v_barbell.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK

    with RustBridge() as bridge:
        sat = check_plumbing_smt(
            bridge,
            core_split_index=False,
            sparse_index=True,
            active_focus_slots=3,
            swarm_multi_writer=True,
            reftable_or_flock=True,
            unverified_out_degree=5,
            valid_from_epoch=10.0,
            valid_to_epoch=20.0,
        )
        assert sat.passed is True

        unsat_mutex = check_plumbing_smt(
            bridge,
            core_split_index=True,
            sparse_index=True,
            active_focus_slots=2,
            swarm_multi_writer=False,
            reftable_or_flock=True,
        )
        assert unsat_mutex.passed is False
        assert unsat_mutex.smt_status == "UNSAT"
        assert "git_split_sparse_mutex" in unsat_mutex.conflict_core

        unsat_window = check_plumbing_smt(
            bridge,
            core_split_index=False,
            sparse_index=False,
            active_focus_slots=2,
            swarm_multi_writer=False,
            reftable_or_flock=True,
            valid_from_epoch=100.0,
            valid_to_epoch=50.0,
        )
        assert unsat_window.passed is False

    assert evaluate_q_antipatterns({"content": "TODO"}) != []
    assert evaluate_q_antipatterns({"problem": "TODO fix later in v0.2"}) != []
    assert evaluate_q_antipatterns({"ifr": "TBD design placeholder"}) != []
    assert evaluate_q_antipatterns({"causal_claim": "x->y", "causal_do_passed": False}) != []


def test_plumbing_lifecycle_hooks_ghosting_and_cowan(tmp_path: Path) -> None:
    repo = tmp_path / "cortex_repo"
    plumbing = GitPlumbing(repo, use_reftable=True)
    init_info = plumbing.init_cortex_repo()
    assert init_info["ok"] is True
    assert Path(init_info["hooks"]["reference-transaction"]).exists()

    drawer = DrawerRecord(
        drawer_id="drw-001",
        wing="research",
        hall=HallType.EVIDENTIARY,
        room="hippocampus",
        content="Verbatim hippocampal barcoding payload with UTF-8 Київ.",
        aaak_cue="HIPPO|BARCODE|UTF8",
        why_link="Links SWR barcoding to Merkle pointers",
        transfer_question="Does git cat-file --batch preserve byte equality?",
        trailers={
            "Mechanism": "Git blob + tree",
            "Ontogeny": "EARS-01",
            "Function": "Lossless recall",
            "Phylogeny": "Merkle DAG",
        },
    )
    assert evaluate_remember_gate(repo, drawer, require_tinbergen=True).passed is True

    fake_aws = "".join(("AKIA", "IOSFODNN7EXAMPLE1"))
    pii_drawer = DrawerRecord(
        drawer_id="drw-pii",
        wing="research",
        hall=HallType.EVIDENTIARY,
        room="hippocampus",
        content=f"Leaked key {fake_aws}",
    )
    gate_pii = evaluate_remember_gate(repo, pii_drawer)
    assert gate_pii.passed is False
    assert gate_pii.exit_code == EXIT_GATE0_BLOCK

    blob_sha, commit_sha = plumbing.commit_drawer(drawer)
    assert plumbing.cat_file_batch([blob_sha])[blob_sha].decode("utf-8") == drawer.content
    index_raw = plumbing.run_git(["show", "refs/wings/research:INDEX.aaak"]).stdout
    assert blob_sha in index_raw
    assert "Verbatim hippocampal" not in index_raw

    pre_tip = plumbing.run_git(["rev-parse", "refs/wings/research"]).stdout.strip()
    note_line_1 = encode_tunnel_note(
        TunnelEdge(
            src_sha=commit_sha,
            dst_sha="1" * 40,
            hall=HallType.METHODOLOGICAL,
            boundary_object="plumbing_bridge",
        )
    )
    note_line_2 = encode_tunnel_note(
        TunnelEdge(
            src_sha=commit_sha,
            dst_sha="2" * 40,
            hall=HallType.EVIDENTIARY,
            boundary_object="swarm_shard",
        )
    )
    plumbing.append_note_line("refs/notes/tunnels", commit_sha, note_line_1)
    plumbing.append_note_line("refs/notes/tunnels", commit_sha, note_line_2, worker_id="w1")
    assert plumbing.merge_worker_notes("refs/notes/tunnels", "refs/notes/workers/w1/tunnels")
    assert len(plumbing.read_notes_lines("refs/notes/tunnels")) == 2
    assert plumbing.run_git(["rev-parse", "refs/wings/research"]).stdout.strip() == pre_tip

    for idx, wing in enumerate(("research", "codebase", "architecture", "operations"), start=1):
        st = plumbing.switch_focus_slot(idx, wing=wing, room="main", force_evict=True)
        assert st.slot == idx and st.active is True
    with pytest.raises(CapacityError) as exc_info:
        plumbing.switch_focus_slot(5, wing="security", room="qms")
    assert exc_info.value.exit_code == EXIT_WIP_LIMIT

    latencies_ms = []
    for i in range(20):
        t0 = time.perf_counter()
        plumbing.switch_focus_slot((i % 4) + 1)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
    assert min(latencies_ms) < 25.0
    assert [p.name for p in repo.iterdir() if p.name != ".git"] == []


def test_hook_security_ghosting_multifile_and_cross_process_invalidation(tmp_path: Path) -> None:
    ws_root = tmp_path / "workspace_seed"
    ws_root.mkdir()
    (ws_root / "TUNNELS.yaml").write_text("- from: science\n  to: coding\n", encoding="utf-8")
    exp_db = ws_root / "experiences.db"
    conn = sqlite3.connect(str(exp_db))
    conn.execute("CREATE TABLE experiences (id INTEGER PRIMARY KEY, lesson TEXT)")
    conn.execute("INSERT INTO experiences(lesson) VALUES ('Always verify ref CAS')")
    conn.commit()
    conn.close()

    repo = tmp_path / "cortex_hardened"
    plumbing = GitPlumbing(repo, use_reftable=True)
    init_info = plumbing.init_cortex_repo(seed_workspace_path=ws_root)
    assert init_info["seed_import"]["imported_tunnels"] >= 1
    assert init_info["seed_import"]["imported_experiences"] == 1
    assert init_info["seeded_wings"] >= 8
    assert plumbing.run_git(["config", "--get", "index.sparse"]).stdout.strip() == "true"
    assert "cortex_cache.sqlite3" in (plumbing.git_dir / "info" / "exclude").read_text("utf-8")

    # Multi-file palace tree + EMPTY_ROOM_RESET ghosting check (P0-4)
    b_a = plumbing.hash_object("aaa unrelated manifest file", write=True)
    b_b = plumbing.hash_object("temporary context route payload", write=True)
    t_multi = plumbing.run_git(
        ["mktree"],
        stdin_text=f"100644 blob {b_a}\taaa.txt\n100644 blob {b_b}\tzzz_route.txt\n",
    ).stdout.strip()
    c_multi = plumbing.run_git(["commit-tree", t_multi], stdin_text="multi\n").stdout.strip()
    empty_t = plumbing.run_git(["mktree"], stdin_text="").stdout.strip()
    c_reset = plumbing.run_git(
        ["commit-tree", empty_t, "-p", c_multi], stdin_text="EMPTY_ROOM_RESET\n"
    ).stdout.strip()
    plumbing.run_git(["update-ref", "refs/palaces/temp/route-multi", c_reset])
    ghost_v = detect_palace_ghosting(repo, "route-multi", "temporary context route payload")
    assert ghost_v.passed is False and ghost_v.exit_code == EXIT_GHOSTING_COOLDOWN

    # Hooks block slot_0, slot_10, slot_abc, and autobiography PII (P0-4)
    for bad_slot_ref in ("refs/focus/slot_0", "refs/focus/slot_10", "refs/focus/slot_abc"):
        assert plumbing.run_git(["update-ref", bad_slot_ref, c_multi], check=False).returncode != 0

    _, commit_sha = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="d_ok",
            wing="research",
            hall=HallType.EVIDENTIARY,
            room="r1",
            content="Clean verified baseline",
        )
    )
    bad_tok = "".join(("sk-", "abcdefghijklmnopqrstuvwxyz999999"))
    bad_blob = plumbing.hash_object(bad_tok, write=True)
    bad_tree = plumbing.run_git(
        ["mktree"], stdin_text=f"100644 blob {bad_blob}\tbad.md\n"
    ).stdout.strip()
    bad_commit = plumbing.run_git(
        ["commit-tree", bad_tree, "-p", commit_sha], stdin_text="bad\n"
    ).stdout.strip()
    assert (
        plumbing.run_git(
            ["update-ref", "refs/wings/research", bad_commit, commit_sha], check=False
        ).returncode
        != 0
    )
    assert (
        plumbing.run_git(
            ["update-ref", "refs/autobiography/ep-01", bad_commit], check=False
        ).returncode
        != 0
    )

    dangling_tx = evaluate_reference_transaction(
        repo,
        "prepared",
        [(commit_sha, bad_commit, "refs/wings/research")],
    )
    assert dangling_tx.passed is False and dangling_tx.exit_code == EXIT_GATE0_BLOCK

    # Cross-process _slot_meta_cache invalidation (P2-3)
    plumbing.switch_focus_slot(1, wing="research", room="r1")
    plumbing2 = GitPlumbing(repo, use_reftable=True)
    plumbing2.switch_focus_slot(1, wing="codebase", room="external_room", force_evict=True)
    res_from_1 = plumbing.switch_focus_slot(1)
    assert res_from_1.wing == "codebase"
    assert res_from_1.room == "external_room"


def test_plumbing_graft_attractors_logbook_and_octopus(tmp_path: Path) -> None:
    repo = tmp_path / "cortex_grafts"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    _, commit_sha = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="drw-001",
            wing="research",
            hall=HallType.EVIDENTIARY,
            room="hippocampus",
            content="Primary wing commit for graft",
        )
    )
    _, c2 = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="drw-002",
            wing="codebase",
            hall=HallType.METHODOLOGICAL,
            room="git",
            content="Second wing commit for graft",
        )
    )
    orig_log = plumbing.log_no_replace("refs/wings/research")
    plumbing.create_replace_graft(commit_sha, [c2])
    assert plumbing.log_no_replace("refs/wings/research") == orig_log

    for i in range(12):
        plumbing.pin_attractor(
            AttractorSpec(
                attractor_id=f"p_{i + 1:02d}",
                title=f"Problem {i + 1}",
                query_text="hippocampal memory",
            )
        )
    assert len(plumbing.list_attractors()) == 12
    with pytest.raises(CapacityError):
        plumbing.pin_attractor(AttractorSpec(attractor_id="p_13", title="Overflow", query_text="x"))

    log_oid = plumbing.append_captains_log(
        CaptainLogEntry(
            epoch_id="epoch_01",
            locus_index=5,
            drift_hops=2,
            token_reserve_pct=82.0,
            summary="Quintus fix verified",
            wing_tip_sha=commit_sha,
            quintus_verified=True,
        )
    )
    assert len(log_oid) >= 40
    with plumbing.maintenance_flock():
        assert "count" in plumbing.count_objects()

    synth_tree = plumbing.run_git(["rev-parse", f"{commit_sha}^{{tree}}"]).stdout.strip()
    synth_oid = plumbing.commit_octopus_synthesis(
        "synthesis", synth_tree, [commit_sha, c2], "bisociation", trailers={"Mode": "octopus"}
    )
    assert json.dumps({"ok": True, "synth": synth_oid})
    assert EXIT_OK == 0


def test_barbell_budget_boundaries_and_negative_inputs() -> None:
    cases: list[tuple[int, int, bool, list[str]]] = [
        (-1, 0, False, ["BARBELL_NEGATIVE_COUNT"]),
        (10, -1, False, ["BARBELL_NEGATIVE_COUNT"]),
        (-1, -2, False, ["BARBELL_NEGATIVE_COUNT"]),
        (0, 0, True, []),
        (0, 1, False, ["BARBELL_RATIO_EXCEEDED:1/0=1.000>0.10"]),
        (10, 0, True, []),
        (10, 1, True, []),
        (9, 1, False, ["BARBELL_RATIO_EXCEEDED:1/9=0.111>0.10"]),
        (10, 2, False, ["BARBELL_RATIO_EXCEEDED:2/10=0.200>0.10"]),
        (200, 10, True, []),
        (200, 11, False, ["BARBELL_WIP_EXCEEDED:11>10"]),
        (
            -1,
            11,
            False,
            [
                "BARBELL_NEGATIVE_COUNT",
                "BARBELL_WIP_EXCEEDED:11>10",
                "BARBELL_RATIO_EXCEEDED:11/-1=11.000>0.10",
            ],
        ),
    ]
    for core, spec, ok, reasons in cases:
        verdict = check_barbell_budget(core, spec)
        assert verdict.passed is ok, f"({core}, {spec}) -> {verdict}"
        assert verdict.exit_code == (EXIT_OK if ok else EXIT_FILTER_OR_CAUSAL_BLOCK)
        assert verdict.reasons == reasons

    assert check_barbell_budget(8, 2, max_ratio=0.25, max_wip=3).passed is True
    r_fail = check_barbell_budget(8, 3, max_ratio=0.25, max_wip=3)
    assert not r_fail.passed and r_fail.reasons == ["BARBELL_RATIO_EXCEEDED:3/8=0.375>0.25"]
    w_fail = check_barbell_budget(16, 4, max_ratio=0.25, max_wip=3)
    assert not w_fail.passed and w_fail.reasons == ["BARBELL_WIP_EXCEEDED:4>3"]
    assert check_barbell_budget(1, 1, max_ratio=1.0).passed is True
    assert check_barbell_budget(0, 1, max_ratio=1.0).passed is False
    assert check_barbell_budget(10**12, 1, max_ratio=0.0).passed is True


def test_inprocess_evaluate_reference_transaction_cowan_and_notes(tmp_path: Path) -> None:
    repo = tmp_path / "tx_eval"
    plumbing = GitPlumbing(repo)
    plumbing.init_cortex_repo()
    wing_sha = plumbing.run_git(["rev-parse", "refs/wings/codebase"]).stdout.strip()
    zero = "0" * 40

    bad_cases = [
        ("refs/focus/slot_0", wing_sha, "COWAN_SLOT_OUT_OF_RANGE:0"),
        ("refs/focus/slot_5", wing_sha, "COWAN_SLOT_OUT_OF_RANGE:5"),
        ("refs/focus/slot_10", wing_sha, "COWAN_SLOT_OUT_OF_RANGE:10"),
        ("refs/focus/slot_abc", wing_sha, "COWAN_SLOT_INVALID_NAME:refs/focus/slot_abc"),
        ("refs/focus/extra", wing_sha, "COWAN_SLOT_INVALID_NAME:refs/focus/extra"),
        ("refs/focus/active", "ref:refs/focus/slot_5", "COWAN_ACTIVE_TARGET_INVALID"),
        ("refs/focus/active", "ref:refs/focus/extra", "COWAN_ACTIVE_TARGET_INVALID"),
    ]
    for ref_name, new_oid, reason_sub in bad_cases:
        res = evaluate_reference_transaction(repo, "prepared", [(zero, new_oid, ref_name)])
        assert res.passed is False
        assert res.exit_code == EXIT_WIP_LIMIT
        assert any(reason_sub in reason for reason in res.reasons)

    swap = evaluate_reference_transaction(
        repo,
        "prepared",
        [(wing_sha, zero, "refs/focus/slot_1"), (zero, wing_sha, "refs/focus/slot_4")],
    )
    assert swap.passed is True
    del_extra = evaluate_reference_transaction(
        repo, "prepared", [(wing_sha, zero, "refs/focus/extra")]
    )
    assert del_extra.passed is True

    bad_notes = evaluate_reference_transaction(
        repo, "prepared", [(zero, "f" * 40, "refs/notes/tunnels")]
    )
    assert bad_notes.passed is False
    assert any("NOTES_TREE_UNREADABLE" in r for r in bad_notes.reasons)

    for legacy_slot in ("refs/focus/slot_2", "refs/focus/slot_9"):
        plumbing.run_git(["-c", "core.hooksPath=/dev/null", "update-ref", legacy_slot, wing_sha])
    over_slots = evaluate_reference_transaction(
        repo,
        "prepared",
        [(zero, wing_sha, "refs/focus/slot_3"), (zero, wing_sha, "refs/focus/slot_4")],
    )
    assert over_slots.passed is False and over_slots.exit_code == EXIT_WIP_LIMIT

    plumbing.run_git(
        ["-c", "core.hooksPath=/dev/null", "update-ref", "refs/focus/slot_3", wing_sha]
    )
    rebalance = evaluate_reference_transaction(
        repo,
        "prepared",
        [(wing_sha, zero, "refs/focus/slot_9"), (zero, wing_sha, "refs/focus/slot_4")],
    )
    assert rebalance.passed is True


def test_git_hooks_block_merge_orphan_multiref_smt_and_worktree(tmp_path: Path) -> None:
    repo = tmp_path / "hook_repo"
    plumbing = GitPlumbing(repo)
    plumbing.init_cortex_repo()
    _, c1 = plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="clean_base",
            wing="codebase",
            hall=HallType.EVIDENTIARY,
            room="base",
            content="Clean base commit",
            aaak_cue="BASE:01",
        )
    )
    secret_tok = "gh" + "p_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    bad_blob = plumbing.run_git(
        ["hash-object", "-w", "--stdin"], stdin_text=secret_tok
    ).stdout.strip()
    bad_tree = plumbing.run_git(
        ["mktree"], stdin_text=f"100644 blob {bad_blob}\tleak.md\n"
    ).stdout.strip()
    merge_oid = plumbing.run_git(
        ["commit-tree", bad_tree, "-p", c1, "-p", c1, "-m", "merge pii"]
    ).stdout.strip()
    orphan_oid = plumbing.run_git(["commit-tree", bad_tree, "-m", "orphan pii"]).stdout.strip()

    assert plumbing.run_git(
        ["update-ref", "refs/wings/codebase", merge_oid], check=False
    ).returncode
    assert plumbing.run_git(
        ["update-ref", "refs/wings/codebase", orphan_oid], check=False
    ).returncode

    multi_tx = f"update refs/wings/operations {c1}\nupdate refs/wings/codebase {merge_oid}\n"
    assert plumbing.run_git(["update-ref", "--stdin"], stdin_text=multi_tx, check=False).returncode

    plumbing.run_git(["config", "core.splitIndex", "true"])
    assert plumbing.run_git(["update-ref", "refs/focus/slot_1", c1], check=False).returncode != 0
    plumbing.run_git(["config", "core.splitIndex", "false"])

    wt_dir = tmp_path / "linked_wt"
    plumbing.run_git(["worktree", "add", "--detach", str(wt_dir), c1])
    assert (wt_dir / ".git").is_file()
    git_bin = shutil.which("git") or "git"
    wt_proc = subprocess.run(  # noqa: S603  # nosec B603
        [git_bin, "symbolic-ref", "refs/focus/active", "refs/focus/slot_5"],
        cwd=str(wt_dir),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert wt_proc.returncode != 0


def test_init_cortex_repo_rejects_files_backend_when_reftable_requested(tmp_path: Path) -> None:
    files_repo = tmp_path / "files_repo"
    GitPlumbing(files_repo, use_reftable=False).init_cortex_repo()
    with pytest.raises(GitCortexError, match="Expected reftable backend, got 'files'"):
        GitPlumbing(files_repo, use_reftable=True).init_cortex_repo()
