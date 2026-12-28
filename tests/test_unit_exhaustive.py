"""Modality 1: Exhaustive boundary, edge, and error-path unit tests across all 11 modules."""

from __future__ import annotations

import fcntl
import io
import json
import os
import shutil
import sqlite3
import subprocess  # noqa: S404
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

import git_cortex
from git_cortex import (
    cache,
    capsule_bridge,
    cli,
    creativity,
    gates,
    mcp_server,
    models,
    plumbing,
    rust_bridge,
    sleep,
)
from git_cortex.models import (
    EXIT_FILTER_OR_CAUSAL_BLOCK,
    EXIT_GATE0_BLOCK,
    EXIT_GHOSTING_COOLDOWN,
    EXIT_INVALID_ARGS,
    EXIT_MISSING_SHA,
    EXIT_OK,
    EXIT_WIP_LIMIT,
    AttractorSpec,
    BatchDiamondResult,
    BitemporalTriple,
    BrainstormMode,
    CapacityError,
    CaptainLogEntry,
    CausalBlockError,
    DrawerRecord,
    EpigeneticMark,
    EpigeneticState,
    EpistemicTier,
    FocusSlotState,
    FSRSState,
    GateBlockedError,
    GateVerdict,
    GatewayClientError,
    GitCortexError,
    HallType,
    IdeaDiamondResult,
    MveSuiteReport,
    OperadCapsule,
    SAEProfile,
    SearchHit,
    TaintLevel,
    TunnelEdge,
    WunderkammerAnomaly,
    ZeigarnikLoop,
    ZeigarnikStatus,
)


def _synth_secret(prefix: str, tail: str) -> str:
    return "".join((prefix, tail))


def test_package_init_exports_and_model_errors() -> None:
    assert isinstance(git_cortex.__version__, str) and git_cortex.__version__
    for symbol in git_cortex.__all__:
        assert hasattr(git_cortex, symbol)

    err = GitCortexError("bad", exit_code=EXIT_INVALID_ARGS)
    assert err.exit_code == EXIT_INVALID_ARGS
    assert GateBlockedError("pii").exit_code == EXIT_GATE0_BLOCK
    assert CapacityError("full").exit_code == EXIT_WIP_LIMIT
    assert CausalBlockError("harm").exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK
    gw_err = GatewayClientError(422, "invalid", {"detail": "x"})
    assert gw_err.status == 422 and gw_err.problem == {"detail": "x"}

    raw = "alpha\x00beta\r\ngamma|delta  "
    cleaned = models._clean_field(raw)
    assert "\x00" not in cleaned and "\n" not in cleaned and "|" not in cleaned
    assert models._clean_field(cleaned) == cleaned

    bad_cases: list[tuple[Callable[[str], Any], str]] = [
        (models.decode_tunnel_note, ""),
        (models.decode_tunnel_note, "X:bad|a=1"),
        (models.decode_tunnel_note, "T:aaa<->bbb|evidentiary|bo|x=1|y=2|z=3|q=4"),
        (models.decode_tunnel_note, "T:aaa<->bbb|evidentiary|bo|w=nan|dir=bi|tier=verified|c=n"),
        (models.decode_tunnel_note, "T:aaa<->bbb|evidentiary|bo|badkv"),
        (models.decode_fsrs_note, "F:aaa|a=1|b=2|c=3|d=4|e=5|f=6"),
        (models.decode_bitemporal_note, "B:s|p|o|a=1|b=2|c=3|d=4"),
        (models.decode_epigenetic_note, "E:s|a=1|b=2|c=3|d=4"),
        (models.decode_zeigarnik_note, "Z:s|a=1|b=2|c=3|d=4"),
        (models.decode_pheromone_note, "P:a<->b|x=1|y=2|z=3"),
        (models.decode_wunderkammer_note, "W:a|x=1|y=2|z=3|q=4|r=5"),
    ]
    for decoder, bad_line in bad_cases:
        with pytest.raises(ValueError):
            decoder(bad_line)

    diamond = IdeaDiamondResult.from_response(
        {"p12_quipu_seal": {"root_hash": "QKP-root"}, "mcda_base": "bad-float"}
    )
    assert diamond.quipu_knot == "QKP-root"
    assert diamond.mcda_base == 0.0


def test_gates_secret_patterns_scrub_and_note_syntax() -> None:
    assert gates.scan_secrets_and_pii("") == []
    samples = [
        _synth_secret(
            "-----BEGIN RSA ",
            "PRIVATE KEY-----\nABC\n-----END RSA PRIVATE KEY-----",
        ),
        _synth_secret("AKIA", "IOSFODNN7EXAMPLE9"),
        _synth_secret("sk-", "abcdefghijklmnopqrstuvwxyz123456"),
        _synth_secret("ghp_", "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"),
        _synth_secret("github_pat_", "1234567890abcdefghijklmnop"),
        _synth_secret("xoxb-", "1234567890-abcdef"),
        _synth_secret("AIza", "SyA1234567890abcdefghijklmno"),
        _synth_secret("bot_user", "@service_bot"),
        _synth_secret("api_key=", "superSecretValue123"),
        _synth_secret("person.real", "@gmail.com"),
        _synth_secret("+380", "501234567"),
    ]
    for sample in samples:
        assert gates.scan_secrets_and_pii(sample)
        scrubbed = gates.scrub_secrets_and_pii(sample)
        assert gates.scan_secrets_and_pii(scrubbed) == []
        assert gates.scrub_secrets_and_pii(scrubbed) == scrubbed

    assert gates.scrub_secrets_and_pii("") == ""
    assert gates.scan_secrets_and_pii("safe@test.local and ok@localhost.localdomain") == []
    assert gates.scan_secrets_and_pii(_synth_secret("legacy@", "example.invalid")) == []
    assert "NOTE_EMPTY" in gates.validate_single_line_note("   ")
    assert "NOTE_JSON_FORBIDDEN" in gates.validate_single_line_note('{"a": 1}|x')
    assert "NOTE_JSON_FORBIDDEN" in gates.validate_single_line_note("[1]|x")
    assert "NOTE_MISSING_PIPE_DELIMITER" in gates.validate_single_line_note("T:nopipe")
    assert "NOTE_INVALID_PREFIX" in gates.validate_single_line_note("X:a|b")
    assert "NOTE_MULTILINE_OR_NULL" in gates.validate_single_line_note("T:a|b\nc")
    assert "NOTE_MULTILINE_OR_NULL" in gates.validate_single_line_note("T:a|b\x00c")


def test_gates_ghosting_q_antipatterns_and_smt(tmp_path: Path) -> None:
    assert gates.validate_tinbergen_trailers({}, required=False) == []
    assert len(gates.validate_tinbergen_trailers({}, required=True)) == 4
    assert gates.validate_conceptual_transfer("why ok", "how ok", wing="federated/cap") == []
    assert "INVALID_WING:bad" in gates.validate_conceptual_transfer("ok", "ok", wing="bad")
    assert "Q6_MISSING_WHY_LINK" in gates.validate_conceptual_transfer(
        "ab", "how ok", wing="coding"
    )

    assert gates.detect_palace_ghosting(tmp_path / "missing", "r1", "text").passed is True
    pl = plumbing.GitPlumbing(tmp_path / "ghost_repo")
    pl.init_cortex_repo()
    pl.commit_drawer(
        DrawerRecord("g1", "coding", HallType.METHODOLOGICAL, "temp", "alpha beta gamma"),
        ref_name="refs/palaces/temp/route-0",
    )
    assert gates.detect_palace_ghosting(pl.repo_path, "route-0", "alpha", cooldown_seconds=0).passed
    blocked_ghost = gates.detect_palace_ghosting(pl.repo_path, "route-0", "alpha")
    assert blocked_ghost.exit_code == EXIT_GHOSTING_COOLDOWN

    q_all = gates.evaluate_q_antipatterns(
        {
            "title": "",
            "content": "Claim 1: TODO solve",
            "problem": "",
            "ifr": "",
            "require_mve": True,
            "require_transfer": True,
            "causal_claim": True,
            "require_sae": True,
            "cosine_distance": 0.2,
            "additive_layers": 4,
            "operad_verified": False,
        }
    )
    expected_q = (
        "Q.1:",
        "Q.2:",
        "Q.5:",
        "Q.6:",
        "Q.12:",
        "Q.13:",
        "Q.15:",
        "Q.17:",
        "Q.19:",
        "Q.20:",
    )
    for code in expected_q:
        assert any(v.startswith(code) for v in q_all), f"Missing {code} in {q_all}"

    with rust_bridge.RustBridge(force_fallback=True) as rb:
        assert gates.check_plumbing_smt(
            rb,
            core_split_index=False,
            sparse_index=True,
            active_focus_slots=4,
            swarm_multi_writer=False,
            reftable_or_flock=False,
            unverified_out_degree=12,
        ).passed
        unsat = gates.check_plumbing_smt(
            rb,
            core_split_index=False,
            sparse_index=False,
            active_focus_slots=0,
            swarm_multi_writer=True,
            reftable_or_flock=False,
            unverified_out_degree=13,
        )
        assert not unsat.passed

    assert gates.evaluate_reference_transaction(pl.repo_path, "committed", []).passed is True
    bad_wing = DrawerRecord("bad", "nope", HallType.EVIDENTIARY, "r", "clean payload")
    assert gates.evaluate_remember_gate(pl.repo_path, bad_wing).passed is False


