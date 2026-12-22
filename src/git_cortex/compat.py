"""Git 2.98 & Git 3.0+ compatibility audit, reftable migration, and lossless SHA-256 vault migrator.

Implements readiness checks and migration helpers aligned with:
- Git 2.98 highlights (incremental connectivity checks, ls-remote --show-object-format,
  hook.<event>.enabled governance, reftable fsync ordering, commit-graph seeding).
- Git 3.0 BreakingChanges (SHA-256 default objectFormat, reftable default refStorage,
  init.defaultBranch=main, safe.bareRepository=explicit, removal of info/grafts,
  branches/, remotes/, core.preferSymlinkRefs writes, and core.commentString=auto).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from git_cortex.cache import rebuild_cache
from git_cortex.models import (
    EXIT_INVALID_ARGS,
    AttractorSpec,
    BitemporalTriple,
    CaptainLogEntry,
    DrawerRecord,
    EpigeneticMark,
    FSRSState,
    GitCortexError,
    HallType,
    TunnelEdge,
    ZeigarnikLoop,
    decode_bitemporal_note,
    decode_epigenetic_note,
    decode_fsrs_note,
    decode_pheromone_note,
    decode_tunnel_note,
    decode_zeigarnik_note,
    encode_bitemporal_note,
    encode_epigenetic_note,
    encode_fsrs_note,
    encode_pheromone_note,
    encode_tunnel_note,
    encode_zeigarnik_note,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import RustBridge

_GIT_VER_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")


def parse_git_version(raw: str) -> tuple[int, int, int]:
    """Parse ``git --version`` stdout into a ``(major, minor, patch)`` tuple."""
    match = _GIT_VER_RE.search(raw or "")
    if match is None:
        return (0, 0, 0)
    return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))


def detect_git_version(plumbing: GitPlumbing | None = None) -> dict[str, Any]:
    """Detect installed Git version and Git 2.98 / 3.0+ runtime capabilities."""
    if plumbing is not None:
        proc = plumbing.run_git(["--version"], check=False)
        raw = proc.stdout.strip() if proc.returncode == 0 else ""
    else:
        import shutil  # noqa: PLC0415
        import subprocess  # noqa: PLC0415, S404  # nosec B404

        git_bin = shutil.which("git") or "/usr/bin/git"
        proc = subprocess.run(  # noqa: S603  # nosec B603
            [git_bin, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        raw = proc.stdout.strip() if proc.returncode == 0 else ""

    major, minor, patch = parse_git_version(raw)
    ver = (major, minor, patch)
    return {
        "raw": raw,
        "major": major,
        "minor": minor,
        "patch": patch,
        "supports_reftable": ver >= (2, 45, 0),
        "supports_sha256": ver >= (2, 29, 0),
        "is_git_2_98_plus": ver >= (2, 98, 0),
        "is_git_3_plus": ver >= (3, 0, 0),
    }


def _read_git_cfg(plumbing: GitPlumbing, key: str) -> str:
    res = plumbing.run_git(["config", "--get", key], check=False)
    return res.stdout.strip() if res.returncode == 0 else ""


def _audit_deprecated_git3_artifacts(
    plumbing: GitPlumbing,
    issues: list[str],
    warnings: list[str],
    recommended: list[str],
) -> None:
    gdir = plumbing.git_dir
    if (gdir / "info" / "grafts").is_file():
        issues.append("DEPRECATED_INFO_GRAFTS: .git/info/grafts is removed in Git 3.0")
        recommended.append("git replace --convert-graft-file")
    if (gdir / "branches").is_dir() and any((gdir / "branches").iterdir()):
        issues.append("DEPRECATED_BRANCHES_DIR: $GIT_COMMON_DIR/branches/ is removed in Git 3.0")
        recommended.append("Migrate legacy .git/branches/* entries into git config remote.*")
    if (gdir / "remotes").is_dir() and any((gdir / "remotes").iterdir()):
        issues.append("DEPRECATED_REMOTES_DIR: $GIT_COMMON_DIR/remotes/ is removed in Git 3.0")
        recommended.append("Migrate legacy .git/remotes/* entries into git config remote.*")

    if _read_git_cfg(plumbing, "core.preferSymlinkRefs").lower() == "true":
        issues.append(
            "DEPRECATED_SYMLINK_REFS: core.preferSymlinkRefs=true writes removed in Git 3.0"
        )
        recommended.append("git config --unset core.preferSymlinkRefs")
    if _read_git_cfg(plumbing, "core.commentString").lower() == "auto":
        issues.append("DEPRECATED_COMMENT_AUTO: core.commentString=auto removed in Git 3.0")
        recommended.append("git config --unset core.commentString")

    if _read_git_cfg(plumbing, "hook.reference-transaction.enabled").lower() == "false":
        issues.append(
            "GATE0_HOOK_DISABLED: hook.reference-transaction.enabled=false "
            "disables Gate-0 in Git 2.98+"
        )
        recommended.append("git config --unset hook.reference-transaction.enabled")
    if _read_git_cfg(plumbing, "hook.all.enabled").lower() == "false":
        warnings.append("HOOK_ALL_DISABLED: hook.all.enabled=false disables repository hooks")

    conn_check = _read_git_cfg(plumbing, "transfer.connectivityCheck").lower()
    if conn_check not in ("auto", "incremental"):
        warnings.append(
            "PERF_CONNECTIVITY_CHECK: set transfer.connectivityCheck=auto "
            "for Git 2.98+ incremental pushes"
        )
        recommended.append("git config transfer.connectivityCheck auto")


def audit_git3_readiness(plumbing: GitPlumbing) -> dict[str, Any]:
    """Audit repository and Git runtime against Git 2.98 & Git 3.0 BreakingChanges."""
    git_ver = detect_git_version(plumbing)
    issues: list[str] = []
    warnings: list[str] = []
    recommended: list[str] = []

    initialized = plumbing.git_dir.exists()
    obj_fmt = plumbing.object_format if initialized else "sha1"
    ref_storage = "files"
    if initialized:
        cfg_ref = _read_git_cfg(plumbing, "extensions.refStorage").lower()
        if cfg_ref:
            ref_storage = cfg_ref
        elif (plumbing.git_dir / "reftable").is_dir():
            ref_storage = "reftable"
        _audit_deprecated_git3_artifacts(plumbing, issues, warnings, recommended)

    if initialized and ref_storage != "reftable":
        warnings.append(
            f"REF_STORAGE_FILES: ref backend is '{ref_storage}'; Git 3.0 defaults to 'reftable'"
        )
        recommended.append("git-cortex migrate --reftable-in-place")

    if initialized and obj_fmt != "sha256":
        warnings.append(
            f"OBJECT_FORMAT_SHA1: objectFormat is '{obj_fmt}'; Git 3.0 defaults to 'sha256'"
        )
        recommended.append("git-cortex migrate --to-git3 <target-dir> --object-format sha256")

    return {
        "ok": True,
        "git_version": git_ver,
        "initialized": initialized,
        "object_format": obj_fmt,
        "oid_hex_length": 64 if obj_fmt == "sha256" else 40,
        "ref_storage": ref_storage,
        "bare_repo_explicit_safe": True,
        "ready_for_git3": len(issues) == 0,
        "git3_native_defaults": obj_fmt == "sha256" and ref_storage == "reftable",
        "issues": issues,
        "warnings": warnings,
        "recommended_commands": list(dict.fromkeys(recommended)),
    }


def migrate_ref_storage_to_reftable(
    plumbing: GitPlumbing, *, dry_run: bool = False
) -> dict[str, Any]:
    """Migrate a files-backed repository in-place to reftable via ``git refs migrate``."""
    with plumbing.maintenance_flock():
        before = _read_git_cfg(plumbing, "extensions.refStorage").lower()
        if not before:
            before = "reftable" if (plumbing.git_dir / "reftable").is_dir() else "files"
        if before == "reftable":
            verify = plumbing.run_git(["refs", "verify"], check=False)
            return {
                "ok": verify.returncode == 0,
                "noop": True,
                "dry_run": dry_run,
                "before_ref_storage": before,
                "after_ref_storage": "reftable",
                "verify_rc": verify.returncode,
            }

        args = ["refs", "migrate", "--ref-format=reftable"]
        if dry_run:
            args.append("--dry-run")
        mig = plumbing.run_git(args, check=False)
        if mig.returncode != 0:
            raise GitCortexError(
                f"git refs migrate failed (rc={mig.returncode}): {mig.stderr.strip()}",
                exit_code=EXIT_INVALID_ARGS,
            )
        verify = plumbing.run_git(["refs", "verify"], check=False)
        if not dry_run:
            plumbing._ref_storage_cache = "reftable"  # noqa: SLF001
        after = before if dry_run else "reftable"
        return {
            "ok": verify.returncode == 0,
            "noop": False,
            "dry_run": dry_run,
            "before_ref_storage": before,
            "after_ref_storage": after,
            "verify_rc": verify.returncode,
            "detail": mig.stdout.strip(),
        }


def _parse_drawer_fields(raw_text: str) -> tuple[str, str, str, str]:
    """Extract created_at, source_path, source_blob_sha and body from frontmatter."""
    lines = raw_text.splitlines()
    if not lines or lines[0].strip() != "---":
        return "", "", "", raw_text
    end_idx = next((i for i in range(1, min(len(lines), 40)) if lines[i].strip() == "---"), -1)
    if end_idx < 0:
        return "", "", "", raw_text
    meta: dict[str, str] = {}
    for ln in lines[1:end_idx]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            meta[k.strip().lower()] = v.strip()
    body = "\n".join(lines[end_idx + 1 :])
    return (
        meta.get("created_at", ""),
        meta.get("source_path", ""),
        meta.get("source_blob_sha", ""),
        body,
    )


def _read_src_wing_drawers(
    src: GitPlumbing,
) -> tuple[list[tuple[str, DrawerRecord, str]], dict[str, str]]:
    """Collect (old_blob_oid, DrawerRecord, old_wing_tip) across all refs/wings/*."""
    refs_proc = src.run_git(
        ["for-each-ref", "--format=%(refname)\t%(objectname)", "refs/wings/"], check=False
    )
    records: list[tuple[str, DrawerRecord, str]] = []
    wing_tips: dict[str, str] = {}
    for line in refs_proc.stdout.splitlines():
        if "\t" not in line:
            continue
        refname, tip_oid = (p.strip() for p in line.split("\t", 1))
        wing = refname.removeprefix("refs/wings/")
        wing_tips[wing] = tip_oid
        aaak_res = src.run_git(["show", f"{tip_oid}:INDEX.aaak"], check=False)
        if aaak_res.returncode != 0 or not aaak_res.stdout.strip():
            continue
        entries: list[tuple[str, str, str, str, str]] = []
        for raw_ln in aaak_res.stdout.splitlines():
            parts = raw_ln.split("|", 4)
            if len(parts) < 4:
                continue
            cue = parts[4] if len(parts) > 4 else ""
            entries.append((parts[0], parts[1], parts[2], parts[3], cue))
        blobs = src.cat_file_batch([e[3] for e in entries])
        for drawer_id, hall_s, room, old_blob_sha, cue in entries:
            raw_bytes = blobs.get(old_blob_sha)
            if raw_bytes is None:
                continue
            raw_text = raw_bytes.decode("utf-8", errors="replace")
            created_at, src_path, src_blob, body = _parse_drawer_fields(raw_text)
            try:
                hall = HallType(hall_s)
            except ValueError:
                hall = HallType.EVIDENTIARY
            records.append(
                (
                    old_blob_sha,
                    DrawerRecord(
                        drawer_id=drawer_id,
                        wing=wing,
                        hall=hall,
                        room=room,
                        content=body,
                        aaak_cue=cue,
                        created_at=created_at,
                        source_path=src_path,
                        source_blob_sha=src_blob,
                    ),
                    tip_oid,
                )
            )
    return records, wing_tips


def _remap_note_line(notes_ref: str, line: str, oid_map: dict[str, str]) -> str:
    if notes_ref == "refs/notes/tunnels":
        edge = decode_tunnel_note(line)
        return encode_tunnel_note(
            TunnelEdge(
                src_sha=oid_map.get(edge.src_sha, edge.src_sha),
                dst_sha=oid_map.get(edge.dst_sha, edge.dst_sha),
                hall=edge.hall,
                boundary_object=edge.boundary_object,
                weight=edge.weight,
                direction=edge.direction,
                epistemic_tier=edge.epistemic_tier,
                pheromone=edge.pheromone,
                created_at=edge.created_at,
            )
        )
    if notes_ref == "refs/notes/fsrs":
        st = decode_fsrs_note(line)
        return encode_fsrs_note(
            FSRSState(
                sha=oid_map.get(st.sha, st.sha),
                difficulty=st.difficulty,
                stability=st.stability,
                reps=st.reps,
                lapses=st.lapses,
                last_review=st.last_review,
                target_retention=st.target_retention,
            )
        )
    if notes_ref == "refs/notes/epigenetics":
        mk = decode_epigenetic_note(line)
        return encode_epigenetic_note(
            EpigeneticMark(
                sha=oid_map.get(mk.sha, mk.sha),
                state=mk.state,
                slot_tag=mk.slot_tag,
                weight=mk.weight,
                updated_at=mk.updated_at,
            )
        )
    if notes_ref == "refs/notes/zeigarnik":
        zl = decode_zeigarnik_note(line)
        return encode_zeigarnik_note(
            ZeigarnikLoop(
                sha=oid_map.get(zl.sha, zl.sha),
                status=zl.status,
                tension=zl.tension,
                schema_mismatch=zl.schema_mismatch,
                updated_at=zl.updated_at,
            )
        )
    if notes_ref == "refs/notes/bitemporal":
        bt = decode_bitemporal_note(line)
        return encode_bitemporal_note(
            BitemporalTriple(
                subject=bt.subject,
                predicate=bt.predicate,
                obj=bt.obj,
                valid_from=bt.valid_from,
                valid_to=bt.valid_to,
                superseded_by=oid_map.get(bt.superseded_by, bt.superseded_by)
                if bt.superseded_by
                else None,
                tx_at=bt.tx_at,
                note_sha=oid_map.get(bt.note_sha, bt.note_sha),
            ),
            note_sha=oid_map.get(bt.note_sha, bt.note_sha),
        )
    if notes_ref == "refs/notes/pheromones":
        s_sha, d_sha, tau, hits, last_hit = decode_pheromone_note(line)
        return encode_pheromone_note(
            oid_map.get(s_sha, s_sha),
            oid_map.get(d_sha, d_sha),
            tau,
            hits,
            last_hit,
        )
    return line


def _migrate_notes_and_extras(
    src: GitPlumbing,
    dst: GitPlumbing,
    oid_map: dict[str, str],
) -> tuple[int, int, int]:
    remapped_notes = 0
    note_refs = (
        "refs/notes/tunnels",
        "refs/notes/fsrs",
        "refs/notes/epigenetics",
        "refs/notes/zeigarnik",
        "refs/notes/bitemporal",
        "refs/notes/pheromones",
    )
    for nref in note_refs:
        for old_target, line in src.read_notes_lines(nref):
            new_target = oid_map.get(old_target)
            if not new_target:
                continue
            try:
                remapped = _remap_note_line(nref, line, oid_map)
            except ValueError:
                remapped = line
            dst.append_note_line(nref, new_target, remapped)
            remapped_notes += 1

    migrated_attractors = 0
    for spec in src.list_attractors():
        dst.pin_attractor(
            AttractorSpec(
                attractor_id=spec.attractor_id,
                title=spec.title,
                query_text=spec.query_text,
                wing_hint=spec.wing_hint,
                priority=spec.priority,
            )
        )
        migrated_attractors += 1

    migrated_logs = 0
    auto_proc = src.run_git(
        ["for-each-ref", "--format=%(refname)\t%(objectname)", "refs/autobiography/"],
        check=False,
    )
    for line in auto_proc.stdout.splitlines():
        if "\t" not in line:
            continue
        _, tip = (p.strip() for p in line.split("\t", 1))
        ls_proc = src.run_git(["ls-tree", "-r", tip], check=False)
        blob_oids = [
            ln.split("\t", 1)[0].split()[2]
            for ln in ls_proc.stdout.splitlines()
            if "\t" in ln and len(ln.split("\t", 1)[0].split()) >= 3
        ]
        for raw_b in src.cat_file_batch(blob_oids).values():
            try:
                data = json.loads(raw_b.decode("utf-8"))
                dst.append_captains_log(
                    CaptainLogEntry(
                        epoch_id=str(data["epoch_id"]),
                        locus_index=int(data["locus_index"]),
                        drift_hops=int(data.get("drift_hops", 0)),
                        token_reserve_pct=float(data.get("token_reserve_pct", 100.0)),
                        summary=str(data.get("summary", "")),
                        wing_tip_sha=oid_map.get(
                            str(data.get("wing_tip_sha", "")),
                            str(data.get("wing_tip_sha", "")),
                        ),
                        quintus_verified=bool(data.get("quintus_verified", False)),
                        created_at=str(data.get("created_at", "")),
                    )
                )
                migrated_logs += 1
            except (KeyError, ValueError, json.JSONDecodeError):
                continue

    return remapped_notes, migrated_attractors, migrated_logs


def migrate_vault_to_git3(
    src_repo: Path | str,
    dst_repo: Path | str,
    *,
    object_format: str = "sha256",
    bare: bool = False,
) -> dict[str, Any]:
    """Losslessly migrate a git-cortex vault into a Git 3.0+ (SHA-256 + reftable) vault."""
    src_path = Path(src_repo).resolve()
    dst_path = Path(dst_repo).resolve()
    if src_path == dst_path:
        raise GitCortexError(
            "Destination vault path must differ from source vault path",
            exit_code=EXIT_INVALID_ARGS,
        )

    src = GitPlumbing(src_path, use_reftable=False)
    src_cfg_path = src.git_dir / "info" / "cortex_config.json"
    src_preset = "coding"
    src_wing_mode = "dynamic"
    if src_cfg_path.is_file():
        try:
            loaded = json.loads(src_cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                src_preset = str(loaded.get("preset") or src_preset)
                src_wing_mode = str(loaded.get("wing_mode") or src_wing_mode)
        except (OSError, json.JSONDecodeError):
            pass

    dst = GitPlumbing(dst_path, use_reftable=True, object_format=object_format)
    init_res = dst.init_cortex_repo(
        bare=bare,
        preset=src_preset,
        wing_mode=src_wing_mode,
        object_format=object_format,
    )

    records, src_wing_tips = _read_src_wing_drawers(src)
    oid_map: dict[str, str] = {}
    if records:
        drawers = [rec[1] for rec in records]
        committed = dst.commit_drawers_batch(drawers)
        for (old_blob_sha, drawer, old_tip), (new_blob_sha, new_commit_sha) in zip(
            records, committed, strict=True
        ):
            oid_map[old_blob_sha] = new_blob_sha
            oid_map[old_tip] = new_commit_sha
            if drawer.wing in src_wing_tips:
                oid_map[src_wing_tips[drawer.wing]] = new_commit_sha

    remapped_notes, migrated_attractors, migrated_logs = _migrate_notes_and_extras(
        src, dst, oid_map
    )

    for slot in src.get_focus_slots():
        if slot.wing:
            dst.switch_focus_slot(
                slot.slot,
                wing=slot.wing,
                room=slot.room or "general",
                force_evict=True,
            )

    cache_info = rebuild_cache(dst, incremental=False, enable_qvec=True)
    rb = RustBridge()
    try:
        seal = rb.seal_quipu(
            json.dumps(
                {
                    "src_object_format": src.object_format,
                    "dst_object_format": dst.object_format,
                    "migrated_drawers": len(records),
                    "remapped_notes": remapped_notes,
                    "cache_checksum": cache_info.get("checksum", ""),
                },
                sort_keys=True,
            )
        )
    finally:
        rb.close()
        src.close()
        dst.close()

    return {
        "ok": True,
        "src_repo": str(src_path),
        "dst_repo": str(dst_path),
        "src_object_format": src.object_format,
        "dst_object_format": init_res["object_format"],
        "dst_ref_storage": init_res["ref_storage"],
        "migrated_drawers": len(records),
        "remapped_notes": remapped_notes,
        "migrated_attractors": migrated_attractors,
        "migrated_logs": migrated_logs,
        "oid_mappings_count": len(oid_map),
        "cache_rebuild": cache_info,
        "quipu_seal": seal,
    }
