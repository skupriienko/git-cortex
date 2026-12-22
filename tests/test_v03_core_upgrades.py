"""Comprehensive self-tests for git-cortex v0.3.0 W_core upgrades (GC3-P0-1..6, GC3-P1-1)."""

from __future__ import annotations

import json
import time
from pathlib import Path

from git_cortex.cache import (
    _DENSE_ENCODER,
    add_entity,
    add_triple,
    invalidate,
    invalidate_triple,
    open_readonly_cache,
    query_entity,
    query_hybrid_walk,
    rebuild_cache,
    resolve_cache_path,
    timeline,
)
from git_cortex.gates import evaluate_remember_gate, install_hooks
from git_cortex.models import DrawerRecord, HallType, TunnelEdge, encode_tunnel_note
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import CONCEPT_ANCHORS_UK_EN, RustBridge, extract_concept_anchors


def _git(repo: Path, *args: str) -> str:
    prefix = (
        ["-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
        if args and args[0] in {"commit", "tag"}
        else []
    )
    return GitPlumbing(repo, use_reftable=False).run_git([*prefix, *args]).stdout.strip()


def test_gc3_p0_1_bilingual_anchors_and_dense_paraphrase_recall(tmp_path: Path) -> None:
    """GC3-P0-1 & GC3-P1-1: >=500 UK/EN stem pairs, W3a >= 0.80, W1a >= 0.90."""
    unique_ids = set(CONCEPT_ANCHORS_UK_EN.values())
    assert len(unique_ids) >= 500, f"Expected >=500 concept IDs, got {len(unique_ids)}"

    pl = GitPlumbing(tmp_path / "repo", use_reftable=False)
    pl.init_cortex_repo(preset="coding")

    # W1a: zero-overlap English paraphrases
    paraphrase_pairs = [
        (
            "p1",
            "I attend evening yoga classes at the downtown studio every Tuesday.",
            "vinyasa studio schedule",
        ),
        (
            "p2",
            "Bought a heavy duty stand mixer for baking sourdough bread.",
            "kitchen appliance for baking",
        ),
        (
            "p3",
            "Purchased waterproof hiking boots before the Carpathian trek.",
            "trail footwear for mountains",
        ),
        (
            "p4",
            "Adopted a golden retriever puppy from the local shelter.",
            "dog adoption from animal rescue",
        ),
        (
            "p5",
            "Scheduled an annual dental cleaning with Dr. Smith next Friday.",
            "teeth checkup appointment",
        ),
        (
            "p6",
            "Installed a programmable thermostat to cut winter heating bills.",
            "smart home temperature control",
        ),
        (
            "p7",
            "Brewed single-origin Ethiopian espresso in a French press.",
            "morning coffee preparation",
        ),
        ("p8", "Booked a round-trip train ticket from Kyiv to Lviv.", "railway travel reservation"),
        ("p9", "Replaced the worn brake pads on my mountain bike.", "bicycle maintenance repair"),
        (
            "p10",
            "Subscribed to a cloud backup service for family photographs.",
            "online photo storage",
        ),
    ]
    # W3a: OOB UK/EN queries outside the original 70 neuroscience terms
    uk_en_pairs = [
        (
            "u1",
            "Investigated high network latency on the edge proxy cluster.",
            "затримка мережі проксі",
        ),
        (
            "u2",
            "Executed database schema rollback after failed migration.",
            "відкат схеми бази даних",
        ),
        (
            "u3",
            "Container crash caused by memory limit exceeded in worker.",
            "збій контейнера через ліміт пам'яті",
        ),
        (
            "u4",
            "Authentication error due to expired JWT token signature.",
            "помилка автентифікації токен",
        ),
        (
            "u5",
            "Restored production snapshot from encrypted cloud backup.",
            "відновлення резервної копії",
        ),
    ]

    for doc_id, text, _ in paraphrase_pairs + uk_en_pairs:
        pl.commit_drawer(
            DrawerRecord(
                drawer_id=doc_id,
                wing="coding",
                hall=HallType.EVIDENTIARY,
                room="general",
                content=text,
                created_at="2026-12-01T10:00:00Z",
            )
        )

    rebuild_cache(pl, incremental=False)

    if _DENSE_ENCODER.available:
        w1a_hits = 0
        for doc_id, _, query in paraphrase_pairs:
            hits = query_hybrid_walk(pl.repo_path, query, top_k=5)
            if any(doc_id in h.snippet or doc_id == h.sha for h in hits) or any(
                paraphrase_pairs[int(doc_id[1:]) - 1][1][:30] in h.snippet for h in hits
            ):
                w1a_hits += 1
        assert w1a_hits / len(paraphrase_pairs) >= 0.90

    w3a_hits = 0
    for _, text, uk_query in uk_en_pairs:
        hits = query_hybrid_walk(pl.repo_path, uk_query, top_k=5)
        if any(text[:30] in h.snippet for h in hits):
            w3a_hits += 1
    assert w3a_hits / len(uk_en_pairs) >= 0.80


def test_gc3_p0_2_two_hop_ppr_not_drowned_by_simhash(tmp_path: Path) -> None:
    """GC3-P0-2: 2-hop PPR recall >= 0.95 even with zero lexical overlap on hop-2 target."""
    pl = GitPlumbing(tmp_path / "repo", use_reftable=False)
    pl.init_cortex_repo(preset="coding")

    sha_a, _ = pl.commit_drawer(
        DrawerRecord(
            drawer_id="node_a",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="graph",
            content="Alpha entry point: quantum flux capacitor calibration.",
        )
    )
    sha_b, _ = pl.commit_drawer(
        DrawerRecord(
            drawer_id="node_b",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="graph",
            content="Beta bridge node connecting calibration to final destination.",
        )
    )
    sha_c, _ = pl.commit_drawer(
        DrawerRecord(
            drawer_id="node_c",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="graph",
            content="Gamma target: completely disjoint vocabulary xylophone apricot.",
        )
    )
    # Add 20 unrelated noise drawers to ensure SimHash flooding would have drowned C
    for i in range(20):
        pl.commit_drawer(
            DrawerRecord(
                drawer_id=f"noise_{i}",
                wing="coding",
                hall=HallType.EVIDENTIARY,
                room="graph",
                content=f"Unrelated noise document number {i} about gardening and cooking.",
            )
        )

    pl.append_note_line(
        "refs/notes/tunnels",
        sha_a,
        encode_tunnel_note(
            TunnelEdge(
                src_sha=sha_a,
                dst_sha=sha_b,
                hall=HallType.EVIDENTIARY,
                boundary_object="calibrat-bridge",
                weight=0.95,
            )
        ),
    )
    pl.append_note_line(
        "refs/notes/tunnels",
        sha_b,
        encode_tunnel_note(
            TunnelEdge(
                src_sha=sha_b,
                dst_sha=sha_c,
                hall=HallType.EVIDENTIARY,
                boundary_object="bridge-target",
                weight=0.95,
            )
        ),
    )
    rebuild_cache(pl, incremental=False, enable_qvec=True)

    hits = query_hybrid_walk(
        pl.repo_path,
        "quantum flux capacitor calibration",
        seed_sha=sha_a,
        hops=2,
        top_k=5,
        bridge=RustBridge(force_fallback=True),
    )
    hit_shas = [h.sha for h in hits]
    assert sha_c in hit_shas, f"2-hop target {sha_c} missing from top-5: {hit_shas}"


def test_gc3_p0_3_relative_temporal_offset_and_question_date(tmp_path: Path) -> None:
    """GC3-P0-3: Relative temporal offset parser + question_date boost hits W2a >= 0.90 R@1."""
    pl = GitPlumbing(tmp_path / "repo", use_reftable=False)
    pl.init_cortex_repo(preset="coding")

    # Identically themed temporal decoys
    pl.commit_drawer(
        DrawerRecord(
            drawer_id="decoy_old",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="ops",
            content="Deployed PostgreSQL cluster upgrade on 2026-01-10.",
            created_at="2026-01-10T10:00:00Z",
        )
    )
    pl.commit_drawer(
        DrawerRecord(
            drawer_id="target_4w",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="ops",
            content="Deployed PostgreSQL cluster upgrade on 2026-11-17.",
            created_at="2026-11-17T10:00:00Z",
        )
    )
    pl.commit_drawer(
        DrawerRecord(
            drawer_id="decoy_recent",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="ops",
            content="Deployed PostgreSQL cluster upgrade on 2026-12-14.",
            created_at="2026-12-14T10:00:00Z",
        )
    )
    rebuild_cache(pl, incremental=False)

    hits = query_hybrid_walk(
        pl.repo_path,
        "Which PostgreSQL cluster upgrade happened four weeks ago?",
        question_date="2026-12-15T10:00:00Z",
        top_k=3,
    )
    assert hits and "2026-11-17" in hits[0].snippet

    hits_yesterday = query_hybrid_walk(
        pl.repo_path,
        "What PostgreSQL cluster upgrade happened yesterday?",
        question_date="2026-12-15T10:00:00Z",
        top_k=3,
    )
    assert hits_yesterday and "2026-12-14" in hits_yesterday[0].snippet


def test_gc3_p0_4_bitemporal_entity_kg_parity(tmp_path: Path) -> None:
    """GC3-P0-4: entities + triples tables + add_entity/add_triple/query_entity/timeline."""
    pl = GitPlumbing(tmp_path / "repo", use_reftable=False)
    pl.init_cortex_repo(preset="coding")
    rebuild_cache(pl, incremental=False)

    ent = add_entity(pl.repo_path, "Alice", entity_type="person", properties={"team": "core"})
    assert ent["name"] == "Alice"

    add_triple(
        pl.repo_path,
        "Alice",
        "works_on",
        "ProjectV1",
        valid_from="2026-01-01T00:00:00Z",
        valid_to="2026-06-01T00:00:00Z",
    )
    add_triple(
        pl.repo_path,
        "Alice",
        "works_on",
        "ProjectV2",
        valid_from="2026-06-01T00:00:00Z",
    )

    as_of_mar = query_entity(pl.repo_path, "Alice", as_of="2026-03-15T00:00:00Z")
    assert [t["object"] for t in as_of_mar] == ["ProjectV1"]

    as_of_sep = query_entity(pl.repo_path, "Alice", as_of="2026-09-15T00:00:00Z")
    assert [t["object"] for t in as_of_sep] == ["ProjectV2"]

    tl = timeline(pl.repo_path, "Alice")
    assert [t["object"] for t in tl] == ["ProjectV1", "ProjectV2"]

    closed = invalidate_triple(
        pl.repo_path, "Alice", "works_on", "ProjectV2", valid_to="2026-12-01T00:00:00Z"
    )
    assert closed == 1
    assert query_entity(pl.repo_path, "Alice") == []

    # Survives full rebuild
    rebuild_cache(pl, incremental=False)
    assert len(timeline(pl.repo_path, "Alice")) == 2


def test_gc3_p0_5_incremental_diff_tree_and_checksum_parity(tmp_path: Path) -> None:
    """GC3-P0-5: Incremental diff-tree SQLite update matches full rebuild checksum and is fast."""
    pl = GitPlumbing(tmp_path / "repo", use_reftable=False)
    pl.init_cortex_repo(preset="coding")

    for i in range(50):
        pl.commit_drawer(
            DrawerRecord(
                drawer_id=f"d_{i}",
                wing="coding",
                hall=HallType.EVIDENTIARY,
                room="perf",
                content=f"Incremental cache test drawer {i} with SQLite diff-tree.",
            )
        )
    res_init = rebuild_cache(pl, incremental=False)
    assert res_init["drawer_count"] == 50

    pl.commit_drawer(
        DrawerRecord(
            drawer_id="d_50",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="perf",
            content="Delta drawer 50 added via diff-tree.",
        )
    )
    t0 = time.perf_counter()
    res_inc = rebuild_cache(pl, incremental=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert res_inc["rebuilt"] is True
    assert res_inc["incremental"] is True
    assert res_inc["delta_added"] == 1
    assert res_inc["drawer_count"] == 51
    inc_checksum = res_inc["checksum"]

    res_full = rebuild_cache(pl, incremental=False)
    assert res_full["checksum"] == inc_checksum
    assert elapsed_ms < 120.0


def test_gc3_p0_6_code_blob_staleness_detection(tmp_path: Path) -> None:
    """GC3-P0-6: SearchHit.stale detects when HEAD:<source_path> changed vs source_blob_sha."""
    repo = tmp_path / "repo"
    pl = GitPlumbing(repo, use_reftable=False)
    pl.init_cortex_repo(preset="coding")

    src_file = repo / "app.py"
    src_file.write_text("def greet():\n    return 'v1'\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-m", "add app.py v1")
    v1_blob = _git(repo, "rev-parse", "HEAD:app.py")

    pl.commit_drawer(
        DrawerRecord(
            drawer_id="app_doc",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="code",
            content="greet() in app.py returns 'v1'.",
            source_path="app.py",
            source_blob_sha=v1_blob,
        )
    )
    rebuild_cache(pl, incremental=False)

    fresh_hits = query_hybrid_walk(repo, "greet app.py", top_k=3)
    assert fresh_hits and fresh_hits[0].stale is False

    # Mutate app.py and commit v2
    src_file.write_text("def greet():\n    return 'v2'\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-m", "update app.py v2")

    stale_hits = query_hybrid_walk(repo, "greet app.py", top_k=3)
    assert stale_hits and stale_hits[0].stale is True


def test_gc3_p1_1_dynamic_wing_presets(tmp_path: Path) -> None:
    """GC3-P1-1: cortex_config.json preset controls dynamic vs strict_vsm wing validation."""
    dyn_repo = tmp_path / "dyn_repo"
    pl_dyn = GitPlumbing(dyn_repo, use_reftable=False)
    init_dyn = pl_dyn.init_cortex_repo(preset="coding")
    assert init_dyn["preset"] == "coding"
    assert init_dyn["wing_mode"] == "dynamic"
    cfg = json.loads((dyn_repo / ".git" / "info" / "cortex_config.json").read_text())
    assert cfg["wing_mode"] == "dynamic"

    verdict_ok = evaluate_remember_gate(
        dyn_repo,
        DrawerRecord(
            drawer_id="custom_1",
            wing="my_custom_team",
            hall=HallType.EVIDENTIARY,
            room="general",
            content="Custom wing allowed in dynamic mode.",
        ),
    )
    assert verdict_ok.passed

    strict_repo = tmp_path / "strict_repo"
    pl_strict = GitPlumbing(strict_repo, use_reftable=False)
    init_strict = pl_strict.init_cortex_repo()
    assert init_strict["preset"] == "strict"
    assert init_strict["wing_mode"] == "strict_vsm"

    verdict_bad = evaluate_remember_gate(
        strict_repo,
        DrawerRecord(
            drawer_id="custom_2",
            wing="my_custom_team",
            hall=HallType.EVIDENTIARY,
            room="general",
            content="Custom wing blocked in strict_vsm mode.",
        ),
    )
    assert not verdict_bad.passed
    assert "INVALID_WING:my_custom_team" in verdict_bad.reasons


def test_v031_w3b_multihop_12_seed_distractor_ranking(tmp_path: Path) -> None:
    """W3b: 2-hop tunnel target ranks into top-5 even with 12 partial OR-matched seeds."""
    pl = GitPlumbing(tmp_path / "repo_w3b", use_reftable=False)
    pl.init_cortex_repo(preset="coding")
    c_shas: list[str] = []
    for i in range(12):
        sha_a, _ = pl.commit_drawer(
            DrawerRecord(
                drawer_id=f"hop_a_{i:02d}",
                wing="coding",
                hall=HallType.EVIDENTIARY,
                room="hop_a",
                content=f"Root symptom anchoralpha_{i}: telemetry alarm omega_{i} triggered.",
            )
        )
        sha_b, _ = pl.commit_drawer(
            DrawerRecord(
                drawer_id=f"hop_b_{i:02d}",
                wing="science",
                hall=HallType.EVIDENTIARY,
                room="hop_b",
                content=f"Mediator_{i} linking batch to remediation vault.",
            )
        )
        sha_c, _ = pl.commit_drawer(
            DrawerRecord(
                drawer_id=f"hop_c_{i:02d}",
                wing="workflows",
                hall=HallType.EVIDENTIARY,
                room="hop_c",
                content=f"Verified fix procedure ZETA-{i}: rotate downstream TLS keybundle.",
            )
        )
        c_shas.append(sha_c)
        pl.append_note_line(
            "refs/notes/tunnels",
            sha_a,
            encode_tunnel_note(
                TunnelEdge(
                    src_sha=sha_a,
                    dst_sha=sha_b,
                    hall=HallType.EVIDENTIARY,
                    boundary_object=f"b1_{i}",
                    weight=0.95,
                )
            ),
        )
        pl.append_note_line(
            "refs/notes/tunnels",
            sha_b,
            encode_tunnel_note(
                TunnelEdge(
                    src_sha=sha_b,
                    dst_sha=sha_c,
                    hall=HallType.FORMAL_ISOMORPHISM,
                    boundary_object=f"b2_{i}",
                    weight=0.95,
                )
            ),
        )
    rebuild_cache(pl, incremental=False)
    hits = query_hybrid_walk(
        pl.repo_path,
        "anchoralpha_0 telemetry alarm omega_0",
        hops=2,
        top_k=5,
    )
    assert c_shas[0] in [h.sha for h in hits[:5]]


def test_v031_w2a_identical_text_distinct_timestamps(tmp_path: Path) -> None:
    """W2a: identical text at distinct timestamps is not deduplicated away & ranks #1."""
    pl = GitPlumbing(tmp_path / "repo_w2a", use_reftable=False)
    pl.init_cortex_repo(preset="coding")
    b_old, _ = pl.commit_drawer(
        DrawerRecord(
            drawer_id="arch_old",
            wing="workflows",
            hall=HallType.EVIDENTIARY,
            room="architecture_sync",
            content="Architecture sync decision: froze schema API contracts.",
            created_at="2026-10-14T12:00:00Z",
        )
    )
    b_exact, _ = pl.commit_drawer(
        DrawerRecord(
            drawer_id="arch_exact",
            wing="workflows",
            hall=HallType.EVIDENTIARY,
            room="architecture_sync",
            content="Architecture sync decision: froze schema API contracts.",
            created_at="2026-12-16T12:00:00Z",
        )
    )
    assert b_old != b_exact
    rebuild_cache(pl, incremental=False)
    conn = open_readonly_cache(resolve_cache_path(pl.repo_path))
    assert conn is not None
    try:
        count = int(conn.execute("SELECT COUNT(*) FROM drawers").fetchone()[0])
        assert count == 2
    finally:
        conn.close()

    hits = query_hybrid_walk(
        pl.repo_path,
        "What did we decide two days ago in architecture sync?",
        question_date="2026-12-18T12:00:00Z",
        top_k=5,
    )
    assert hits and hits[0].sha == b_exact


def test_v031_w4b_no_wing_tip_leak_and_auto_resolve_sha(tmp_path: Path) -> None:
    """W4b: auto-resolve HEAD:<source_path> and never leak wing-tip metadata onto prior drawers."""
    repo = tmp_path / "repo_w4b"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "app.py").write_text("def greet():\n    return 'v1'\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-m", "init app")

    pl = GitPlumbing(repo, use_reftable=False)
    pl.init_cortex_repo(preset="coding")
    b_unrel, _ = pl.commit_drawer(
        DrawerRecord(
            drawer_id="unrel_arch",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="arch",
            content="Unrelated architecture decision with zero code link.",
        )
    )
    b_linked, _ = pl.commit_drawer(
        DrawerRecord(
            drawer_id="linked_app",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="symbols",
            content="greet in app.py returns v1.",
            source_path="app.py",
        )
    )
    (repo / "app.py").write_text("def greet():\n    return 'v2'\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-m", "bump app")

    rebuild_cache(pl, incremental=False)
    unrel_hits = query_hybrid_walk(repo, "Unrelated architecture decision", top_k=3)
    linked_hits = query_hybrid_walk(repo, "greet app.py", top_k=3)
    assert unrel_hits and unrel_hits[0].sha == b_unrel and unrel_hits[0].stale is False
    assert linked_hits and linked_hits[0].sha == b_linked and linked_hits[0].stale is True


def test_v031_kg_invalidate_alias_and_date_only_as_of(tmp_path: Path) -> None:
    """KG parity: invalidate alias & date-only as_of matches same-day ISO valid_from."""
    pl = GitPlumbing(tmp_path / "repo_kg", use_reftable=False)
    pl.init_cortex_repo(preset="coding")
    rebuild_cache(pl, incremental=False)
    add_entity(pl.repo_path, "Alice", entity_type="person")
    add_entity(pl.repo_path, "Acme", entity_type="org")
    add_triple(pl.repo_path, "Alice", "works_at", "Acme", valid_from="2024-01-01T00:00:00Z")

    same_day = query_entity(pl.repo_path, "Alice", as_of="2024-01-01")
    assert len(same_day) == 1 and same_day[0]["object"] == "Acme"
    assert invalidate is invalidate_triple
    assert invalidate(pl.repo_path, "Alice", "works_at", "Acme", valid_to="2024-06-01") == 1


def test_v031_hook_rust_fast_path_and_w3a_inflected_stems(tmp_path: Path) -> None:
    """Hook uses git-cortex-rs --hook when binary exists & W3a inflected stems match."""
    pl = GitPlumbing(tmp_path / "repo_hook", use_reftable=False)
    pl.init_cortex_repo(preset="coding")
    hooks = install_hooks(pl.repo_path)
    hook_text = hooks["reference-transaction"].read_text(encoding="utf-8")
    _rb = RustBridge()
    has_rust_bin = _rb.binary_path is not None
    _rb.close()
    if has_rust_bin:
        assert "--hook" in hook_text

    assert 1_000_413 in extract_concept_anchors("звірка рахунків та податкової звітності")
    assert 1_000_469 in extract_concept_anchors("перевірки бібліографічних посилань")