def test_rust_bridge_edge_cases_and_fallback_parity(tmp_path: Path) -> None:
    assert rust_bridge.transliterate_kmu2010("Згорани Євген Юрій Ярослав їжак") == (
        "zghorany yevhen yurii yaroslav yizhak"
    )
    assert rust_bridge.transliterate_kmu2010("Київ і маю явір") == "kyiv i maiu yavir"
    assert rust_bridge.compute_simhash64("") == b"\x00" * 8
    assert len(rust_bridge.compute_simhash64("surrogate:\ud800:ok")) == 8

    non_exec = tmp_path / "not_exec"
    non_exec.write_text("#!/bin/sh\n", encoding="utf-8")
    with rust_bridge.RustBridge(binary_path=non_exec) as rb:
        assert rb.using_rust is False
        assert rb.call({"op": "unknown_xyz"})["ok"] is False
        assert rb.bm25_search("", [{"id": "1", "text": "x"}])["results"] == []
        assert rb.sae_steer(activation=[0.2, -0.4, 0.8], profile="via_negativa")["ok"] is True
        assert rb.sae_steer(profile="agudeza")["latent_dim"] == 32
        smt_ok = rb.smt_solve(
            [
                {"id": "eq1", "kind": "eq", "var": "x", "rhs": 3},
                {"id": "or1", "kind": "or", "vars": ["a", "b"]},
            ],
            {"x": [0, 5], "a": {"type": "bool"}, "b": {"type": "bool"}},
        )
        assert smt_ok["sat"] is True
        assert rb.causal_do([])["ok"] is False
        cyc = [{"id": "a", "parents": [{"id": "b"}]}, {"id": "b", "parents": [{"id": "a"}]}]
        assert rb.causal_do(cyc)["ok"] is False
        assert rb.causal_do([{"id": "a"}], intervention={"node": "missing"})["ok"] is False
        assert rb.causal_do([{"id": "a"}], target="missing")["ok"] is False
        assert rb.seal_quipu("surrogate:\ud800")["ok"] is True
        qd = rb.qd_archive(
            [{"id": "1", "novelty": 0.9, "feasibility": 0.9, "fitness": 0.8}], bins=1
        )
        assert qd["ok"] is True
        assert rb.mcda_ifr({}, {"a": 8.0}, [], benefit=5000.0, cost=0.0, hours=0.0)["ok"] is True
        fsrs_out = rb.fsrs_batch(
            [
                {"sha": "1", "elapsed_days": 2.0, "stability": 2.0, "grade": 1},
                {"sha": "2", "elapsed_days": 2.0, "stability": 2.0, "grade": 2},
                {"sha": "3", "elapsed_days": 2.0, "stability": 2.0, "grade": 4},
            ]
        )
        assert fsrs_out["results"][0]["lapses"] == 1
        assert fsrs_out["results"][2]["stability"] > 2.0
        ppr = rb.ppr_walk({"s1": 1.0}, [{"src": "s1", "dst": "s2", "direction": "uni"}])
        assert ppr["scores"]["s2"] > 0

        op_bad = rb.operad_verify(
            nodes=[
                {"id": "n1", "inputs": [], "outputs": ["A"], "taint": "T0"},
                {"id": "n2", "inputs": ["B"], "outputs": ["C"], "taint": "T1"},
            ],
            wires=[
                {"from_node": "n1", "from_port": 0, "to_node": "n2", "to_port": 0},
                {"from_node": "n1", "from_port": 0, "to_node": "n2", "to_port": 0},
                {"from_node": "missing", "from_port": 9, "to_node": "n2", "to_port": 9},
            ],
            signature="",
        )
        assert op_bad["verified"] is False and len(op_bad["errors"]) >= 3

    with rust_bridge.RustBridge(force_fallback=False) as native_rb:
        res = native_rb.seal_quipu("test:\ud800:surrogate")
        assert res["ok"] is True and len(res["sha256"]) == 64


def test_plumbing_boundary_and_error_paths(tmp_path: Path) -> None:
    assert plumbing._normalize_notes_ref("tunnels/", worker_id="..//w1.lock..") == (
        "refs/notes/workers/w1.lock_shard/tunnels"
    )
    assert plumbing._normalize_notes_ref("///", worker_id="   ") == (
        "refs/notes/workers/worker/tunnels"
    )

    repo = tmp_path / "pl_edge"
    pl = plumbing.GitPlumbing(repo)
    pl.init_cortex_repo()
    with pytest.raises(GitCortexError):
        pl.run_git(["rev-parse", "--verify", "refs/nonexistent"])
    assert pl.cat_file_batch([]) == {}
    assert pl.cat_file_batch(["0" * 40]) == {}

    b_raw = pl.hash_object(b"binary-bytes-ok", write=True)
    assert pl.cat_file_batch([b_raw])[b_raw] == b"binary-bytes-ok"
    assert not pl.merge_worker_notes("refs/notes/tunnels", "refs/notes/workers/missing/tunnels")
    assert not pl.merge_and_prune_worker_notes(
        "refs/notes/tunnels", "refs/notes/workers/missing/tunnels"
    )
    assert pl.log_no_replace("refs/wings/does_not_exist") == []

    with pytest.raises(GitCortexError) as exc_miss:
        pl.create_replace_graft("f" * 40, [])
    assert exc_miss.value.exit_code == EXIT_MISSING_SHA

    with pytest.raises(GitCortexError):
        pl.append_note_line("refs/notes/tunnels", b_raw, "line1\nline2")
    with pytest.raises(GitCortexError):
        pl.append_note_line("refs/notes/tunnels", b_raw, "")

    for s, wing in ((1, "codebase"), (2, "research"), (3, "architecture"), (4, "security")):
        pl.switch_focus_slot(s, wing=wing, room=f"r{s}", force_evict=True)
    with pytest.raises(CapacityError):
        pl.switch_focus_slot(1, wing="business", room="other", force_evict=False)
    evicted = pl.switch_focus_slot(1, wing="business", room="other", force_evict=True)
    assert evicted.wing == "business"
    pl.close()


