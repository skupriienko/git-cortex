"""Git 2.98 & Git 3.0+ readiness, SHA-256, reftable, bare explicit & resilience tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from git_cortex.cache import query_hybrid_walk, rebuild_cache, resolve_cache_path
from git_cortex.cli import main as cli_main
from git_cortex.compat import (
    audit_git3_readiness,
    detect_git_version,
    migrate_ref_storage_to_reftable,
    migrate_vault_to_git3,
    parse_git_version,
)
from git_cortex.gates import detect_palace_ghosting
from git_cortex.migrators import mine_sources
from git_cortex.models import (
    AttractorSpec,
    CaptainLogEntry,
    DrawerRecord,
    EpigeneticMark,
    EpigeneticState,
    FSRSState,
    GitCortexError,
    HallType,
    TunnelEdge,
    encode_epigenetic_note,
    encode_fsrs_note,
    encode_tunnel_note,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.sleep import quintus_celestial_fix, run_sleep_consolidation


def test_parse_and_detect_git_version() -> None:
    assert parse_git_version("git version 2.53.0") == (2, 53, 0)
    assert parse_git_version("git version 2.98.0.windows.1") == (2, 98, 0)
    assert parse_git_version("git version 3.0.0") == (3, 0, 0)
    assert parse_git_version("unknown") == (0, 0, 0)

    info = detect_git_version()
    assert info["major"] >= 2
    assert info["supports_sha256"] is True
    assert info["supports_reftable"] is True


def _verify_sha256_gates_and_mining(plumbing: GitPlumbing, repo: Path, tmp_path: Path) -> None:
    empty_tree = plumbing.run_git(["mktree"], stdin_text="").stdout.strip()
    assert len(empty_tree) == 64
    reset_commit = plumbing.run_git(
        ["commit-tree", empty_tree], stdin_text="reset\n"
    ).stdout.strip()
    plumbing._cas_update_ref("refs/palaces/temp/route-sha256", reset_commit, None)  # noqa: SLF001
    verdict = detect_palace_ghosting(repo, "route-sha256", "unrelated quantum topic")
    assert verdict.passed is True

    sample_src = tmp_path / "sample_code"
    sample_src.mkdir()
    src_text = "def hello() -> str:\n    return 'git3'\n"
    (sample_src / "engine.py").write_text(src_text, encoding="utf-8")
    mine_res = mine_sources([str(sample_src)], repo, preset="coding")
    assert mine_res["ok"] is True

    audit = audit_git3_readiness(plumbing)
    assert audit["ready_for_git3"] is True
    assert audit["git3_native_defaults"] is True
    assert audit["oid_hex_length"] == 64
    assert audit["issues"] == []


def test_full_sha256_reftable_git3_lifecycle(tmp_path: Path) -> None:
    repo = tmp_path / "git3_sha256_vault"
    plumbing = GitPlumbing(repo, use_reftable=True, object_format="sha256")
    try:
        init_res = plumbing.init_cortex_repo(preset="coding", object_format="sha256")
        assert init_res["ok"] is True
        assert init_res["object_format"] == "sha256"
        assert init_res["ref_storage"] == "reftable"
        assert plumbing.object_format == "sha256"

        # Commit single drawer and batch drawers -> 64-hex SHA-256 OIDs throughout
        d1 = DrawerRecord(
            drawer_id="git3_sha256_anchor",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="plumbing",
            content="Git 3.0 uses SHA-256 64-hex object IDs and reftable reference storage.",
            aaak_cue="GIT3:SHA256:REFTABLE",
            created_at="2026-12-22T11:00:00Z",
        )
        d2 = DrawerRecord(
            drawer_id="git298_connectivity",
            wing="coding",
            hall=HallType.METHODOLOGICAL,
            room="plumbing",
            content="Git 2.98 incremental transfer.connectivityCheck=auto accelerates pushes.",
            aaak_cue="GIT298:CONNECTIVITY",
            created_at="2026-12-22T11:01:00Z",
        )
        blob1, commit1 = plumbing.commit_drawer(d1)
        assert len(blob1) == 64
        assert len(commit1) == 64

        batch_out = plumbing.commit_drawers_batch([d2])
        blob2, commit2 = batch_out[0]
        assert len(blob2) == 64
        assert len(commit2) == 64

        # Verbatim blob retrieval from INDEX.aaak blob SHA proves SHA-256 OID match
        blobs = plumbing.cat_file_batch([blob1, blob2])
        assert blob1 in blobs and blob2 in blobs
        assert b"SHA-256 64-hex" in blobs[blob1]

        # Link tunnel + FSRS notes on 64-hex OIDs
        edge = TunnelEdge(
            src_sha=blob1,
            dst_sha=blob2,
            hall=HallType.FORMAL_ISOMORPHISM,
            boundary_object="git3_readiness",
            weight=0.92,
            created_at="2026-12-22T11:02:00Z",
        )
        plumbing.append_note_line("refs/notes/tunnels", blob1, encode_tunnel_note(edge))
        plumbing.append_note_line(
            "refs/notes/fsrs",
            blob1,
            encode_fsrs_note(FSRSState(sha=blob1, difficulty=4.2, stability=3.5, reps=2)),
        )

        # Cache rebuild & hybrid walk recall
        cache_info = rebuild_cache(plumbing, incremental=False, enable_qvec=False)
        assert cache_info["drawer_count"] >= 2
        hits = query_hybrid_walk(repo, "SHA-256 reftable", wing="coding", top_k=5)
        assert hits
        assert any(h.sha == blob1 for h in hits)

        # Quintus celestial fix & sleep consolidation on SHA-256 vault
        entry = quintus_celestial_fix(plumbing, "epoch-git3")
        assert entry.quintus_verified is True
        assert len(entry.wing_tip_sha) == 64

        sleep_res = run_sleep_consolidation(plumbing, rebuild_cache=True)
        assert sleep_res["ok"] is True
        _verify_sha256_gates_and_mining(plumbing, repo, tmp_path)
    finally:
        plumbing.close()


def test_bare_repo_explicit_safe_under_git3_config_and_rust_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Enforce Git 3.0 safe.bareRepository=explicit globally via GIT_CONFIG_* env
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "safe.bareRepository")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "explicit")

    bare_repo = tmp_path / "vault.git"
    plumbing = GitPlumbing(bare_repo, use_reftable=True, object_format="sha256")
    try:
        init_res = plumbing.init_cortex_repo(bare=True, preset="coding", object_format="sha256")
        assert init_res["bare"] is True
        assert init_res["object_format"] == "sha256"
        assert init_res["ref_storage"] == "reftable"

        # Clean drawer commit succeeds under safe.bareRepository=explicit
        d_ok = DrawerRecord(
            drawer_id="bare_explicit_ok",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="ops",
            content="Explicit --git-dir keeps bare cortex vaults resilient in Git 3.0.",
            aaak_cue="BARE:EXPLICIT",
            created_at="2026-12-22T11:05:00Z",
        )
        b_sha, c_sha = plumbing.commit_drawer(d_ok)
        assert len(b_sha) == 64 and len(c_sha) == 64

        # Gate-0 Rust hook STILL blocks secrets under safe.bareRepository=explicit!
        fake_key = "AKIA" + "IOSFODNN7EXAMPLE"
        d_bad = DrawerRecord(
            drawer_id="bare_explicit_secret",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="ops",
            content=f"Leaked token {fake_key} must be blocked by native Rust hook.",
            aaak_cue="BARE:SECRET",
            created_at="2026-12-22T11:06:00Z",
        )
        with pytest.raises(GitCortexError) as exc_info:
            plumbing.commit_drawer(d_bad)
        assert exc_info.value.exit_code == 3
    finally:
        plumbing.close()


def test_lossless_sha1_to_sha256_git3_vault_migration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src_repo = tmp_path / "src_sha1_vault"
    dst_repo = tmp_path / "dst_sha256_vault"
    src = GitPlumbing(src_repo, use_reftable=True, object_format="sha1")
    try:
        src.init_cortex_repo(preset="coding", object_format="sha1")
        assert src.object_format == "sha1"

        d1 = DrawerRecord(
            drawer_id="legacy_engram_1",
            wing="coding",
            hall=HallType.EVIDENTIARY,
            room="memory",
            content="Hippocampal episodic engram stored in SHA-1 vault before Git 3.0 migration.",
            aaak_cue="LEGACY:ENGRAM:1",
            created_at="2026-12-22T10:00:00Z",
        )
        d2 = DrawerRecord(
            drawer_id="legacy_engram_2",
            wing="coding",
            hall=HallType.METHODOLOGICAL,
            room="memory",
            content="Reftable migration preserves every tunnel edge and FSRS stability vector.",
            aaak_cue="LEGACY:ENGRAM:2",
            created_at="2026-12-22T10:05:00Z",
        )
        b1, _ = src.commit_drawer(d1)
        b2, c2 = src.commit_drawer(d2)
        assert len(b1) == 40 and len(b2) == 40

        src.append_note_line(
            "refs/notes/tunnels",
            b1,
            encode_tunnel_note(
                TunnelEdge(
                    src_sha=b1,
                    dst_sha=b2,
                    hall=HallType.FORMAL_ISOMORPHISM,
                    boundary_object="migration_bridge",
                    weight=0.95,
                    created_at="2026-12-22T10:06:00Z",
                )
            ),
        )
        src.append_note_line(
            "refs/notes/fsrs",
            b1,
            encode_fsrs_note(FSRSState(sha=b1, difficulty=4.0, stability=5.5, reps=3)),
        )
        src.append_note_line(
            "refs/notes/epigenetics",
            b1,
            encode_epigenetic_note(EpigeneticMark(sha=b1, state=EpigeneticState.ACETYLATED)),
        )
        src.pin_attractor(
            AttractorSpec(
                attractor_id="att-git3",
                title="Git 3.0 Migration",
                query_text="reftable sha256 hippocampal engram",
                wing_hint="coding",
                priority=1,
            )
        )
        src.append_captains_log(
            CaptainLogEntry(
                epoch_id="epoch-mig",
                locus_index=1,
                drift_hops=0,
                token_reserve_pct=98.0,
                summary="Pre-migration checkpoint",
                wing_tip_sha=c2,
                quintus_verified=True,
            )
        )
    finally:
        src.close()

    # Run lossless migration via CLI (verifies CLI -> MCP -> compat wiring too!)
    rc = cli_main(["migrate", "--repo", str(src_repo), "--to-git3", str(dst_repo), "--json"])
    assert rc == 0
    mig_res = json.loads(capsys.readouterr().out)
    assert mig_res["ok"] is True
    assert mig_res["src_object_format"] == "sha1"
    assert mig_res["dst_object_format"] == "sha256"
    assert mig_res["dst_ref_storage"] == "reftable"
    assert mig_res["migrated_drawers"] == 2
    assert mig_res["remapped_notes"] == 3
    assert mig_res["migrated_attractors"] == 1
    assert mig_res["migrated_logs"] == 1

    # Verify recall & 64-hex OIDs in destination vault
    hits = query_hybrid_walk(dst_repo, "Hippocampal episodic engram", wing="coding", top_k=5)
    assert hits
    assert len(hits[0].sha) == 64

    dst = GitPlumbing(dst_repo, use_reftable=True)
    try:
        tunnels = dst.read_notes_lines("refs/notes/tunnels")
        assert len(tunnels) == 1
        assert len(tunnels[0][0]) == 64
        assert len(dst.list_attractors()) == 1
    finally:
        dst.close()

    # Also verify standalone Python API signature works directly
    dst2 = tmp_path / "dst_sha256_bare.git"
    res2 = migrate_vault_to_git3(src_repo, dst2, object_format="sha256", bare=True)
    assert res2["ok"] is True
    assert res2["dst_object_format"] == "sha256"


def test_inplace_reftable_migration_and_deprecated_audit(tmp_path: Path) -> None:
    repo = tmp_path / "files_backend_repo"
    plumbing = GitPlumbing(repo, use_reftable=False, object_format="sha1")
    try:
        init_res = plumbing.init_cortex_repo(preset="coding", object_format="sha1")
        assert init_res["ref_storage"] == "files"

        # Inject deprecated Git 3.0 artifacts + Git 2.98 hook disablement
        (plumbing.git_dir / "info" / "grafts").write_text("# legacy graft\n", encoding="utf-8")
        branches_dir = plumbing.git_dir / "branches"
        branches_dir.mkdir(exist_ok=True)
        (branches_dir / "legacy").write_text("https://example.org/repo.git\n", encoding="utf-8")
        plumbing.run_git(["config", "hook.reference-transaction.enabled", "false"])

        bad_audit = audit_git3_readiness(plumbing)
        assert bad_audit["ready_for_git3"] is False
        joined_issues = "\n".join(bad_audit["issues"])
        assert "DEPRECATED_INFO_GRAFTS" in joined_issues
        assert "DEPRECATED_BRANCHES_DIR" in joined_issues
        assert "GATE0_HOOK_DISABLED" in joined_issues

        # Clean deprecated artifacts and migrate ref storage in-place to reftable
        (plumbing.git_dir / "info" / "grafts").unlink()
        (branches_dir / "legacy").unlink()
        plumbing.run_git(["config", "--unset", "hook.reference-transaction.enabled"])

        mig = migrate_ref_storage_to_reftable(plumbing, dry_run=False)
        assert mig["ok"] is True
        assert mig["before_ref_storage"] == "files"
        assert mig["after_ref_storage"] == "reftable"

        good_audit = audit_git3_readiness(plumbing)
        assert good_audit["ready_for_git3"] is True
        assert good_audit["ref_storage"] == "reftable"
    finally:
        plumbing.close()


def test_corrupt_sqlite_cache_self_heals_transparently(tmp_path: Path) -> None:
    repo = tmp_path / "self_heal_cache_repo"
    plumbing = GitPlumbing(repo, use_reftable=True, object_format="sha256")
    try:
        plumbing.init_cortex_repo(preset="coding", object_format="sha256")
        b_sha, _ = plumbing.commit_drawer(
            DrawerRecord(
                drawer_id="heal_target",
                wing="coding",
                hall=HallType.EVIDENTIARY,
                room="resilience",
                content="Ephemeral SQLite cache self-heals from immutable Git plumbing truth.",
                aaak_cue="SELF:HEAL",
                created_at="2026-12-22T11:10:00Z",
            )
        )
        rebuild_cache(plumbing, incremental=False, enable_qvec=False)
    finally:
        plumbing.close()

    cache_path = resolve_cache_path(repo)
    assert cache_path.is_file()
    # Corrupt the ephemeral SQLite database file on disk
    cache_path.write_bytes(b"NOT A VALID SQLITE DATABASE HEADER" * 64)

    # Strict ?mode=ro default (EARS-03) stays non-mutating and returns []
    assert query_hybrid_walk(repo, "Ephemeral SQLite self-heals", wing="coding", top_k=5) == []

    # Opt-in self_heal=True transparently rebuilds from immutable Git truth
    hits = query_hybrid_walk(
        repo, "Ephemeral SQLite self-heals", wing="coding", top_k=5, self_heal=True
    )
    assert hits
    assert hits[0].sha == b_sha


def test_gpg_signing_config_immunity(tmp_path: Path) -> None:
    repo = tmp_path / "gpg_immune_repo"
    plumbing = GitPlumbing(repo, use_reftable=True, object_format="sha256")
    try:
        plumbing.init_cortex_repo(preset="coding", object_format="sha256")
        # Force failing GPG signing program in repo config (simulates passphrase-locked SSH/GPG key)
        plumbing.run_git(["config", "commit.gpgsign", "true"])
        plumbing.run_git(["config", "tag.gpgSign", "true"])
        plumbing.run_git(["config", "gpg.program", "/bin/false"])

        b_sha, c_sha = plumbing.commit_drawer(
            DrawerRecord(
                drawer_id="gpg_immune_drawer",
                wing="coding",
                hall=HallType.EVIDENTIARY,
                room="ops",
                content="Internal notes and commits never hang on global GPG signing.",
                aaak_cue="GPG:IMMUNE",
                created_at="2026-12-22T11:12:00Z",
            )
        )
        plumbing.append_note_line(
            "refs/notes/fsrs",
            b_sha,
            encode_fsrs_note(FSRSState(sha=b_sha, difficulty=5.0, stability=2.0, reps=1)),
        )
        graft_ref = plumbing.create_replace_graft(c_sha, [])
        assert graft_ref
        fsck = plumbing.run_git(["fsck", "--no-dangling"], check=False)
        assert fsck.returncode == 0, fsck.stderr
    finally:
        plumbing.close()