def test_cache_resolution_and_corrupt_sqlite_paths(tmp_path: Path) -> None:
    bare_dir = tmp_path / "bare_like"
    (bare_dir / "objects").mkdir(parents=True)
    (bare_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    assert cache.resolve_cache_path(bare_dir) == bare_dir / "info" / "cortex_cache.sqlite3"

    wt_dir = tmp_path / "wt_like"
    wt_dir.mkdir()
    (wt_dir / ".git").write_text("gitdir: ../real_git\n", encoding="utf-8")
    expected = (tmp_path / "real_git" / "info" / "cortex_cache.sqlite3").resolve()
    assert cache.resolve_cache_path(wt_dir) == expected

    repo = tmp_path / "cache_edge"
    pl = plumbing.GitPlumbing(repo)
    pl.init_cortex_repo()
    cpath = cache.resolve_cache_path(repo)
    cpath.parent.mkdir(parents=True, exist_ok=True)
    cpath.write_bytes(b"corrupt-non-sqlite-header-bytes")
    assert cache.open_readonly_cache(cpath) is None
    assert cache.compute_cache_checksum(cpath) == ""
    assert cache.query_hybrid_walk(repo, "anything") == []
    assert cache.zpd_review_queue(repo) == []

    assert cache.fsrs_retrievability(1.0, 0.0) == 0.0
    assert cache.fsrs_retrievability(0.0, 2.0) == 1.0
    assert cache.fsrs_next_interval(0.0, 2.0) > 0.0


def test_cache_walk_variants_and_sleep_edge_cases(tmp_path: Path) -> None:
    repo = tmp_path / "cache_sleep"
    pl = plumbing.GitPlumbing(repo)
    pl.init_cortex_repo()
    now = datetime.now(UTC)
    now_iso = now.isoformat()
    b1, c1 = pl.commit_drawer(
        DrawerRecord(
            "d1", "science", HallType.EVIDENTIARY, "r1", "poised trace", created_at=now_iso
        )
    )
    b2, c2 = pl.commit_drawer(
        DrawerRecord("d2", "coding", HallType.METHODOLOGICAL, "r2", "target", created_at=now_iso)
    )
    pl.append_note_line(
        "refs/notes/epigenetics",
        b1,
        models.encode_epigenetic_note(
            EpigeneticMark(b1, EpigeneticState.POISED, "global", 1.0, now_iso)
        ),
    )
    pl.append_note_line(
        "refs/notes/zeigarnik",
        b1,
        models.encode_zeigarnik_note(ZeigarnikLoop(b1, ZeigarnikStatus.OPEN, 0.9, 1, now_iso)),
    )
    pl.append_note_line(
        "refs/notes/tunnels",
        b1,
        models.encode_tunnel_note(
            TunnelEdge(
                b1, b2, HallType.FORMAL_ISOMORPHISM, "uni", direction="uni", created_at=now_iso
            )
        ),
    )
    pl.append_note_line(
        "refs/notes/tunnels",
        b1,
        models.encode_tunnel_note(
            TunnelEdge(
                b1,
                b2,
                HallType.FORMAL_ISOMORPHISM,
                "dead",
                epistemic_tier=EpistemicTier.TOMBSTONE,
            )
        ),
    )
    pl.append_note_line(
        "refs/notes/pheromones", b1, models.encode_pheromone_note(b1, b2, 0.004, 1, now_iso)
    )

    old_epoch = str(int((now - timedelta(days=20)).timestamp()))
    old_blob = pl.hash_object("ancient route", write=True)
    old_tree = pl.run_git(["mktree"], stdin_text=f"100644 blob {old_blob}\told.md\n").stdout.strip()
    old_commit = pl.run_git(
        ["commit-tree", old_tree],
        stdin_text="ancient\n",
        env_overrides={
            "GIT_AUTHOR_DATE": f"{old_epoch} +0000",
            "GIT_COMMITTER_DATE": f"{old_epoch} +0000",
        },
    ).stdout.strip()
    pl.run_git(["update-ref", "refs/palaces/temp/expired-route", old_commit])

    pl.pin_attractor(AttractorSpec("p_01", "Poised", "poised trace", "science", 1))
    cache.rebuild_cache(pl, incremental=False, enable_qvec=True)
    assert cache.query_hybrid_walk(repo, "", hops=0)

    cpath = cache.resolve_cache_path(repo)
    conn = sqlite3.connect(str(cpath))
    conn.execute("UPDATE meta SET value = '{bad-json' WHERE key = 'attractors_json'")
    conn.commit()
    conn.close()
    assert cache.score_attractors_fast(repo, "poised trace", b1)

    sleep_res = sleep.run_sleep_consolidation(
        pl, rehearse_due=False, evaporation_rho=0.2, apoptosis_days=14
    )
    assert sleep_res["purged_grafts"] >= 1
    assert pl.read_notes_lines("refs/notes/pheromones") == []
    assert sleep._parse_iso("") is None and sleep._parse_iso("bad") is None
    assert sleep._parse_iso("2026-12-18T00:00:00") is not None
    q_entry = sleep.quintus_celestial_fix(pl, "ep_edge")
    assert q_entry.locus_index == 1 and c1 != c2


def test_creativity_and_capsule_boundaries(tmp_path: Path) -> None:
    assert creativity._cosine_distance([], [1.0]) == 1.0
    assert creativity._cosine_distance([0.0], [0.0]) == 1.0

    repo = tmp_path / "cre_capsule"
    pl = plumbing.GitPlumbing(repo)
    pl.init_cortex_repo()
    assert creativity.run_dmn_wandering(repo) == []
    llull = creativity.run_llull_collision(pl, ("creativity",))
    assert llull["wings"] == ("creativity", "science")

    with pytest.raises(GateBlockedError):
        creativity.commit_bisociation_octopus(
            pl, "creativity", ["a" * 40], _synth_secret("sk-", "abcdefghijklmnopqrstuvwxyz123456")
        )
    with pytest.raises(CausalBlockError):
        creativity.commit_bisociation_octopus(pl, "creativity", ["a" * 40], "TODO synthesize")
    with pytest.raises(CausalBlockError):
        creativity.run_ecn_gate({"title": "T", "problem": "P", "ifr": "I", "filters": [False]})

    st_heavy = creativity.record_wunderkammer_anomaly(
        pl, WunderkammerAnomaly("", "P2", 1.8, "open", "science", "Heavy single anomaly")
    )
    assert st_heavy["trigger"] == "PARADIGM_SHIFT_REQUIRED"

    for bad_url in ("http://localhost:8748", "ftp://127.0.0.1:8748", "http://[::1]:8748"):
        with pytest.raises(GatewayClientError):
            capsule_bridge.CapsuleGatewayAdapter(base_url=bad_url)

    tok_file = tmp_path / capsule_bridge.DEFAULT_TOKEN_FILENAME
    tok_val = "-".join(("local", "cap", "unit"))
    tok_file.write_text(tok_val, encoding="utf-8")
    with capsule_bridge.CapsuleGatewayAdapter(
        base_url="http://127.0.0.1:1", token_dir=tmp_path, probe_timeout=0.05
    ) as offline:
        assert offline.token == tok_val
        assert offline.codex_search("q") == []
        with pytest.raises(GatewayClientError):
            offline.synthesize({"title": "T", "problem": "P"}, offline_fallback=False)
        with pytest.raises(GatewayClientError):
            offline.synthesize_batch([{"title": "T"}], offline_fallback=False)

    class _ErrHandler(BaseHTTPRequestHandler):
        def log_message(self, _fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"detail":"bad health probe"}')

    srv = HTTPServer(("127.0.0.1", 0), _ErrHandler)
    thr = threading.Thread(target=srv.handle_request, daemon=True)
    thr.start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        with (
            capsule_bridge.CapsuleGatewayAdapter(base_url=base) as adp,
            pytest.raises(GatewayClientError, match="bad health probe"),
        ):
            adp.health()
    finally:
        thr.join(timeout=2.0)
        srv.server_close()

    empty_cap = capsule_bridge.export_opcap_capsule(pl, "architecture").to_dict()
    for bad_mut in (
        {"schema": "BAD"},
        {"format": "wrong"},
        {"domain": "hacked"},
        {"attestation": {"hmac_sha256": ""}},
    ):
        broken = json.loads(json.dumps(empty_cap))
        broken.update(bad_mut)
        assert capsule_bridge.verify_opcap_capsule(broken)["verified"] is False


def test_cli_and_mcp_error_boundaries(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "cli_mcp_edge"
    pl = plumbing.GitPlumbing(repo)
    pl.init_cortex_repo()

    monkeypatch.setattr("sys.stdin", io.StringIO("Stdin verified engram payload"))
    rc = cli.main(
        [
            "remember",
            "--repo",
            str(repo),
            "--wing",
            "codebase",
            "--room",
            "cli",
            "--hall",
            "methodological",
            "--stdin",
            "--json",
        ]
    )
    assert rc == EXIT_OK and json.loads(capsys.readouterr().out)["ok"] is True

    rc_tr = cli.main(
        [
            "remember",
            "--repo",
            str(repo),
            "--wing",
            "codebase",
            "--room",
            "r",
            "--hall",
            "methodological",
            "--trailer",
            "bad",
            "--content",
            "ok",
            "--json",
        ]
    )
    capsys.readouterr()
    assert rc_tr == EXIT_INVALID_ARGS

    rc_esc = cli.main(
        [
            "remember",
            "--repo",
            str(repo),
            "--wing",
            "codebase",
            "--room",
            "r",
            "--hall",
            "methodological",
            "--file",
            "/etc/passwd",
            "--json",
        ]
    )
    capsys.readouterr()
    assert rc_esc == EXIT_GATE0_BLOCK

    assert len(cli.format_output({"ok": True, "big": "a" * 500}, as_json=True, max_chars=24)) <= 24
    assert len(cli.format_output({"ok": True, "big": "a" * 500}, as_json=False, max_chars=12)) <= 12

    huge_req = "{" + ("x" * (mcp_server._MAX_LINE_BYTES + 10)) + "}\n"
    ping_req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
    in_s = io.StringIO(huge_req + json.dumps([1, 2]) + "\n" + ping_req + "\n")
    out_s = io.StringIO()
    assert mcp_server.serve_stdio(repo, stdin=in_s, stdout=out_s) == 0
    resps = [json.loads(ln) for ln in out_s.getvalue().splitlines() if ln.strip()]
    assert resps[0]["error"]["code"] == -32600
    assert resps[1]["error"]["code"] == -32600
    assert resps[2]["result"] == {}


_TEST_GIT_BIN = shutil.which("git") or "/usr/bin/git"


def _git_plumbing(
    repo: Path,
    args: list[str],
    *,
    input_text: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> str:
    env = dict(os.environ)
    env.update(
        {
            "GIT_AUTHOR_NAME": "Cortex Test",
            "GIT_AUTHOR_EMAIL": "cortex@test.local",
            "GIT_COMMITTER_NAME": "Cortex Test",
            "GIT_COMMITTER_EMAIL": "cortex@test.local",
        }
    )
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(  # noqa: S603
        [_TEST_GIT_BIN, "--git-dir", str(repo), *args],
        input=input_text,
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
        env=env,
    )
    return proc.stdout.strip()


def _make_bare_tx_repo(base: Path) -> tuple[Path, dict[str, str]]:
    git_repo = base / "tx_bare.git"
    subprocess.run(  # noqa: S603
        [_TEST_GIT_BIN, "init", "--bare", str(git_repo)],
        timeout=15,
        check=True,
        capture_output=True,
    )
    clean_blob = _git_plumbing(
        git_repo, ["hash-object", "-w", "--stdin"], input_text="alpha memory clean\n"
    )
    secret_text = _synth_secret("-----BEGIN RSA ", "PRIVATE KEY-----\n")
    secret_blob = _git_plumbing(git_repo, ["hash-object", "-w", "--stdin"], input_text=secret_text)
    clean_tree = _git_plumbing(
        git_repo, ["mktree"], input_text=f"100644 blob {clean_blob}\tclean.txt\n"
    )
    secret_tree = _git_plumbing(
        git_repo, ["mktree"], input_text=f"100644 blob {secret_blob}\tsecret.txt\n"
    )
    clean_commit = _git_plumbing(git_repo, ["commit-tree", clean_tree, "-m", "clean drawer commit"])
    secret_commit = _git_plumbing(git_repo, ["commit-tree", secret_tree, "-m", "secret commit"])
    reset_commit = _git_plumbing(
        git_repo, ["commit-tree", gates._EMPTY_TREE_SHA, "-m", "EMPTY_ROOM_RESET"]
    )
    return git_repo, {
        "clean_blob": clean_blob,
        "secret_text": secret_text,
        "secret_blob": secret_blob,
        "clean_tree": clean_tree,
        "clean_commit": clean_commit,
        "secret_commit": secret_commit,
        "reset_commit": reset_commit,
    }


def test_gates_resolve_git_dir_and_secret_scrub(tmp_path: Path) -> None:
    plain_dir = tmp_path / "plain"
    plain_dir.mkdir()
    assert gates._resolve_git_dir(plain_dir) == plain_dir / ".git"
    assert not gates._has_git_repo(plain_dir)
    assert gates._cat_file_batch(plain_dir, ["a" * 40]) == {}

    bare = tmp_path / "bare.git"
    bare.mkdir()
    (bare / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    assert gates._resolve_git_dir(bare) == bare
    assert gates._has_git_repo(bare)

    wt_rel = tmp_path / "wt_rel"
    wt_rel.mkdir()
    (wt_rel / ".git").write_text("gitdir: ../bare.git\n", encoding="utf-8")
    assert gates._resolve_git_dir(wt_rel) == bare.resolve()

    wt_abs = tmp_path / "wt_abs"
    wt_abs.mkdir()
    (wt_abs / ".git").write_text(f"gitdir: {bare}\n", encoding="utf-8")
    assert gates._resolve_git_dir(wt_abs) == bare

    wt_bad = tmp_path / "wt_bad"
    wt_bad.mkdir()
    (wt_bad / ".git").write_text("not a gitdir pointer\n", encoding="utf-8")
    assert gates._resolve_git_dir(wt_bad) == wt_bad / ".git"

    assert gates.scan_secrets_and_pii("") == []
    assert gates.scrub_secrets_and_pii("") == ""
    exempt = "author@test.local peer@localhost.localdomain"
    assert gates.scan_secrets_and_pii(exempt) == []
    assert gates.scrub_secrets_and_pii(exempt) == exempt

    samples = [
        ("private_key", _synth_secret("-----BEGIN RSA ", "PRIVATE KEY-----")),
        ("aws_access_key", _synth_secret("AKIA", "IOSFODNN7EXAMPLE")),
        ("openai_key", _synth_secret("sk-", "abcdefghijklmnopqrstuvwxyz1234")),
        ("github_token", _synth_secret("ghp_", "abcdefghijklmnopqrstuvwxyz1234")),
        ("github_pat", _synth_secret("github_pat_", "1234567890abcdefghijklmnop")),
        ("slack_token", _synth_secret("xoxb-", "1234567890-abcdef")),
        ("google_api_key", _synth_secret("AIza", "SyA1234567890abcdefghijk")),
        ("bot_account", _synth_secret("ci", "@service_bot")),
        ("secret_assignment", _synth_secret("api_key=", "abc123456789")),
        ("email_pii", _synth_secret("alice", "@corp.org")),
        ("phone_intl", _synth_secret("+380", "501234567")),
    ]
    for label, sample in samples:
        assert f"GATE0_PII_OR_SECRET:{label}" in gates.scan_secrets_and_pii(sample)
        redacted = gates.scrub_secrets_and_pii(sample)
        assert f"[REDACTED_{label.upper()}]" in redacted
        assert gates.scan_secrets_and_pii(redacted) == []
        assert gates.scrub_secrets_and_pii(redacted) == redacted


def test_gates_note_syntax_tinbergen_and_transfer() -> None:
    assert gates.validate_single_line_note("   ") == ["NOTE_EMPTY"]
    assert "NOTE_MULTILINE_OR_NULL" in gates.validate_single_line_note("T:a|b\n")
    assert "NOTE_MULTILINE_OR_NULL" in gates.validate_single_line_note("T:a|b\r")
    assert "NOTE_MULTILINE_OR_NULL" in gates.validate_single_line_note("T:a|b\x00c")
    assert "NOTE_JSON_FORBIDDEN" in gates.validate_single_line_note('{"a": 1}|x')
    assert "NOTE_MISSING_PIPE_DELIMITER" in gates.validate_single_line_note("T:abc")
    assert "NOTE_INVALID_PREFIX" in gates.validate_single_line_note("X:abc|def")
    assert gates.validate_single_line_note("T:a<->b|methodological|x|w=0.9") == []

    assert gates.validate_tinbergen_trailers({}, required=False) == []
    assert len(gates.validate_tinbergen_trailers({}, required=True)) == 4
    missing_tin = gates.validate_tinbergen_trailers({" mechanism ": "m"}, required=False)
    assert missing_tin == [
        "TINBERGEN_MISSING:Ontogeny",
        "TINBERGEN_MISSING:Function",
        "TINBERGEN_MISSING:Phylogeny",
    ]
    full_tin = {"Mechanism": "m", "Ontogeny": "o", "Function": "f", "Phylogeny": "p"}
    assert gates.validate_tinbergen_trailers(full_tin, required=True) == []

    assert gates.validate_conceptual_transfer("ab", "cd", wing="invalid_wing") == [
        "INVALID_WING:invalid_wing",
        "Q6_MISSING_WHY_LINK",
        "Q6_MISSING_TRANSFER_QUESTION",
    ]
    assert (
        gates.validate_conceptual_transfer("why it helps", "what transfers", wing="federated/ml")
        == []
    )
    assert (
        gates.validate_conceptual_transfer("why it helps", "what transfers", wing="synthesis") == []
    )
    assert gates._lexical_overlap("a b", "c d") == 0.0
    assert gates._lexical_overlap("alpha beta", "alpha beta") == pytest.approx(1.0)
    assert gates._lexical_overlap("alpha beta gamma", "alpha delta") == pytest.approx(0.25)
    assert gates._is_reset_commit(gates._EMPTY_TREE_SHA, "plain")
    assert gates._is_reset_commit("deadbeef", "body EMPTY_ROOM_RESET")
    assert gates._is_reset_commit("deadbeef", "Room-Reset: true")
    assert not gates._is_reset_commit("deadbeef", "normal body")


def test_gates_barbell_smt_and_q_antipatterns() -> None:
    assert gates.check_barbell_budget(-1, 0).reasons == ["BARBELL_NEGATIVE_COUNT"]
    assert gates.check_barbell_budget(1, -1).reasons == ["BARBELL_NEGATIVE_COUNT"]
    assert gates.check_barbell_budget(100, 11).reasons[0].startswith("BARBELL_WIP_EXCEEDED:11>10")
    assert gates.check_barbell_budget(0, 1).reasons[0].startswith("BARBELL_RATIO_EXCEEDED:1/0")
    assert gates.check_barbell_budget(9, 1).exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK
    assert gates.check_barbell_budget(10, 1).passed
    assert gates.check_barbell_budget(0, 0).passed

    bridge = rust_bridge.RustBridge(force_fallback=True)
    smt_cowan = gates.check_plumbing_smt(
        bridge,
        core_split_index=False,
        sparse_index=False,
        active_focus_slots=5,
        swarm_multi_writer=False,
        reftable_or_flock=False,
    )
    assert not smt_cowan.passed
    assert smt_cowan.exit_code == EXIT_WIP_LIMIT
    assert smt_cowan.conflict_core == ["cowan_4_slots"]

    smt_split = gates.check_plumbing_smt(
        bridge,
        core_split_index=True,
        sparse_index=True,
        active_focus_slots=1,
        swarm_multi_writer=True,
        reftable_or_flock=False,
        unverified_out_degree=13,
        valid_from_epoch=10.0,
        valid_to_epoch=5.0,
    )
    assert not smt_split.passed
    assert smt_split.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK
    assert smt_split.smt_status == "UNSAT"
    assert gates.check_plumbing_smt(
        bridge,
        core_split_index=False,
        sparse_index=True,
        active_focus_slots=2,
        swarm_multi_writer=True,
        reftable_or_flock=True,
        unverified_out_degree=12,
        valid_from_epoch=5.0,
        valid_to_epoch=10.0,
    ).passed

    q_empty = gates.evaluate_q_antipatterns(
        {
            "content": "",
            "title": " ",
            "problem": "",
            "ifr": "",
            "summary": "TODO fix later",
            "require_mve": True,
            "mve_verified": False,
            "require_transfer": True,
            "why_link": "",
            "transfer_question": "",
            "additive_layers": 4,
            "causal_claim": True,
            "causal_do_passed": False,
            "require_sae": True,
            "sae_steered": False,
            "cosine_distance": 0.44,
            "operad_verified": False,
            "claim_1_defective": True,
        }
    )
    for expected_code in (
        "Q.2:empty_content",
        "Q.1:empty_title",
        "Q.2:empty_problem",
        "Q.2:empty_ifr",
        "Q.2:placeholder_summary",
        "Q.5:unverified_mve",
        "Q.6:missing_why_link",
        "Q.6:missing_transfer_question",
        "Q.15:additive_layer_bloat",
        "Q.12:causal_rung1_without_do_x",
        "Q.13:unsteered_mode_collapse",
        "Q.19:cosine_distance_below_0.45",
        "Q.17:non_operadic_coupling",
        "Q.20:defective_claim_1",
    ):
        assert expected_code in q_empty
    assert "Q.20:defective_claim_1" in gates.evaluate_q_antipatterns({"content": "Claim 1: FIXME"})
    assert gates.evaluate_q_antipatterns({"loc_over_budget": True}) == ["Q.15:additive_layer_bloat"]
    assert (
        gates.evaluate_q_antipatterns(
            {"content": "Clean note", "additive_layers": 3, "cosine_distance": 0.45}
        )
        == []
    )


def test_gates_flock_and_remember_gate_branches(tmp_path: Path) -> None:
    git_repo, objs = _make_bare_tx_repo(tmp_path)
    bridge = rust_bridge.RustBridge(force_fallback=True)
    zero_oid = "0" * 40
    assert gates._cat_file_batch(git_repo, []) == {}
    assert gates._cat_file_batch(git_repo, [zero_oid]) == {}
    batch = gates._cat_file_batch(
        git_repo, [objs["clean_blob"], "deadbeef" * 5, objs["clean_blob"]]
    )
    assert batch == {objs["clean_blob"]: "alpha memory clean\n"}

    info_dir = git_repo / "info"
    info_dir.mkdir(exist_ok=True)
    lock_file = info_dir / "cortex_ref_tx.lock"
    assert not gates._probe_flock_file(lock_file)
    assert not gates._is_reftable_or_flock_active(git_repo)
    lock_file.write_text("1", encoding="utf-8")
    assert gates._probe_flock_file(lock_file)
    with lock_file.open("a+b") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            assert gates._probe_flock_file(lock_file)
            assert gates._is_reftable_or_flock_active(git_repo)
        finally:
            fcntl.flock(held.fileno(), fcntl.LOCK_UN)

    bad_drawer = DrawerRecord(
        drawer_id="d1",
        wing="unknown_wing",
        hall=HallType.EVIDENTIARY,
        room="r1",
        content="clean body",
        trailers={"Enforce-Q6": "true"},
    )
    rem_fail = gates.evaluate_remember_gate(git_repo, bad_drawer, bridge=bridge)
    assert not rem_fail.passed
    assert rem_fail.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK
    assert "INVALID_WING:unknown_wing" in rem_fail.reasons
    assert "Q.6:missing_why_link" in rem_fail.reasons

    rem_slot_fail = gates.evaluate_remember_gate(
        git_repo,
        DrawerRecord(
            drawer_id="d2", wing="coding", hall=HallType.EVIDENTIARY, room="r1", content="ok"
        ),
        bridge=bridge,
        active_slots=5,
    )
    assert rem_slot_fail.exit_code == EXIT_WIP_LIMIT

    rem_pii = gates.evaluate_remember_gate(
        git_repo,
        DrawerRecord(
            drawer_id="d3",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="r1",
            content=objs["secret_text"],
        ),
        bridge=bridge,
    )
    assert rem_pii.exit_code == EXIT_GATE0_BLOCK

    full_tin = {"Mechanism": "m", "Ontogeny": "o", "Function": "f", "Phylogeny": "p"}
    rem_ok = gates.evaluate_remember_gate(
        git_repo,
        DrawerRecord(
            drawer_id="d4",
            wing="synthesis",
            hall=HallType.EVIDENTIARY,
            room="r1",
            content="verified clean content",
            why_link="causal bridge",
            transfer_question="how to transfer?",
            trailers=full_tin,
        ),
        bridge=bridge,
    )
    assert rem_ok.passed and rem_ok.exit_code == EXIT_OK


def test_gates_reference_tx_focus_wing_and_palace(tmp_path: Path) -> None:
    git_repo, objs = _make_bare_tx_repo(tmp_path)
    zero_oid = "0" * 40
    clean_c = objs["clean_commit"]
    secret_c = objs["secret_commit"]
    reset_c = objs["reset_commit"]

    assert gates.evaluate_reference_transaction(git_repo, "committed", []).passed
    assert (
        gates.evaluate_reference_transaction(
            git_repo, "prepared", [(zero_oid, clean_c, "refs/wings/protected/main")]
        ).exit_code
        == EXIT_GATE0_BLOCK
    )
    for bad_focus in ("refs/focus/bogus", "refs/focus/slot_0", "refs/focus/slot_5"):
        assert (
            gates.evaluate_reference_transaction(
                git_repo, "prepared", [(zero_oid, clean_c, bad_focus)]
            ).exit_code
            == EXIT_WIP_LIMIT
        )
    assert (
        gates.evaluate_reference_transaction(
            git_repo, "prepared", [(zero_oid, "ref:refs/focus/slot_9", "refs/focus/active")]
        ).exit_code
        == EXIT_WIP_LIMIT
    )
    assert gates.evaluate_reference_transaction(
        git_repo, "prepared", [(zero_oid, "ref:refs/focus/slot_2", "refs/focus/active")]
    ).passed
    assert gates.evaluate_reference_transaction(
        git_repo, "prepared", [(clean_c, zero_oid, "refs/focus/stale")]
    ).passed

    _git_plumbing(git_repo, ["update-ref", "refs/wings/coding", clean_c])
    assert (
        gates.evaluate_reference_transaction(
            git_repo, "prepared", [(zero_oid, secret_c, "refs/wings/coding")]
        ).exit_code
        == EXIT_GATE0_BLOCK
    )

    _git_plumbing(git_repo, ["update-ref", "refs/palaces/temp/r1", clean_c])
    assert (
        gates.evaluate_reference_transaction(
            git_repo, "prepared", [(clean_c, secret_c, "refs/palaces/temp/r1")]
        ).exit_code
        == EXIT_GATE0_BLOCK
    )
    assert gates.evaluate_reference_transaction(
        git_repo, "prepared", [(clean_c, reset_c, "refs/palaces/temp/r1")]
    ).passed
    colliding_c = _git_plumbing(
        git_repo, ["commit-tree", objs["clean_tree"], "-m", "alpha memory clean"]
    )
    ghost_v = gates.evaluate_reference_transaction(
        git_repo, "prepared", [(clean_c, colliding_c, "refs/palaces/temp/r1")]
    )
    assert ghost_v.exit_code == EXIT_GHOSTING_COOLDOWN

    old_env = {
        "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
        "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
    }
    old_c = _git_plumbing(
        git_repo, ["commit-tree", objs["clean_tree"], "-m", "old commit"], extra_env=old_env
    )
    _git_plumbing(git_repo, ["update-ref", "refs/palaces/temp/old_r", old_c])
    assert gates.detect_palace_ghosting(git_repo, "old_r", "anything").passed


def test_gates_reference_tx_notes_and_dangling(tmp_path: Path) -> None:
    git_repo, objs = _make_bare_tx_repo(tmp_path)
    zero_oid = "0" * 40
    clean_c = objs["clean_commit"]
    _git_plumbing(git_repo, ["update-ref", "refs/wings/coding", clean_c])

    info_dir = git_repo / "info"
    info_dir.mkdir(exist_ok=True)
    (info_dir / "cortex_ref_tx.lock").write_text("1", encoding="utf-8")

    assert gates._validate_notes_update(git_repo, "deadbeef" * 5, {clean_c}) is not None
    good_note_blob = _git_plumbing(
        git_repo,
        ["hash-object", "-w", "--stdin"],
        input_text="T:a<->b|methodological|obj|w=0.9\n",
    )
    dangling_tree = _git_plumbing(
        git_repo, ["mktree"], input_text=f"100644 blob {good_note_blob}\t{'a' * 40}\n"
    )
    dangling_c = _git_plumbing(git_repo, ["commit-tree", dangling_tree, "-m", "dangling note"])
    dangling_v = gates.evaluate_reference_transaction(
        git_repo, "prepared", [(zero_oid, dangling_c, "refs/notes/tunnels")]
    )
    assert not dangling_v.passed and "DANGLING_NOTE_TARGET" in dangling_v.reasons[0]

    bad_note_tree = _git_plumbing(
        git_repo, ["mktree"], input_text=f"100644 blob {objs['secret_blob']}\t{clean_c}\n"
    )
    bad_note_c = _git_plumbing(git_repo, ["commit-tree", bad_note_tree, "-m", "pii note"])
    assert (
        gates.evaluate_reference_transaction(
            git_repo, "prepared", [(zero_oid, bad_note_c, "refs/notes/tunnels")]
        ).exit_code
        == EXIT_GATE0_BLOCK
    )

    bad_fmt_blob = _git_plumbing(
        git_repo, ["hash-object", "-w", "--stdin"], input_text='{"json": true}\n'
    )
    bad_fmt_tree = _git_plumbing(
        git_repo, ["mktree"], input_text=f"100644 blob {bad_fmt_blob}\t{clean_c}\n"
    )
    bad_fmt_c = _git_plumbing(git_repo, ["commit-tree", bad_fmt_tree, "-m", "json note"])
    assert (
        gates.evaluate_reference_transaction(
            git_repo, "prepared", [(zero_oid, bad_fmt_c, "refs/notes/tunnels")]
        ).exit_code
        == EXIT_FILTER_OR_CAUSAL_BLOCK
    )

    good_note_tree = _git_plumbing(
        git_repo, ["mktree"], input_text=f"100644 blob {good_note_blob}\t{clean_c}\n"
    )
    good_note_c = _git_plumbing(git_repo, ["commit-tree", good_note_tree, "-m", "good note"])
    assert gates.evaluate_reference_transaction(
        git_repo, "prepared", [(zero_oid, good_note_c, "refs/notes/workers/w1")]
    ).passed


def test_models_codecs_roundtrip_and_errors() -> None:
    tunnel = TunnelEdge(
        src_sha="abc\n123|x",
        dst_sha="def456",
        hall=HallType.FORMAL_ISOMORPHISM,
        boundary_object="shared\r|obj",
        weight=0.77,
        direction="",
        epistemic_tier=EpistemicTier.INFERRED,
        pheromone=2.5,
        created_at="2026-01-01T00:00:00Z",
    )
    t_dec = models.decode_tunnel_note(models.encode_tunnel_note(tunnel))
    assert t_dec.src_sha == "abc 123/x"
    assert t_dec.boundary_object == "shared /obj"
    assert t_dec.direction == "bi"
    assert t_dec.hall == HallType.FORMAL_ISOMORPHISM
    assert t_dec.epistemic_tier == EpistemicTier.INFERRED
    assert t_dec.weight == pytest.approx(0.77)
    assert t_dec.pheromone == pytest.approx(2.5)
    assert t_dec.created_at == "2026-01-01T00:00:00Z"

    fsrs = FSRSState(
        sha="sha1",
        difficulty=4.2,
        stability=8.5,
        reps=3,
        lapses=1,
        last_review="2026-02-01",
        target_retention=0.88,
    )
    assert models.decode_fsrs_note(models.encode_fsrs_note(fsrs)) == fsrs

    bt_null = BitemporalTriple(
        subject="s", predicate="p", obj="o", valid_from="2026-01-01", tx_at="2026-01-02"
    )
    assert models.decode_bitemporal_note(
        models.encode_bitemporal_note(bt_null), note_sha="n1"
    ) == BitemporalTriple(
        subject="s",
        predicate="p",
        obj="o",
        valid_from="2026-01-01",
        valid_to=None,
        superseded_by=None,
        tx_at="2026-01-02",
        note_sha="n1",
    )
    bt_full = BitemporalTriple(
        subject="s",
        predicate="p",
        obj="o",
        valid_from="2026-01-01",
        valid_to="2026-03-01",
        superseded_by="sha2",
        tx_at="2026-01-02",
    )
    assert models.decode_bitemporal_note(models.encode_bitemporal_note(bt_full)) == bt_full

    epi = EpigeneticMark(
        sha="sha1",
        state=EpigeneticState.METHYLATED,
        slot_tag="slot_2",
        weight=0.4,
        updated_at="ts1",
    )
    assert models.decode_epigenetic_note(models.encode_epigenetic_note(epi)) == epi

    zeig = ZeigarnikLoop(
        sha="sha1", status=ZeigarnikStatus.PARKED, tension=0.9, schema_mismatch=2, updated_at="ts2"
    )
    assert models.decode_zeigarnik_note(models.encode_zeigarnik_note(zeig)) == zeig

    p_line = models.encode_pheromone_note("a1", "b2", 1.25, 7, "2026-05-01")
    p_src, p_dst, p_tau, p_hits, p_last = models.decode_pheromone_note(p_line)
    assert (p_src, p_dst, p_hits, p_last) == ("a1", "b2", 7, "2026-05-01")
    assert p_tau == pytest.approx(1.25)

    wund = WunderkammerAnomaly(
        sha="w1",
        paradigm="kuhn",
        weight=0.65,
        status="open",
        domain="coding",
        summary="anomalous loop",
        created_at="ts3",
    )
    assert models.decode_wunderkammer_note(models.encode_wunderkammer_note(wund)) == wund

    invalid_samples: list[tuple[Any, str]] = [
        (
            models.decode_tunnel_note,
            "T:a<->b\n|methodological|x|w=1|dir=bi|tier=verified|pheromone=1",
        ),
        (
            models.decode_tunnel_note,
            "X:a<->b|methodological|x|w=1|dir=bi|tier=verified|pheromone=1",
        ),
        (models.decode_tunnel_note, "T:ab|methodological|x|w=1|dir=bi|tier=verified|pheromone=1"),
        (
            models.decode_tunnel_note,
            "T:a<->b|methodological|x|badkv|dir=bi|tier=verified|pheromone=1",
        ),
        (
            models.decode_tunnel_note,
            "T:a<->b|methodological|x|dir=bi|tier=verified|pheromone=1|extra=1",
        ),
        (
            models.decode_tunnel_note,
            "T:a<->b|methodological|x|w=nan|dir=bi|tier=verified|pheromone=1",
        ),
        (models.decode_fsrs_note, "F:a|D=1"),
        (models.decode_bitemporal_note, "B:a|p|o"),
        (models.decode_epigenetic_note, "E:a|state=poised"),
        (models.decode_zeigarnik_note, "Z:a|status=open"),
        (models.decode_pheromone_note, "P:ab|tau=1|hits=1|last=t"),
        (models.decode_wunderkammer_note, "W:a|paradigm=p"),
    ]
    for fn, bad_line in invalid_samples:
        with pytest.raises(ValueError):
            fn(bad_line)


def test_models_responses_and_dataclasses() -> None:
    assert models._as_dict(["not", "dict"]) == {}
    assert models._coerce_float("bad", None, "3.25", default=9.0) == pytest.approx(3.25)
    assert models._coerce_float("bad", default=9.0) == pytest.approx(9.0)

    idea_direct = IdeaDiamondResult.from_response(
        {
            "dossier": {
                "p0_passport": {"id": "ID-9", "title": "Orbital", "domain": "science"},
                "p4_fire_filters": {"verdict": "HOLD"},
                "p12_mcda": {"base_score": "84.5"},
                "p13_roi": {"expected_roi_pct": 210},
                "p12_quipu_seal": {"root_hash": "qk99"},
            }
        }
    )
    assert idea_direct.idea_id == "ID-9"
    assert idea_direct.verdict == "HOLD"
    assert idea_direct.mcda_base == pytest.approx(84.5)
    assert idea_direct.roi_pct == pytest.approx(210.0)
    assert idea_direct.quipu_knot == "qk99"

    batch = BatchDiamondResult.from_response(
        {
            "batch": {
                "batch_id": "B-7",
                "dossiers": [idea_direct, {"idea_id": "ID-10", "title": "T2"}],
                "portfolio_ranking": [{"idea_id": "ID-9", "rank": 1}],
                "quipu_seal": {"seal": "ok"},
            }
        }
    )
    assert batch.batch_id == "B-7"
    assert len(batch.dossiers) == 2

    cap = OperadCapsule(
        schema="s",
        format="f",
        version="0.2",
        capsule_id="c1",
        domain="coding",
        max_taint=TaintLevel.T1,
        nodes=[{"n": 1}],
        wires=[],
        metadata={},
        attestation={"k": "v"},
    )
    assert cap.to_dict()["max_taint"] == "T1"
    mve = MveSuiteReport(
        ok=True, verdict="MVE_PASS", probes={}, omni_epic={}, quipu_seal={"a": "b"}
    )
    assert mve.to_dict()["verdict"] == "MVE_PASS"
    assert AttractorSpec(attractor_id="a", title="t", query_text="q").priority == 1
    assert (
        CaptainLogEntry(
            epoch_id="e1",
            locus_index=1,
            drift_hops=0,
            token_reserve_pct=90.0,
            summary="s",
            wing_tip_sha="0",
        ).quintus_verified
        is False
    )
    assert (
        FocusSlotState(
            slot=1, ref_name="refs/focus/slot_1", wing="coding", room="r", index_file="i"
        ).slot
        == 1
    )
    assert (
        SearchHit(
            sha="s",
            wing="coding",
            room="r",
            hall="evidentiary",
            score=1.0,
            bm25=0.5,
            trigram=0.2,
            anchor_overlap=0.1,
            ppr_score=0.1,
            fsrs_urgency=0.1,
            snippet="hi",
        ).verbatim_loaded
        is False
    )
    assert GateVerdict(passed=True, exit_code=EXIT_OK).smt_status == "SAT"
    assert SAEProfile.AGUDEZA.value == "agudeza"
    assert BrainstormMode.LLULL.value == "llull"
    gb_err = GateBlockedError("g", exit_code=EXIT_GATE0_BLOCK)
    assert gb_err.exit_code == EXIT_GATE0_BLOCK and str(gb_err) == "g"
    cap_err = CapacityError("c")
    assert cap_err.exit_code == EXIT_WIP_LIMIT and str(cap_err) == "c"
    causal_err = CausalBlockError("x")
    assert causal_err.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK and str(causal_err) == "x"
    gw_err = GatewayClientError(422, "err", problem={"title": "bad"})
    assert gw_err.status == 422 and str(gw_err) == "err" and gw_err.problem == {"title": "bad"}
    git_err = GitCortexError("e")
    assert git_err.exit_code == EXIT_INVALID_ARGS and str(git_err) == "e"


def test_gates_palace_and_note_blob_strict_verdicts(tmp_path: Path) -> None:
    git_repo, objs = _make_bare_tx_repo(tmp_path)
    clean_c = objs["clean_commit"]
    secret_c = objs["secret_commit"]
    _git_plumbing(git_repo, ["update-ref", "refs/palaces/temp/r1", clean_c])

    pii_v = gates._validate_palace_update(git_repo, "refs/palaces/temp/r1", clean_c, secret_c)
    assert pii_v is not None and pii_v.passed is False and pii_v.exit_code == EXIT_GATE0_BLOCK
    assert any("GATE0_PII_OR_SECRET" in reason for reason in pii_v.reasons)

    plain_empty_reset = _git_plumbing(
        git_repo, ["commit-tree", gates._EMPTY_TREE_SHA, "-m", "plain commit"]
    )
    assert (
        gates._validate_palace_update(git_repo, "refs/palaces/temp/r1", clean_c, plain_empty_reset)
        is None
    )
    msg_reset = _git_plumbing(
        git_repo,
        ["commit-tree", objs["clean_tree"], "-m", "alpha memory clean\n\nEMPTY_ROOM_RESET\n"],
    )
    assert (
        gates._validate_palace_update(git_repo, "refs/palaces/temp/r1", clean_c, msg_reset) is None
    )
    colliding = _git_plumbing(
        git_repo, ["commit-tree", objs["clean_tree"], "-m", "alpha memory clean"]
    )
    ghost_v = gates._validate_palace_update(git_repo, "refs/palaces/temp/r1", clean_c, colliding)
    assert ghost_v is not None and ghost_v.passed is False
    assert ghost_v.exit_code == EXIT_GHOSTING_COOLDOWN

    old_env = {
        "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
        "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
    }
    old_c = _git_plumbing(
        git_repo, ["commit-tree", objs["clean_tree"], "-m", "old commit"], extra_env=old_env
    )
    _git_plumbing(git_repo, ["update-ref", "refs/palaces/temp/old_r", old_c])
    assert (
        gates._validate_palace_update(git_repo, "refs/palaces/temp/old_r", old_c, colliding) is None
    )

    assert gates._validate_note_blob("   \nT:a<->b|methodological|obj|w=0.9\n\n") is None
    nb_pii = gates._validate_note_blob(objs["secret_text"])
    assert nb_pii is not None and nb_pii.passed is False and nb_pii.exit_code == EXIT_GATE0_BLOCK
    assert nb_pii.reasons
    nb_bad = gates._validate_note_blob('  \n{"bad": 1}\n')
    assert nb_bad is not None and nb_bad.passed is False
    assert nb_bad.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK
    assert nb_bad.reasons == [
        "NOTE_JSON_FORBIDDEN",
        "NOTE_MISSING_PIPE_DELIMITER",
        "NOTE_INVALID_PREFIX",
    ]


def test_gates_inspect_commit_payload_pii_branches(tmp_path: Path) -> None:
    git_repo, objs = _make_bare_tx_repo(tmp_path)
    zero_oid = "0" * 40

    aws_msg = _synth_secret("commit aws AKIA", "IOSFODNN7EXAMPLE")
    msg_only_c = _git_plumbing(git_repo, ["commit-tree", objs["clean_tree"], "-m", aws_msg])
    assert gates._inspect_commit_payload_pii(git_repo, zero_oid, msg_only_c) == [
        "GATE0_PII_OR_SECRET:aws_access_key"
    ]

    mixed_tree = _git_plumbing(
        git_repo,
        ["mktree"],
        input_text=(
            f"100644 blob {objs['secret_blob']}\tsecret.txt\n"
            f"100644 blob {objs['clean_blob']}\tclean.txt\n"
        ),
    )
    mixed_c = _git_plumbing(git_repo, ["commit-tree", mixed_tree, "-m", aws_msg])
    assert gates._inspect_commit_payload_pii(git_repo, zero_oid, mixed_c) == [
        "GATE0_PII_OR_SECRET:aws_access_key",
        "GATE0_PII_OR_SECRET:private_key",
    ]

    clean2_blob = _git_plumbing(
        git_repo, ["hash-object", "-w", "--stdin"], input_text="second clean file\n"
    )
    unchanged_secret_tree = _git_plumbing(
        git_repo,
        ["mktree"],
        input_text=(
            f"100644 blob {objs['secret_blob']}\tsecret.txt\n"
            f"100644 blob {clean2_blob}\tclean2.txt\n"
        ),
    )
    unchanged_secret_c = _git_plumbing(
        git_repo, ["commit-tree", unchanged_secret_tree, "-m", "clean delta commit"]
    )
    assert (
        gates._inspect_commit_payload_pii(git_repo, objs["secret_commit"], unchanged_secret_c) == []
    )
    assert gates._inspect_commit_payload_pii(git_repo, "deadbeef" * 5, objs["secret_commit"]) == [
        "GATE0_PII_OR_SECRET:private_key"
    ]


def test_models_from_response_precedence_and_defaults() -> None:
    empty_idea = IdeaDiamondResult.from_response({})
    assert empty_idea.idea_id == "CORTEX-IDEA"
    assert empty_idea.title == ""
    assert empty_idea.domain == "creativity"
    assert empty_idea.verdict == "GREEN_LIGHT"
    assert empty_idea.mcda_base == 0.0
    assert empty_idea.roi_pct == 0.0
    assert empty_idea.quipu_knot == ""
    assert empty_idea.markdown == ""
    assert empty_idea.kernel_metadata == {}

    top_idea = IdeaDiamondResult.from_response(
        {
            "idea_id": "TOP-1",
            "title": "Top Title",
            "domain": "coding",
            "verdict": "PASS",
            "mcda_base": "91.2",
            "roi_pct": 150,
            "quipu_knot": "top-knot",
            "markdown": "# Top",
            "kernel_metadata": {"k": 1},
            "dossier": {"id": "LOW", "title": "Low", "domain": "architecture"},
        }
    )
    assert top_idea.idea_id == "TOP-1"
    assert top_idea.title == "Top Title"
    assert top_idea.domain == "coding"
    assert top_idea.verdict == "PASS"
    assert top_idea.mcda_base == pytest.approx(91.2)
    assert top_idea.roi_pct == pytest.approx(150.0)
    assert top_idea.quipu_knot == "top-knot"
    assert top_idea.markdown == "# Top"
    assert top_idea.kernel_metadata == {"k": 1}

    mid_idea = IdeaDiamondResult.from_response(
        {
            "dossier": {
                "idea_id": "MID-1",
                "title": "Mid",
                "domain": "science",
                "verdict": "WARN",
                "mcda_base": 77.0,
                "roi_pct": 88.0,
                "quipu_knot": "mid-knot",
            }
        }
    )
    assert (mid_idea.idea_id, mid_idea.title, mid_idea.domain, mid_idea.verdict) == (
        "MID-1",
        "Mid",
        "science",
        "WARN",
    )
    assert mid_idea.quipu_knot == "mid-knot"

    knot_idea = IdeaDiamondResult.from_response(
        {
            "dossier": {
                "id": "DOS-1",
                "p5_mcda_sensitivity": {"verdict": "GO", "mcda_base": 82.0},
                "p6_roi_effectuation": {"roi_pct": 120.0},
                "p12_quipu_seal": {"knot_hash": "kh1"},
            }
        }
    )
    assert knot_idea.idea_id == "DOS-1"
    assert knot_idea.verdict == "GO"
    assert knot_idea.mcda_base == pytest.approx(82.0)
    assert knot_idea.roi_pct == pytest.approx(120.0)
    assert knot_idea.quipu_knot == "kh1"

    p0_only = IdeaDiamondResult.from_response(
        {
            "dossier": {
                "p0_passport": {"id": "P0-1", "title": "P0 Title", "domain": "architecture"},
                "p12_quipu_seal": {"quipu_knot": "qk-direct"},
                "kernel_meta": {"meta_v": 2},
            }
        }
    )
    assert p0_only.idea_id == "P0-1"
    assert p0_only.title == "P0 Title"
    assert p0_only.domain == "architecture"
    assert p0_only.quipu_knot == "qk-direct"
    assert p0_only.kernel_metadata == {"meta_v": 2}

    empty_batch = BatchDiamondResult.from_response({})
    assert empty_batch.batch_id == "CORTEX-BATCH-001"
    assert empty_batch.count == 0 and empty_batch.pass_count == 0
    assert empty_batch.mean_mcda == 0.0 and empty_batch.portfolio_qd_score == 0.0
    assert empty_batch.dossiers == [] and empty_batch.markdown == ""


def test_gates_remember_gate_all_fields_and_smt(tmp_path: Path) -> None:
    git_repo, objs = _make_bare_tx_repo(tmp_path)
    bridge = rust_bridge.RustBridge(force_fallback=True)
    base_clean = DrawerRecord(
        drawer_id="d0", wing="codebase", hall=HallType.EVIDENTIARY, room="r1", content="clean"
    )
    ok_def = gates.evaluate_remember_gate(git_repo, base_clean, bridge=bridge, total_core_count=0)
    assert ok_def.passed is True and ok_def.exit_code == EXIT_OK
    assert ok_def.reasons == [] and ok_def.smt_status == "SAT"
    assert ok_def.conflict_core == [] and ok_def.q_violations == []

    pii_drawers = [
        DrawerRecord(
            drawer_id="dp1",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="r1",
            content="ok",
            aaak_cue=objs["secret_text"],
        ),
        DrawerRecord(
            drawer_id="dp2",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="r1",
            content="ok",
            why_link=objs["secret_text"],
        ),
        DrawerRecord(
            drawer_id="dp3",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="r1",
            content="ok",
            transfer_question=objs["secret_text"],
        ),
    ]
    for drawer_pii in pii_drawers:
        v_pii = gates.evaluate_remember_gate(git_repo, drawer_pii, bridge=bridge)
        assert v_pii.passed is False and v_pii.exit_code == EXIT_GATE0_BLOCK and v_pii.reasons

    v_tin = gates.evaluate_remember_gate(
        git_repo, base_clean, bridge=bridge, require_tinbergen=True
    )
    assert v_tin.passed is False and "TINBERGEN_MISSING:Mechanism" in v_tin.reasons
    assert "Q.6:missing_why_link" in v_tin.q_violations

    v_empty = gates.evaluate_remember_gate(
        git_repo,
        DrawerRecord(
            drawer_id="de", wing="coding", hall=HallType.EVIDENTIARY, room="r1", content=""
        ),
        bridge=bridge,
        speculative_count=1,
        total_core_count=0,
    )
    assert v_empty.passed is False and v_empty.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK
    assert "Q.2:empty_content" in v_empty.q_violations
    assert any("BARBELL_RATIO_EXCEEDED" in r for r in v_empty.reasons)

    v_slots = gates.evaluate_remember_gate(git_repo, base_clean, bridge=bridge, active_slots=4)
    assert v_slots.passed is True
    v_over = gates.evaluate_remember_gate(git_repo, base_clean, bridge=bridge, active_slots=5)
    assert v_over.passed is False and v_over.exit_code == EXIT_WIP_LIMIT
    assert v_over.smt_status == "UNSAT" and v_over.conflict_core == ["cowan_4_slots"]

    _git_plumbing(git_repo, ["config", "--bool", "core.splitIndex", "true"])
    _git_plumbing(git_repo, ["config", "--bool", "index.sparse", "true"])
    v_smt = gates.evaluate_remember_gate(git_repo, base_clean, bridge=bridge)
    assert v_smt.passed is False and v_smt.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK
    assert v_smt.smt_status == "UNSAT"


def test_gates_focus_notes_and_single_ref_strict(tmp_path: Path) -> None:
    git_repo, objs = _make_bare_tx_repo(tmp_path)
    zero_oid = "0" * 40
    clean_c = objs["clean_commit"]
    secret_c = objs["secret_commit"]

    for slot_ref in ("ref:refs/focus/slot_0", "ref:refs/focus/slot_5", "ref:refs/focus/bad"):
        vf = gates._validate_focus_ref("refs/focus/active", slot_ref, False, set())
        assert vf is not None and vf.passed is False and vf.exit_code == EXIT_WIP_LIMIT
        assert vf.reasons == [f"COWAN_ACTIVE_TARGET_INVALID:{slot_ref.removeprefix('ref:')}"]
    for ok_ref in ("ref:refs/focus/slot_1", "ref:refs/focus/slot_4", "ref:refs/focus/slot_9"):
        is_del = ok_ref.endswith("slot_9")
        assert gates._validate_focus_ref("refs/focus/active", ok_ref, is_del, set()) is None
    assert gates._validate_focus_ref("refs/focus/active", clean_c, False, set()) is None
    v_bad_focus = gates._validate_focus_ref("refs/focus/bogus", clean_c, False, set())
    assert v_bad_focus is not None and v_bad_focus.passed is False
    assert v_bad_focus.exit_code == EXIT_WIP_LIMIT
    assert v_bad_focus.reasons == ["COWAN_SLOT_INVALID_NAME:refs/focus/bogus"]

    v_prot_del = gates._validate_single_ref_update(
        git_repo, clean_c, zero_oid, "refs/wings/protected/main", set(), set()
    )
    assert v_prot_del is not None and v_prot_del.passed is False
    assert v_prot_del.exit_code == EXIT_GATE0_BLOCK
    assert v_prot_del.reasons == ["PROTECTED_REF_BLOCKED:refs/wings/protected/main"]
    assert (
        gates._validate_single_ref_update(
            git_repo, clean_c, zero_oid, "refs/palaces/temp/r1", set(), set()
        )
        is None
    )
    assert (
        gates._validate_single_ref_update(
            git_repo, zero_oid, clean_c, "refs/wings/coding", set(), set()
        )
        is None
    )
    assert (
        gates._validate_single_ref_update(
            git_repo, zero_oid, secret_c, "refs/heads/main", set(), set()
        )
        is None
    )
    for prefix in ("refs/wunderkammer/a", "refs/attractors/a", "refs/autobiography/a"):
        vw = gates._validate_single_ref_update(git_repo, zero_oid, secret_c, prefix, set(), set())
        assert vw is not None and vw.passed is False and vw.exit_code == EXIT_GATE0_BLOCK

    bad_notes = gates._validate_notes_update(git_repo, "deadbeef" * 5, {clean_c})
    assert bad_notes is not None and bad_notes.passed is False
    assert bad_notes.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK
    assert bad_notes.reasons == [f"NOTES_TREE_UNREADABLE:{'deadbeef' * 5}"]

    note_blob = _git_plumbing(
        git_repo, ["hash-object", "-w", "--stdin"], input_text="T:a<->b|methodological|obj|w=0.9\n"
    )
    fanout_sub = _git_plumbing(
        git_repo, ["mktree"], input_text=f"100644 blob {note_blob}\t{clean_c[2:]}\n"
    )
    fanout_root = _git_plumbing(
        git_repo,
        ["mktree"],
        input_text=f"040000 tree {fanout_sub}\t{clean_c[:2]}\n100644 blob {note_blob}\tREADME.md\n",
    )
    fanout_c = _git_plumbing(git_repo, ["commit-tree", fanout_root, "-m", "fanout note"])
    assert gates._validate_notes_update(git_repo, fanout_c, {clean_c}) is None
    dangling_fan = gates._validate_notes_update(git_repo, fanout_c, set())
    assert dangling_fan is not None and dangling_fan.passed is False
    assert dangling_fan.exit_code == EXIT_FILTER_OR_CAUSAL_BLOCK
    assert dangling_fan.reasons == [f"DANGLING_NOTE_TARGET:{clean_c}"]
