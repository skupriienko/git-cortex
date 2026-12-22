"""Pure-stdlib MemPalace read-only migrators, 8-format session miners, and JSONL sweeper."""

from __future__ import annotations

import contextlib
import fnmatch
import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from git_cortex.gates import (
    scan_secrets_and_pii,
    scrub_secrets_and_pii,
    validate_conceptual_transfer,
)
from git_cortex.models import (
    VSM_WINGS,
    BitemporalTriple,
    DrawerRecord,
    EpistemicTier,
    HallType,
    TunnelEdge,
    encode_bitemporal_note,
    encode_tunnel_note,
)
from git_cortex.plumbing import GitPlumbing

VALID_PRESETS: tuple[str, ...] = ("general", "coding", "research")
CONVO_FORMATS: tuple[str, ...] = (
    "claude_code",
    "codex",
    "gemini_cli",
    "agy_transcript",
    "claude_ai",
    "chatgpt",
    "slack",
    "markdown",
)

_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        "env",
        "dist",
        "build",
        ".next",
        "coverage",
        ".mempalace",
        ".ruff_cache",
        ".mypy_cache",
        ".pytest_cache",
        ".cache",
        ".tox",
        ".nox",
        ".idea",
        ".vscode",
        "target",
        "mutants",
    }
)
_SKIP_FILES: frozenset[str] = frozenset(
    {
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        ".gitignore",
        "DS_Store",
        ".DS_Store",
    }
)
_READABLE_EXTS: frozenset[str] = frozenset(
    {
        ".txt",
        ".md",
        ".py",
        ".js",
        ".ts",
        ".jsx",
        ".tsx",
        ".json",
        ".jsonl",
        ".yaml",
        ".yml",
        ".html",
        ".css",
        ".java",
        ".go",
        ".rs",
        ".rb",
        ".sh",
        ".sql",
        ".toml",
        ".csv",
    }
)
_MAX_FILE_BYTES = 100 * 1024 * 1024

_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)
_NOISE_TAG_NAMES: tuple[str, ...] = (
    "system-reminder",
    "command-message",
    "command-name",
    "task-notification",
    "user-prompt-submit-hook",
    "hook_output",
    "SYSTEM_MESSAGE",
    "ADDITIONAL_METADATA",
    "USER_SETTINGS_CHANGE",
)
_NOISE_TAG_RES: tuple[re.Pattern[str], ...] = tuple(
    re.compile(rf"(?m)^(?:> )?<{tag}(?:\s[^>]*)?>(?:(?!\n\s*\n)[\s\S])*?</{tag}>[ \t]*\n?")
    for tag in _NOISE_TAG_NAMES
)
_NOISE_LINE_PREFIXES: tuple[str, ...] = (
    "CURRENT TIME:",
    "VERIFIED FACTS (do not contradict)",
    "AGENT SPECIALIZATION:",
    "Checking verified facts...",
    "Injecting timestamp...",
    "Starting background pipeline...",
    "Checking emotional weights...",
    "Auto-save reminder...",
    "Checking pipeline...",
    "MemPalace auto-save checkpoint.",
)
_NOISE_LINE_RES: tuple[re.Pattern[str], ...] = tuple(
    re.compile(rf"(?m)^(?:> )?{re.escape(p)}.*\n?") for p in _NOISE_LINE_PREFIXES
)
_HOOK_CHROME_RE = re.compile(
    r"(?m)^(?:> )?Ran \d+ (?:Stop|PreCompact|PreToolUse|PostToolUse|"
    r"UserPromptSubmit|Notification|SessionStart|SessionEnd) hook[s]?.*\n?"
)
_COLLAPSED_RE = re.compile(r"(?m)^(?:> )?…\s*\+\d+ lines.*\n?")
_TOKENS_EXPAND_RE = re.compile(r"\s*\[\d+\s+tokens?\]\s*\(ctrl\+o to expand\)")
_USER_REQUEST_WRAP_RE = re.compile(r"</?USER_REQUEST>\s*")

_ROOM_KEYWORDS: dict[str, tuple[str, ...]] = {
    "technical": ("code", "python", "rust", "function", "bug", "error", "api", "sqlite", "git"),
    "architecture": ("architecture", "design", "pattern", "schema", "interface", "module"),
    "planning": ("plan", "roadmap", "milestone", "deadline", "priority", "sprint", "spec"),
    "decisions": ("decided", "chose", "switched", "migrated", "replaced", "trade-off"),
    "problems": ("problem", "issue", "broken", "failed", "crash", "stuck", "fix", "resolved"),
    "security": ("secret", "pii", "token", "auth", "cve", "gate-0", "taint", "encrypt"),
}

_HALL_ALIAS_MAP: dict[str, HallType] = {
    "methodological": HallType.METHODOLOGICAL,
    "hall_advice": HallType.METHODOLOGICAL,
    "hall_assistant_advice": HallType.METHODOLOGICAL,
    "hall_discoveries": HallType.METHODOLOGICAL,
    "discoveries": HallType.METHODOLOGICAL,
    "evidentiary": HallType.EVIDENTIARY,
    "hall_facts": HallType.EVIDENTIARY,
    "facts": HallType.EVIDENTIARY,
    "hall_general": HallType.EVIDENTIARY,
    "formal_isomorphism": HallType.FORMAL_ISOMORPHISM,
    "verification_gate": HallType.VERIFICATION_GATE,
    "hall_preferences": HallType.VERIFICATION_GATE,
    "preferences": HallType.VERIFICATION_GATE,
    "mnemonic_index": HallType.MNEMONIC_INDEX,
    "hall_events": HallType.MNEMONIC_INDEX,
    "events": HallType.MNEMONIC_INDEX,
    "algedonic_bypass": HallType.ALGEDONIC_BYPASS,
    "hall_problems": HallType.ALGEDONIC_BYPASS,
    "problems": HallType.ALGEDONIC_BYPASS,
}

# Static SQL constants (zero interpolation, keyset pagination only)
_SQL_CHROMA_EMB_KEYSET = (
    "SELECT e.id, e.embedding_id, COALESCE(c.name, '') AS col_name "
    "FROM embeddings e "
    "LEFT JOIN segments s ON s.id = e.segment_id "
    "LEFT JOIN collections c ON c.id = s.collection "
    "WHERE e.id > ? ORDER BY e.id ASC LIMIT ?"
)
_SQL_CHROMA_EMB_MIN_KEYSET = (
    "SELECT id, embedding_id, '' AS col_name FROM embeddings WHERE id > ? ORDER BY id ASC LIMIT ?"
)
_SQL_CHROMA_META_BATCH = (
    "SELECT id, key, string_value, int_value, float_value, bool_value "
    "FROM embedding_metadata WHERE id IN (SELECT value FROM json_each(?))"
)
_SQL_SHADOW_ROWID_KEYSET = (
    "SELECT row_id, collection, embedding_id, wing, room, hall, "
    "source_file, filed_at, document, metadata_json "
    "FROM palace_rows WHERE row_id > ? ORDER BY row_id ASC LIMIT ?"
)
_SQL_SHADOW_ID_KEYSET = (
    "SELECT id, collection, embedding_id, wing, room, hall, "
    "source_file, filed_at, document, metadata_json "
    "FROM palace_rows WHERE id > ? ORDER BY id ASC LIMIT ?"
)
_SQL_KG_ENTITIES_KEYSET = (
    "SELECT id, name, type, properties, created_at "
    "FROM entities WHERE id > ? ORDER BY id ASC LIMIT ?"
)
_SQL_KG_TRIPLES_KEYSET = (
    "SELECT t.id, COALESCE(es.name, t.subject), t.predicate, COALESCE(eo.name, t.object), "
    "t.valid_from, t.valid_to, t.confidence, t.source_closet, t.source_file, "
    "t.source_drawer_id, t.adapter_name, COALESCE(t.extracted_at, '') "
    "FROM triples t "
    "LEFT JOIN entities es ON es.id = t.subject "
    "LEFT JOIN entities eo ON eo.id = t.object "
    "WHERE t.id > ? ORDER BY t.id ASC LIMIT ?"
)


def _utc_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _open_ro_sqlite(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.is_file() or db_path.stat().st_size <= 0:
        return None
    try:
        uri = f"{db_path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
        return conn
    except (OSError, sqlite3.Error):
        return None


def _table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {str(r[0]) for r in rows}


def _safe_slug(raw: str, *, fallback: str = "general", max_len: int = 48) -> str:
    clean = re.sub(r"[^A-Za-z0-9._/-]+", "_", raw.strip()).strip("./_-")
    clean = re.sub(r"/{2,}", "/", clean)
    return clean[:max_len] if clean else fallback


def _map_hall(raw_hall: str | None, default: HallType = HallType.EVIDENTIARY) -> HallType:
    if not raw_hall:
        return default
    return _HALL_ALIAS_MAP.get(raw_hall.strip().lower(), default)


def _apply_pii_policy(text: str, *, pii_policy: str) -> tuple[str | None, bool, bool, list[str]]:
    """Apply Gate-0 PII policy; return (cleaned_or_None, redacted, quarantined_t3, findings)."""
    findings = scan_secrets_and_pii(text)
    if not findings:
        return text, False, False, []
    if pii_policy == "quarantine_t3":
        return None, False, True, findings
    scrubbed = _PEM_BLOCK_RE.sub("[REDACTED_PRIVATE_KEY]", text)
    scrubbed = scrub_secrets_and_pii(scrubbed)
    remaining = scan_secrets_and_pii(scrubbed)
    if remaining:
        return None, False, True, remaining
    return scrubbed, True, False, findings


def _append_t3_quarantine_entry(
    plumbing: GitPlumbing,
    *,
    source_id: str,
    raw_text: str,
    findings: list[str],
) -> None:
    q_path = plumbing.git_dir / "info" / "t3_quarantine.jsonl"
    q_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "source_id": source_id,
        "sha256": hashlib.sha256(raw_text.encode("utf-8", errors="replace")).hexdigest(),
        "findings": findings,
        "taint": "T3",
        "recorded_at": _utc_iso(),
    }
    with q_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    with contextlib.suppress(OSError):
        q_path.chmod(0o600)


def _ensure_cortex_config(
    plumbing: GitPlumbing, *, wing_mode: str = "dynamic", preset: str = "coding"
) -> None:
    cfg_path = plumbing.git_dir / "info" / "cortex_config.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {}
    if cfg_path.is_file():
        with contextlib.suppress(OSError, json.JSONDecodeError):
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                payload = loaded
    payload.setdefault("wing_mode", wing_mode)
    payload.setdefault("preset", preset)
    cfg_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _resolve_target_wing(raw_wing: str, *, preset: str = "coding") -> str:
    slug = _safe_slug(raw_wing.lower(), fallback="codebase", max_len=48)
    if preset == "research":
        if slug in VSM_WINGS or slug.startswith("federated/"):
            return slug
        return "codebase"
    if not validate_conceptual_transfer("migrated", "migrated", wing=slug):
        return slug
    # Fallback when running against strict v0.1/v0.2 gates that disallow dynamic wings
    return f"federated/{slug.replace('/', '_')}"


def _commit_drawer_safe(
    plumbing: GitPlumbing,
    drawer: DrawerRecord,
    *,
    seen_blobs: set[str],
    cache_shas: dict[str, str],
) -> tuple[str, bool]:
    """Commit drawer idempotently if content hash not already imported."""
    candidate_sha = plumbing.hash_object(drawer.content, write=False)
    if candidate_sha in seen_blobs:
        cache_shas.setdefault(drawer.drawer_id, candidate_sha)
        return candidate_sha, False
    blob_sha, _ = plumbing.commit_drawer(drawer)
    seen_blobs.add(blob_sha)
    cache_shas[drawer.drawer_id] = blob_sha
    return blob_sha, True


def _load_existing_shas(plumbing: GitPlumbing) -> set[str]:
    from git_cortex.cache import open_readonly_cache, resolve_cache_path  # noqa: PLC0415

    conn = open_readonly_cache(resolve_cache_path(plumbing.repo_path))
    if conn is None:
        return set()
    try:
        rows = conn.execute("SELECT sha FROM drawers").fetchall()
        return {str(r[0]) for r in rows}
    except sqlite3.Error:
        return set()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# MemPalace Read-Only Keyset Migrator
# ---------------------------------------------------------------------------


def _locate_chroma_db(src_root: Path) -> Path | None:
    for cand in (src_root / "palace" / "chroma.sqlite3", src_root / "chroma.sqlite3"):
        if cand.is_file() and cand.stat().st_size > 0:
            return cand
    return None


def _locate_shadow_db(src_root: Path) -> Path | None:
    for cand in (src_root / "palace_fts5_shadow.sqlite3", src_root / "palace.sqlite3"):
        if cand.is_file() and cand.stat().st_size > 0:
            return cand
    return None


def _fetch_chroma_meta_map(
    conn: sqlite3.Connection, batch_ids: list[int]
) -> dict[int, dict[str, Any]]:
    meta_map: dict[int, dict[str, Any]] = {eid: {} for eid in batch_ids}
    for offset in range(0, len(batch_ids), 500):
        chunk_json = json.dumps(batch_ids[offset : offset + 500])
        for mid, key, s_val, i_val, f_val, b_val in conn.execute(
            _SQL_CHROMA_META_BATCH, (chunk_json,)
        ).fetchall():
            val = next(
                (item for item in (s_val, i_val, f_val, b_val) if item is not None),
                None,
            )
            meta_map[int(mid)][str(key)] = val
    return meta_map


def _build_chroma_records(
    emb_rows: list[tuple[Any, ...]], meta_map: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for eid, emb_id, col_name in emb_rows:
        meta = meta_map.get(int(eid), {})
        doc_text = str(meta.get("chroma:document") or "")
        if not doc_text and str(col_name) == "mempalace_closets":
            continue
        records.append(
            {
                "pk": int(eid),
                "collection": str(col_name),
                "embedding_id": str(emb_id),
                "wing": str(meta.get("wing") or "general"),
                "room": str(meta.get("room") or "general"),
                "hall": str(meta.get("hall") or "evidentiary"),
                "source_file": str(meta.get("source_file") or ""),
                "filed_at": str(meta.get("filed_at") or ""),
                "agent": str(meta.get("added_by") or meta.get("agent") or ""),
                "document": doc_text,
            }
        )
    return records


def _iter_chroma_drawers(
    chroma_db: Path, batch_size: int, max_rows: int | None
) -> Iterable[tuple[int, list[dict[str, Any]]]]:
    conn = _open_ro_sqlite(chroma_db)
    if conn is None:
        return
    try:
        with contextlib.closing(conn):
            tables = _table_names(conn)
            if "embeddings" not in tables or "embedding_metadata" not in tables:
                return
            has_col_join = "segments" in tables and "collections" in tables
            emb_sql = _SQL_CHROMA_EMB_KEYSET if has_col_join else _SQL_CHROMA_EMB_MIN_KEYSET
            last_id = 0
            yielded = 0
            while True:
                take = min(batch_size, max_rows - yielded) if max_rows is not None else batch_size
                if take <= 0:
                    break
                emb_rows = conn.execute(emb_sql, (last_id, take)).fetchall()
                if not emb_rows:
                    break
                last_id = int(emb_rows[-1][0])
                meta_map = _fetch_chroma_meta_map(conn, [int(r[0]) for r in emb_rows])
                yielded += len(emb_rows)
                yield 1, _build_chroma_records(emb_rows, meta_map)
                if len(emb_rows) < take:
                    break
    except sqlite3.Error:
        return


def _build_shadow_records(rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for pk, col_name, emb_id, wing, room, hall, src_file, filed_at, doc, meta_j in rows:
        meta: dict[str, Any] = {}
        if meta_j:
            with contextlib.suppress(json.JSONDecodeError, TypeError):
                loaded = json.loads(str(meta_j))
                if isinstance(loaded, dict):
                    meta = loaded
        records.append(
            {
                "pk": int(pk),
                "collection": str(col_name or ""),
                "embedding_id": str(emb_id or f"row_{pk}"),
                "wing": str(wing or "general"),
                "room": str(room or "general"),
                "hall": str(hall or "evidentiary"),
                "source_file": str(src_file or ""),
                "filed_at": str(filed_at or ""),
                "agent": str(meta.get("added_by") or meta.get("agent") or ""),
                "document": str(doc or ""),
            }
        )
    return records


def _iter_shadow_drawers(
    shadow_db: Path, batch_size: int, max_rows: int | None
) -> Iterable[tuple[int, list[dict[str, Any]]]]:
    conn = _open_ro_sqlite(shadow_db)
    if conn is None:
        return
    try:
        with contextlib.closing(conn):
            if "palace_rows" not in _table_names(conn):
                return
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(palace_rows)").fetchall()}
            sql = _SQL_SHADOW_ROWID_KEYSET if "row_id" in cols else _SQL_SHADOW_ID_KEYSET
            last_pk = -1
            yielded = 0
            while True:
                take = min(batch_size, max_rows - yielded) if max_rows is not None else batch_size
                if take <= 0:
                    break
                rows = conn.execute(sql, (last_pk, take)).fetchall()
                if not rows:
                    break
                last_pk = int(rows[-1][0])
                yielded += len(rows)
                yield 1, _build_shadow_records(rows)
                if len(rows) < take:
                    break
    except sqlite3.Error:
        return


def _is_diary_record(rec: dict[str, Any]) -> bool:
    wing_low = str(rec.get("wing") or "").lower()
    room_low = str(rec.get("room") or "").lower()
    return room_low == "diary" or wing_low.startswith(("diary", "wing_diary"))


def _commit_migrated_drawer(
    rec: dict[str, Any],
    cleaned: str,
    plumbing: GitPlumbing,
    *,
    is_diary: bool,
    now_iso: str,
    seen_blobs: set[str],
    drawer_shas: dict[str, str],
    wing_shas: dict[str, str],
    stats: dict[str, Any],
) -> None:
    wing = _resolve_target_wing(str(rec["wing"]), preset="general")
    room = _safe_slug(str(rec["room"]), fallback="general")
    trailers = {"Epistemic-Tier": EpistemicTier.VERIFIED.value}
    if rec.get("source_file"):
        trailers["Source-File"] = str(rec["source_file"])[:160]
    if rec.get("agent"):
        trailers["Agent-Name"] = str(rec["agent"])[:64]
    drawer = DrawerRecord(
        drawer_id=_safe_slug(str(rec["embedding_id"]), fallback=f"mp_{rec['pk']}", max_len=56),
        wing=wing,
        hall=_map_hall(str(rec["hall"])),
        room=room,
        content=cleaned,
        aaak_cue=f"MP:{wing}:{room}"[:120],
        why_link=f"Migrated from {rec.get('source_file') or 'mempalace'}"[:160],
        trailers=trailers,
        created_at=str(rec.get("filed_at") or now_iso),
    )
    blob_sha, committed = _commit_drawer_safe(
        plumbing, drawer, seen_blobs=seen_blobs, cache_shas=drawer_shas
    )
    wing_shas[wing] = blob_sha
    if committed:
        stats["drawers_committed"] += 1
        if is_diary:
            stats["diaries_committed"] += 1


def _migrate_single_drawer(
    rec: dict[str, Any],
    plumbing: GitPlumbing | None,
    *,
    pii_policy: str,
    dry_run: bool,
    now_iso: str,
    seen_blobs: set[str],
    drawer_shas: dict[str, str],
    wing_shas: dict[str, str],
    stats: dict[str, Any],
) -> None:
    doc_txt = str(rec.get("document") or "")
    if not doc_txt.strip():
        return
    is_diary = _is_diary_record(rec)
    stats["drawers_scanned"] += 1
    stats["diaries_scanned"] += int(is_diary)
    cleaned, redacted, quarantined, findings = _apply_pii_policy(doc_txt, pii_policy=pii_policy)
    stats["redacted_count"] += int(redacted)
    if quarantined or not cleaned:
        if quarantined:
            stats["quarantined_t3_count"] += 1
            if not dry_run and plumbing is not None:
                _append_t3_quarantine_entry(
                    plumbing,
                    source_id=str(rec["embedding_id"]),
                    raw_text=doc_txt,
                    findings=findings,
                )
        return

    wing = _resolve_target_wing(str(rec["wing"]), preset="general")
    stats["drawers_would_commit"] += 1
    stats["wings_touched"].add(wing)
    if not dry_run and plumbing is not None:
        _commit_migrated_drawer(
            rec,
            cleaned,
            plumbing,
            is_diary=is_diary,
            now_iso=now_iso,
            seen_blobs=seen_blobs,
            drawer_shas=drawer_shas,
            wing_shas=wing_shas,
            stats=stats,
        )


def _migrate_drawers_stage(
    src_root: Path,
    plumbing: GitPlumbing | None,
    *,
    pii_policy: str,
    dry_run: bool,
    batch_size: int,
    max_rows: int | None,
    seen_blobs: set[str],
    drawer_shas: dict[str, str],
    wing_shas: dict[str, str],
    stats: dict[str, Any],
) -> None:
    chroma_db = _locate_chroma_db(src_root)
    shadow_db = _locate_shadow_db(src_root)
    stats["chroma_db_present"] = chroma_db is not None
    stats["shadow_db_present"] = shadow_db is not None
    iterator = (
        _iter_chroma_drawers(chroma_db, batch_size, max_rows)
        if chroma_db is not None
        else _iter_shadow_drawers(shadow_db, batch_size, max_rows)
        if shadow_db is not None
        else ()
    )
    now_iso = _utc_iso()
    for batch_inc, records in iterator:
        stats["keyset_batches"] += batch_inc
        for rec in records:
            _migrate_single_drawer(
                rec,
                plumbing,
                pii_policy=pii_policy,
                dry_run=dry_run,
                now_iso=now_iso,
                seen_blobs=seen_blobs,
                drawer_shas=drawer_shas,
                wing_shas=wing_shas,
                stats=stats,
            )


def _ensure_kg_anchor(
    plumbing: GitPlumbing,
    seen_blobs: set[str],
    drawer_shas: dict[str, str],
    wing_shas: dict[str, str],
) -> str:
    if wing_shas:
        return next(iter(wing_shas.values()))
    anchor = DrawerRecord(
        drawer_id="mp_kg_anchor",
        wing=_resolve_target_wing("architecture", preset="general"),
        hall=HallType.EVIDENTIARY,
        room="mempalace_kg",
        content="MemPalace migrated bitemporal knowledge graph anchor",
        aaak_cue="MP:KG:ANCHOR",
        created_at=_utc_iso(),
    )
    blob_sha, _ = _commit_drawer_safe(
        plumbing, anchor, seen_blobs=seen_blobs, cache_shas=drawer_shas
    )
    wing_shas[anchor.wing] = blob_sha
    return blob_sha


def _scan_kg_entities(conn: sqlite3.Connection, batch_size: int, stats: dict[str, Any]) -> None:
    last_eid = ""
    while True:
        ents = conn.execute(_SQL_KG_ENTITIES_KEYSET, (last_eid, batch_size)).fetchall()
        if not ents:
            break
        stats["keyset_batches"] += 1
        stats["entities_scanned"] += len(ents)
        last_eid = str(ents[-1][0])
        if len(ents) < batch_size:
            break


def _migrate_single_triple(
    row: tuple[Any, ...],
    plumbing: GitPlumbing | None,
    *,
    pii_policy: str,
    dry_run: bool,
    now_iso: str,
    seen_blobs: set[str],
    drawer_shas: dict[str, str],
    wing_shas: dict[str, str],
    stats: dict[str, Any],
) -> str:
    tid, subj, pred, obj, v_from, v_to, _c, _sc, _sf, s_drw, _ad, ext_at = row
    tid_str = str(tid)
    stats["triples_scanned"] += 1
    raw_triple = f"{subj} {pred} {obj}"
    cleaned, redacted, quarantined, findings = _apply_pii_policy(raw_triple, pii_policy=pii_policy)
    if redacted:
        stats["redacted_count"] += 1
    if quarantined or cleaned is None:
        if quarantined:
            stats["quarantined_t3_count"] += 1
            if not dry_run and plumbing is not None:
                _append_t3_quarantine_entry(
                    plumbing, source_id=tid_str, raw_text=raw_triple, findings=findings
                )
        return tid_str
    stats["triples_would_commit"] += 1
    if dry_run or plumbing is None:
        return tid_str
    target_oid = drawer_shas.get(str(s_drw or "")) or _ensure_kg_anchor(
        plumbing, seen_blobs, drawer_shas, wing_shas
    )
    triple = BitemporalTriple(
        subject=scrub_secrets_and_pii(str(subj)).replace("|", "/"),
        predicate=scrub_secrets_and_pii(str(pred)).replace("|", "/"),
        obj=scrub_secrets_and_pii(str(obj)).replace("|", "/"),
        valid_from=str(v_from or now_iso),
        valid_to=str(v_to) if v_to else None,
        tx_at=str(ext_at or now_iso),
        note_sha=target_oid,
    )
    plumbing.append_note_line(
        "refs/notes/bitemporal",
        target_oid,
        encode_bitemporal_note(triple, note_sha=target_oid),
    )
    stats["triples_committed"] += 1
    return tid_str


def _migrate_kg_stage(
    src_root: Path,
    plumbing: GitPlumbing | None,
    *,
    pii_policy: str,
    dry_run: bool,
    batch_size: int,
    seen_blobs: set[str],
    drawer_shas: dict[str, str],
    wing_shas: dict[str, str],
    stats: dict[str, Any],
) -> None:
    kg_db = src_root / "knowledge_graph.sqlite3"
    stats["kg_db_present"] = kg_db.is_file()
    conn = _open_ro_sqlite(kg_db)
    if conn is None:
        return
    now_iso = _utc_iso()
    try:
        with contextlib.closing(conn):
            tables = _table_names(conn)
            if "entities" in tables:
                _scan_kg_entities(conn, batch_size, stats)
            if "triples" not in tables:
                return
            last_tid = ""
            while True:
                tris = conn.execute(_SQL_KG_TRIPLES_KEYSET, (last_tid, batch_size)).fetchall()
                if not tris:
                    break
                stats["keyset_batches"] += 1
                for row in tris:
                    last_tid = _migrate_single_triple(
                        row,
                        plumbing,
                        pii_policy=pii_policy,
                        dry_run=dry_run,
                        now_iso=now_iso,
                        seen_blobs=seen_blobs,
                        drawer_shas=drawer_shas,
                        wing_shas=wing_shas,
                        stats=stats,
                    )
                if len(tris) < batch_size:
                    break
    except sqlite3.Error:
        return


def _load_json_records(path: Path, wrapper_key: str) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(raw, dict) and isinstance(raw.get(wrapper_key), list):
        return [r for r in raw[wrapper_key] if isinstance(r, dict)]
    if isinstance(raw, list):
        return [r for r in raw if isinstance(r, dict)]
    return []


def _resolve_tunnel_endpoint(
    wing_raw: str,
    did_raw: str | None,
    drawer_shas: dict[str, str],
    wing_shas: dict[str, str],
) -> str | None:
    if did_raw and did_raw in drawer_shas:
        return drawer_shas[did_raw]
    return wing_shas.get(_resolve_target_wing(wing_raw, preset="general"))


def _commit_tunnel_list(
    tunnels: list[dict[str, Any]],
    plumbing: GitPlumbing,
    *,
    pii_policy: str,
    drawer_shas: dict[str, str],
    wing_shas: dict[str, str],
    stats: dict[str, Any],
) -> None:
    for t in tunnels:
        src_raw = t.get("source")
        dst_raw = t.get("target")
        src_ep: dict[str, Any] = src_raw if isinstance(src_raw, dict) else {}
        dst_ep: dict[str, Any] = dst_raw if isinstance(dst_raw, dict) else {}
        src_did = str(src_ep["drawer_id"]) if src_ep.get("drawer_id") else None
        dst_did = str(dst_ep["drawer_id"]) if dst_ep.get("drawer_id") else None
        src_sha = _resolve_tunnel_endpoint(
            str(src_ep.get("wing") or "coding"), src_did, drawer_shas, wing_shas
        )
        dst_sha = _resolve_tunnel_endpoint(
            str(dst_ep.get("wing") or "coding"), dst_did, drawer_shas, wing_shas
        )
        if not src_sha or not dst_sha:
            continue
        label = str(t.get("label") or f"{src_ep.get('room', 'a')}<->{dst_ep.get('room', 'b')}")
        cleaned, _, quarantined, _ = _apply_pii_policy(label, pii_policy=pii_policy)
        if quarantined or not cleaned:
            continue
        edge = TunnelEdge(
            src_sha=src_sha,
            dst_sha=dst_sha,
            hall=HallType.FORMAL_ISOMORPHISM,
            boundary_object=cleaned[:120],
            weight=float(t.get("strength", 0.85) or 0.85),
            direction="bi",
            epistemic_tier=EpistemicTier.VERIFIED,
            created_at=str(t.get("created_at") or _utc_iso()),
        )
        plumbing.append_note_line("refs/notes/tunnels", src_sha, encode_tunnel_note(edge))
        stats["tunnels_committed"] += 1


def _commit_hallway_list(
    hallways: list[dict[str, Any]],
    plumbing: GitPlumbing,
    *,
    pii_policy: str,
    drawer_shas: dict[str, str],
    wing_shas: dict[str, str],
    stats: dict[str, Any],
) -> None:
    for hw in hallways:
        anchor_sha = _resolve_tunnel_endpoint(
            str(hw.get("wing") or "coding"), None, drawer_shas, wing_shas
        )
        if not anchor_sha:
            continue
        raw_hw = f"hallway:{hw.get('entity_a') or ''}<->{hw.get('entity_b') or ''}"
        cleaned, _, quarantined, _ = _apply_pii_policy(raw_hw, pii_policy=pii_policy)
        if quarantined or not cleaned:
            continue
        edge = TunnelEdge(
            src_sha=anchor_sha,
            dst_sha=anchor_sha,
            hall=HallType.METHODOLOGICAL,
            boundary_object=cleaned[:120],
            weight=min(1.0, max(0.1, float(hw.get("strength", 0.8) or 0.8))),
            direction="bi",
            epistemic_tier=EpistemicTier.VERIFIED,
            created_at=str(hw.get("created_at") or _utc_iso()),
        )
        plumbing.append_note_line("refs/notes/tunnels", anchor_sha, encode_tunnel_note(edge))
        stats["hallways_committed"] += 1


def _migrate_tunnels_and_identity(
    src_root: Path,
    plumbing: GitPlumbing | None,
    *,
    pii_policy: str,
    dry_run: bool,
    seen_blobs: set[str],
    drawer_shas: dict[str, str],
    wing_shas: dict[str, str],
    stats: dict[str, Any],
) -> None:
    tunnels = _load_json_records(src_root / "tunnels.json", "tunnels")
    hallways = _load_json_records(src_root / "hallways.json", "hallways")
    stats["tunnels_scanned"] = len(tunnels)
    stats["hallways_scanned"] = len(hallways)

    if not dry_run and plumbing is not None:
        _commit_tunnel_list(
            tunnels,
            plumbing,
            pii_policy=pii_policy,
            drawer_shas=drawer_shas,
            wing_shas=wing_shas,
            stats=stats,
        )
        _commit_hallway_list(
            hallways,
            plumbing,
            pii_policy=pii_policy,
            drawer_shas=drawer_shas,
            wing_shas=wing_shas,
            stats=stats,
        )

    id_file = src_root / "identity.txt"
    if id_file.is_file():
        stats["identity_found"] = True
        raw_id = id_file.read_text(encoding="utf-8", errors="replace").strip()
        cleaned, redacted, quarantined, findings = _apply_pii_policy(raw_id, pii_policy=pii_policy)
        if redacted:
            stats["redacted_count"] += 1
        if quarantined or not cleaned:
            if quarantined:
                stats["quarantined_t3_count"] += 1
                if not dry_run and plumbing is not None:
                    _append_t3_quarantine_entry(
                        plumbing, source_id="identity.txt", raw_text=raw_id, findings=findings
                    )
        elif not dry_run and plumbing is not None:
            id_path = plumbing.git_dir / "info" / "cortex_identity.txt"
            id_path.write_text(cleaned + "\n", encoding="utf-8")
            with contextlib.suppress(OSError):
                id_path.chmod(0o600)
            id_drawer = DrawerRecord(
                drawer_id="layer0_identity",
                wing=_resolve_target_wing("coding", preset="general"),
                hall=HallType.MNEMONIC_INDEX,
                room="identity",
                content=cleaned,
                aaak_cue="LAYER0:IDENTITY",
                created_at=_utc_iso(),
            )
            _commit_drawer_safe(plumbing, id_drawer, seen_blobs=seen_blobs, cache_shas=drawer_shas)


def migrate_mempalace(
    source_dir: Path | str,
    repo_dir: Path | str,
    *,
    pii_policy: str = "redact",
    dry_run: bool = False,
    batch_size: int = 1000,
    max_rows: int | None = None,
) -> dict[str, Any]:
    """Strictly read-only (?mode=ro) keyset-paginated migration from ~/.mempalace to git-cortex."""
    eff_policy = pii_policy.strip().lower()
    if eff_policy not in ("redact", "quarantine_t3"):
        raise ValueError(
            f"Unsupported pii_policy {pii_policy!r}; expected 'redact' or 'quarantine_t3'"
        )
    eff_batch = max(1, min(int(batch_size), 1000))
    src_root = Path(source_dir).expanduser().resolve()
    dst_root = Path(repo_dir).expanduser().resolve()
    if not src_root.is_dir():
        raise FileNotFoundError(f"MemPalace source directory not found: {src_root}")

    stats: dict[str, Any] = {
        "ok": True,
        "source_dir": str(src_root),
        "repo_dir": str(dst_root),
        "dry_run": dry_run,
        "pii_policy": eff_policy,
        "batch_size": eff_batch,
        "chroma_db_present": False,
        "shadow_db_present": False,
        "kg_db_present": False,
        "identity_found": False,
        "keyset_batches": 0,
        "drawers_scanned": 0,
        "drawers_would_commit": 0,
        "drawers_committed": 0,
        "diaries_scanned": 0,
        "diaries_committed": 0,
        "entities_scanned": 0,
        "triples_scanned": 0,
        "triples_would_commit": 0,
        "triples_committed": 0,
        "tunnels_scanned": 0,
        "tunnels_committed": 0,
        "hallways_scanned": 0,
        "hallways_committed": 0,
        "redacted_count": 0,
        "quarantined_t3_count": 0,
        "wings_touched": set(),
    }

    plumbing: GitPlumbing | None = None
    seen_blobs: set[str] = set()
    drawer_shas: dict[str, str] = {}
    wing_shas: dict[str, str] = {}
    if not dry_run:
        plumbing = GitPlumbing(dst_root, use_reftable=True)
        if not (dst_root / ".git").exists() and not (dst_root / "HEAD").is_file():
            plumbing.init_cortex_repo()
        _ensure_cortex_config(plumbing, wing_mode="dynamic", preset="general")
        seen_blobs = _load_existing_shas(plumbing)

    try:
        _migrate_drawers_stage(
            src_root,
            plumbing,
            pii_policy=eff_policy,
            dry_run=dry_run,
            batch_size=eff_batch,
            max_rows=max_rows,
            seen_blobs=seen_blobs,
            drawer_shas=drawer_shas,
            wing_shas=wing_shas,
            stats=stats,
        )
        _migrate_kg_stage(
            src_root,
            plumbing,
            pii_policy=eff_policy,
            dry_run=dry_run,
            batch_size=eff_batch,
            seen_blobs=seen_blobs,
            drawer_shas=drawer_shas,
            wing_shas=wing_shas,
            stats=stats,
        )
        _migrate_tunnels_and_identity(
            src_root,
            plumbing,
            pii_policy=eff_policy,
            dry_run=dry_run,
            seen_blobs=seen_blobs,
            drawer_shas=drawer_shas,
            wing_shas=wing_shas,
            stats=stats,
        )
        if not dry_run and plumbing is not None:
            from git_cortex.cache import rebuild_cache  # noqa: PLC0415

            stats["cache"] = rebuild_cache(plumbing, incremental=True, enable_qvec=True)
    finally:
        if plumbing is not None:
            plumbing.close()

    stats["wings_touched"] = sorted(stats["wings_touched"])
    return stats


# ---------------------------------------------------------------------------
# 8-Format Conversation Parser + .gitignore Repo Miner + Incremental Sweeper
# ---------------------------------------------------------------------------


def strip_noise(text: str) -> str:
    """Strip Claude Code / Antigravity / hook noise tags while preserving user prose."""
    cleaned = text
    for pat in _NOISE_TAG_RES:
        cleaned = pat.sub("", cleaned)
    for pat in _NOISE_LINE_RES:
        cleaned = pat.sub("", cleaned)
    cleaned = _HOOK_CHROME_RE.sub("", cleaned)
    cleaned = _COLLAPSED_RE.sub("", cleaned)
    cleaned = _TOKENS_EXPAND_RE.sub("", cleaned)
    cleaned = _USER_REQUEST_WRAP_RE.sub("", cleaned)
    cleaned = re.sub(r"\n{4,}", "\n\n\n", cleaned)
    return cleaned.strip()


def _flatten_dict_block(block: dict[str, Any]) -> str:
    btype = str(block.get("type") or "")
    if btype == "text":
        return str(block.get("text") or "")
    if btype == "tool_use":
        name = str(block.get("name") or "Tool")
        inp = json.dumps(block.get("input") or {}, ensure_ascii=False)[:200]
        return f"[{name}] {inp}"
    if btype == "tool_result":
        res = _flatten_blocks(block.get("content") or "")
        return f"-> {res[:500]}" if res else ""
    if "text" in block:
        return str(block.get("text") or "")
    return ""


def _flatten_blocks(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, dict):
        return str(content.get("text") or "").strip()
    if not isinstance(content, list):
        return ""
    parts = [
        block if isinstance(block, str) else _flatten_dict_block(block)
        for block in content
        if isinstance(block, (str, dict))
    ]
    return "\n".join(p for p in parts if p).strip()


def _parse_claude_code_jsonl(lines: list[str]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for idx, line in enumerate(lines, start=1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        etype = entry.get("type")
        msg = entry.get("message")
        if etype not in ("user", "human", "assistant") or not isinstance(msg, dict):
            continue
        role = "user" if etype in ("user", "human") else "assistant"
        text = strip_noise(_flatten_blocks(msg.get("content", "")))
        if not text:
            continue
        records.append(
            {
                "format": "claude_code",
                "session_id": str(
                    entry.get("sessionId") or entry.get("session_id") or "claude_session"
                ),
                "uuid": str(entry.get("uuid") or f"line_{idx}"),
                "timestamp": str(entry.get("timestamp") or ""),
                "line_no": idx,
                "role": role,
                "text": text,
            }
        )
    return records


def _extract_codex_message(payload: dict[str, Any]) -> tuple[str, str] | None:
    ptype = payload.get("type")
    if ptype in ("user_message", "agent_message"):
        msg = payload.get("message")
        if isinstance(msg, str):
            return ("user" if ptype == "user_message" else "assistant"), msg
    if ptype == "message":
        raw_role = str(payload.get("role") or "")
        if raw_role in ("user", "assistant"):
            return raw_role, _flatten_blocks(payload.get("content", ""))
    return None


def _parse_codex_jsonl(lines: list[str]) -> list[dict[str, Any]]:
    has_meta = False
    session_id = "codex_session"
    records: list[dict[str, Any]] = []
    for idx, line in enumerate(lines, start=1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        etype = entry.get("type")
        if etype == "session_meta":
            has_meta = True
            payload = entry.get("payload")
            if isinstance(payload, dict) and payload.get("id"):
                session_id = str(payload["id"])
            continue
        if etype not in ("event_msg", "response_item"):
            continue
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            continue
        extracted = _extract_codex_message(payload)
        if extracted is None:
            continue
        role, raw_msg = extracted
        text = strip_noise(raw_msg)
        if not text:
            continue
        records.append(
            {
                "format": "codex",
                "session_id": session_id,
                "uuid": str(entry.get("id") or f"codex_{idx}"),
                "timestamp": str(entry.get("timestamp") or ""),
                "line_no": idx,
                "role": role,
                "text": text,
            }
        )
    return records if has_meta and records else []


def _parse_gemini_cli_json(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
        return []
    session_id = str(data.get("sessionId") or data.get("id") or "gemini_session")
    records: list[dict[str, Any]] = []
    for idx, entry in enumerate(data["messages"], start=1):
        if not isinstance(entry, dict):
            continue
        etype = str(entry.get("type") or entry.get("role") or "")
        if etype not in ("user", "gemini", "model", "assistant"):
            continue
        role = "user" if etype == "user" else "assistant"
        text = strip_noise(_flatten_blocks(entry.get("content", [])))
        if not text:
            continue
        records.append(
            {
                "format": "gemini_cli",
                "session_id": session_id,
                "uuid": str(entry.get("id") or f"gem_{idx}"),
                "timestamp": str(entry.get("timestamp") or ""),
                "line_no": idx,
                "role": role,
                "text": text,
            }
        )
    return records


def _parse_gemini_cli_jsonl(lines: list[str]) -> list[dict[str, Any]]:
    has_meta = False
    session_id = "gemini_session"
    records: list[dict[str, Any]] = []
    for idx, line in enumerate(lines, start=1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        etype = entry.get("type")
        if etype == "session_metadata":
            has_meta = True
            if entry.get("sessionId") or entry.get("id"):
                session_id = str(entry.get("sessionId") or entry.get("id"))
            continue
        if not has_meta or etype not in ("user", "gemini"):
            continue
        text = strip_noise(_flatten_blocks(entry.get("content", [])))
        if not text:
            continue
        records.append(
            {
                "format": "gemini_cli",
                "session_id": session_id,
                "uuid": str(entry.get("id") or f"gem_{idx}"),
                "timestamp": str(entry.get("timestamp") or ""),
                "line_no": idx,
                "role": "user" if etype == "user" else "assistant",
                "text": text,
            }
        )
    return records if has_meta and records else []


def _parse_agy_transcript_jsonl(lines: list[str], source_stem: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for idx, line in enumerate(lines, start=1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict) or "step_index" not in entry:
            continue
        src = str(entry.get("source") or "")
        etype = str(entry.get("type") or "")
        if etype == "SYSTEM_MESSAGE" or src.startswith("SYSTEM"):
            continue
        role = "user" if etype == "USER_INPUT" or src.startswith("USER") else "assistant"
        raw_content = str(entry.get("content") or "")
        cleaned = strip_noise(raw_content)
        if not cleaned and isinstance(entry.get("tool_calls"), list):
            names = [
                str(tc.get("name") or "") for tc in entry["tool_calls"] if isinstance(tc, dict)
            ]
            cleaned = f"[tool_calls: {', '.join(n for n in names if n)}]" if names else ""
        if not cleaned:
            continue
        records.append(
            {
                "format": "agy_transcript",
                "session_id": str(entry.get("conversation_id") or source_stem),
                "uuid": f"step_{entry.get('step_index')}_{idx}",
                "timestamp": str(entry.get("created_at") or ""),
                "line_no": idx,
                "role": role,
                "text": cleaned,
            }
        )
    return records


def _extract_claude_ai_convos(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, dict) and ("chat_messages" in data or "messages" in data):
        return [data]
    if not (isinstance(data, list) and data and isinstance(data[0], dict)):
        return []
    first = data[0]
    if "chat_messages" in first or "messages" in first:
        return [c for c in data if isinstance(c, dict)]
    if "role" in first or "sender" in first:
        return [{"uuid": "claude_ai_flat", "messages": data}]
    return []


def _parse_claude_ai_json(data: Any) -> list[dict[str, Any]]:
    convos = _extract_claude_ai_convos(data)
    records: list[dict[str, Any]] = []
    for c_idx, convo in enumerate(convos):
        sid = str(convo.get("uuid") or convo.get("id") or f"claude_ai_{c_idx}")
        msgs = convo.get("chat_messages") or convo.get("messages") or []
        if not isinstance(msgs, list):
            continue
        for m_idx, item in enumerate(msgs, start=1):
            if not isinstance(item, dict):
                continue
            raw_role = str(item.get("role") or item.get("sender") or "")
            if raw_role not in ("user", "human", "assistant", "ai"):
                continue
            role = "user" if raw_role in ("user", "human") else "assistant"
            raw_txt = _flatten_blocks(item.get("content", "")) or str(item.get("text") or "")
            text = strip_noise(raw_txt)
            if not text:
                continue
            records.append(
                {
                    "format": "claude_ai",
                    "session_id": sid,
                    "uuid": str(item.get("uuid") or f"ca_{m_idx}"),
                    "timestamp": str(item.get("created_at") or ""),
                    "line_no": m_idx,
                    "role": role,
                    "text": text,
                }
            )
    return records


def _walk_chatgpt_mapping(convo: dict[str, Any], idx_hint: int) -> list[dict[str, Any]]:
    mapping = convo.get("mapping")
    if not isinstance(mapping, dict):
        return []
    sid = str(convo.get("id") or convo.get("conversation_id") or f"chatgpt_{idx_hint}")
    root_id = next(
        (
            nid
            for nid, node in mapping.items()
            if isinstance(node, dict) and node.get("parent") is None and node.get("message") is None
        ),
        next(
            (
                nid
                for nid, node in mapping.items()
                if isinstance(node, dict) and node.get("parent") is None
            ),
            None,
        ),
    )
    records: list[dict[str, Any]] = []
    visited: set[str] = set()
    cur = root_id
    step = 0
    while cur and cur not in visited:
        visited.add(cur)
        node = mapping.get(cur) or {}
        msg = node.get("message") if isinstance(node, dict) else None
        if isinstance(msg, dict):
            role = str((msg.get("author") or {}).get("role") or "")
            content = msg.get("content") or {}
            parts = content.get("parts") if isinstance(content, dict) else []
            text = " ".join(str(p) for p in (parts or []) if isinstance(p, str)).strip()
            if role in ("user", "assistant") and text:
                step += 1
                records.append(
                    {
                        "format": "chatgpt",
                        "session_id": sid,
                        "uuid": str(msg.get("id") or cur),
                        "timestamp": str(msg.get("create_time") or ""),
                        "line_no": step,
                        "role": role,
                        "text": strip_noise(text),
                    }
                )
        children = node.get("children") if isinstance(node, dict) else []
        cur = str(children[0]) if isinstance(children, list) and children else None
    return records


def _parse_chatgpt_json(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, dict) and "mapping" in data:
        return _walk_chatgpt_mapping(data, 0)
    if isinstance(data, list) and data and isinstance(data[0], dict) and "mapping" in data[0]:
        out: list[dict[str, Any]] = []
        for idx, convo in enumerate(data):
            if isinstance(convo, dict):
                out.extend(_walk_chatgpt_mapping(convo, idx))
        return out
    return []


def _parse_slack_json(data: Any, source_stem: str) -> list[dict[str, Any]]:
    if not isinstance(data, list) or not any(
        isinstance(x, dict) and x.get("type") == "message" for x in data
    ):
        return []
    records: list[dict[str, Any]] = []
    seen_speakers: dict[str, str] = {}
    last_role = "assistant"
    for idx, item in enumerate(data, start=1):
        if not isinstance(item, dict) or item.get("type") != "message":
            continue
        raw_user = str(item.get("user") or item.get("username") or "").strip()
        text = strip_noise(str(item.get("text") or ""))
        if not raw_user or not text:
            continue
        user = re.sub(r"[\[\]\n\r\x00-\x1f]", "_", raw_user)
        if user not in seen_speakers:
            seen_speakers[user] = "user" if last_role == "assistant" else "assistant"
        last_role = seen_speakers[user]
        records.append(
            {
                "format": "slack",
                "session_id": source_stem,
                "uuid": str(item.get("ts") or f"slack_{idx}"),
                "timestamp": str(item.get("ts") or ""),
                "line_no": idx,
                "role": seen_speakers[user],
                "text": f"[{user}] {text}",
            }
        )
    return records


def _parse_markdown_transcript(text: str, source_stem: str) -> list[dict[str, Any]]:
    cleaned = strip_noise(text)
    if not cleaned:
        return []
    lines = cleaned.splitlines()
    has_gt = any(ln.strip().startswith(">") for ln in lines)
    if has_gt:
        records: list[dict[str, Any]] = []
        i = 0
        idx = 0
        while i < len(lines):
            if lines[i].strip().startswith(">"):
                user_msg = lines[i].strip()[1:].strip()
                i += 1
                ai_buf: list[str] = []
                while i < len(lines) and not lines[i].strip().startswith((">", "---")):
                    ai_buf.append(lines[i])
                    i += 1
                idx += 1
                records.append(
                    {
                        "format": "markdown",
                        "session_id": source_stem,
                        "uuid": f"md_u_{idx}",
                        "timestamp": "",
                        "line_no": idx,
                        "role": "user",
                        "text": user_msg,
                    }
                )
                ai_txt = "\n".join(ai_buf).strip()
                if ai_txt:
                    idx += 1
                    records.append(
                        {
                            "format": "markdown",
                            "session_id": source_stem,
                            "uuid": f"md_a_{idx}",
                            "timestamp": "",
                            "line_no": idx,
                            "role": "assistant",
                            "text": ai_txt,
                        }
                    )
            else:
                i += 1
        if records:
            return records
    return [
        {
            "format": "markdown",
            "session_id": source_stem,
            "uuid": "md_doc_1",
            "timestamp": "",
            "line_no": 1,
            "role": "user",
            "text": cleaned,
        }
    ]


def parse_conversation_file(path: Path) -> tuple[str, list[dict[str, Any]]]:
    """Auto-detect and parse any of the 8 supported conversation formats."""
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    if not raw.strip():
        return "markdown", []
    ext = path.suffix.lower()
    if ext in (".jsonl", ".json") or raw.lstrip()[:1] in ("{", "["):
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if ext == ".jsonl" or len(lines) > 1:
            for fmt_name, parsed in (
                ("codex", _parse_codex_jsonl(lines)),
                ("gemini_cli", _parse_gemini_cli_jsonl(lines)),
                ("agy_transcript", _parse_agy_transcript_jsonl(lines, path.stem)),
                ("claude_code", _parse_claude_code_jsonl(lines)),
            ):
                if parsed:
                    return fmt_name, parsed
        with contextlib.suppress(json.JSONDecodeError):
            data = json.loads(raw)
            for fmt_name, parsed in (
                ("gemini_cli", _parse_gemini_cli_json(data)),
                ("chatgpt", _parse_chatgpt_json(data)),
                ("claude_ai", _parse_claude_ai_json(data)),
                ("slack", _parse_slack_json(data, path.stem)),
            ):
                if parsed:
                    return fmt_name, parsed
    return "markdown", _parse_markdown_transcript(raw, path.stem)


# ---------------------------------------------------------------------------
# .gitignore Matcher & Incremental Sweeper DB
# ---------------------------------------------------------------------------


class _GitignoreDir:
    def __init__(self, base: Path, rules: list[tuple[str, bool, bool, bool]]) -> None:
        self.base = base
        self.rules = rules

    @classmethod
    def from_dir(cls, dir_path: Path) -> _GitignoreDir | None:
        gi = dir_path / ".gitignore"
        if not gi.is_file():
            return None
        rules: list[tuple[str, bool, bool, bool]] = []
        for raw in gi.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            negated = line.startswith("!")
            if negated:
                line = line[1:]
            anchored = line.startswith("/")
            line = line.lstrip("/")
            dir_only = line.endswith("/")
            line = line.rstrip("/")
            if line:
                rules.append((line, anchored, dir_only, negated))
        return cls(dir_path, rules) if rules else None

    def matches(self, path: Path, *, is_dir: bool) -> bool | None:
        try:
            rel = path.relative_to(self.base).as_posix()
        except ValueError:
            return None
        parts = rel.split("/")
        decision: bool | None = None
        for pat, anchored, dir_only, negated in self.rules:
            if dir_only and not is_dir and len(parts) <= 1:
                continue
            target = parts if (is_dir or not dir_only) else parts[:-1]
            pat_parts = pat.split("/")
            matched = (
                self._match_parts(target, pat_parts)
                if (anchored or len(pat_parts) > 1)
                else any(fnmatch.fnmatch(p, pat) for p in target)
            )
            if matched:
                decision = not negated
        return decision

    def _match_parts(self, parts: list[str], pat_parts: list[str]) -> bool:
        def _rec(pi: int, qi: int) -> bool:
            if qi == len(pat_parts):
                return True
            if pi == len(parts):
                return all(x == "**" for x in pat_parts[qi:])
            if pat_parts[qi] == "**":
                return _rec(pi, qi + 1) or _rec(pi + 1, qi)
            return fnmatch.fnmatch(parts[pi], pat_parts[qi]) and _rec(pi + 1, qi + 1)

        return _rec(0, 0)


def _is_gitignored(path: Path, matchers: list[_GitignoreDir], *, is_dir: bool) -> bool:
    ignored = False
    for m in matchers:
        dec = m.matches(path, is_dir=is_dir)
        if dec is not None:
            ignored = dec
    return ignored


def _should_accept_repo_file(entry: Path, matchers: list[_GitignoreDir]) -> bool:
    if entry.name in _SKIP_FILES or entry.suffix.lower() not in _READABLE_EXTS:
        return False
    return not _is_gitignored(entry, matchers, is_dir=False)


def _should_enter_repo_dir(entry: Path, matchers: list[_GitignoreDir]) -> bool:
    if entry.name in _SKIP_DIRS or entry.name.endswith(".egg-info"):
        return False
    return not _is_gitignored(entry, matchers, is_dir=True)


def _visit_repo_dir(cur: Path, matchers: list[_GitignoreDir], found: list[Path]) -> None:
    local = _GitignoreDir.from_dir(cur)
    if local is not None:
        matchers.append(local)
    try:
        entries = sorted(cur.iterdir(), key=lambda p: p.name)
    except OSError:
        entries = []
    for entry in entries:
        if entry.is_symlink():
            continue
        if entry.is_dir() and _should_enter_repo_dir(entry, matchers):
            _visit_repo_dir(entry, matchers, found)
        elif entry.is_file() and _should_accept_repo_file(entry, matchers):
            found.append(entry)
    if local is not None:
        matchers.pop()


def _walk_repo_files(root: Path) -> list[Path]:
    found: list[Path] = []
    _visit_repo_dir(root, [], found)
    return found


def _open_sweep_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS jsonl_cursors(
            source_path TEXT NOT NULL,
            session_id TEXT NOT NULL,
            last_timestamp TEXT NOT NULL,
            last_line_no INTEGER NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(source_path, session_id)
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS mined_items(
            item_key TEXT PRIMARY KEY,
            source_path TEXT NOT NULL,
            content_sha256 TEXT NOT NULL,
            drawer_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        )"""
    )
    conn.commit()
    with contextlib.suppress(OSError):
        db_path.chmod(0o600)
    return conn


def _chunk_text_blocks(text: str, chunk_size: int) -> list[str]:
    clean = text.strip()
    if len(clean) <= chunk_size:
        return [clean] if clean else []
    chunks: list[str] = []
    step = max(64, chunk_size - 80)
    for start in range(0, len(clean), step):
        piece = clean[start : start + chunk_size].strip()
        if piece:
            chunks.append(piece)
        if start + chunk_size >= len(clean):
            break
    return chunks


def _detect_topic_room(text: str, default_room: str) -> str:
    low = text[:2000].lower()
    best_room = default_room
    best_hits = 0
    for rname, kws in _ROOM_KEYWORDS.items():
        hits = sum(1 for kw in kws if kw in low)
        if hits > best_hits:
            best_hits = hits
            best_room = rname
    return best_room


def _infer_domain_wing(path: Path) -> str:
    parts = {p.lower() for p in path.parts}
    for wing in VSM_WINGS:
        if wing in parts:
            return wing
    return "codebase"


_SQL_LOAD_CURSORS = (
    "SELECT session_id, last_timestamp, last_line_no FROM jsonl_cursors WHERE source_path = ?"
)
_SQL_UPSERT_MINED_ITEM = (
    "INSERT OR REPLACE INTO mined_items"
    "(item_key, source_path, content_sha256, drawer_id, created_at) "
    "VALUES (?, ?, ?, ?, ?)"
)
_SQL_UPSERT_CURSOR = (
    "INSERT OR REPLACE INTO jsonl_cursors"
    "(source_path, session_id, last_timestamp, last_line_no, updated_at) "
    "VALUES (?, ?, ?, ?, ?)"
)


def _group_qa_turns(records: list[dict[str, Any]]) -> list[tuple[str, str, str, int, str]]:
    grouped: list[tuple[str, str, str, int, str]] = []
    i = 0
    while i < len(records):
        rec = records[i]
        sid = str(rec["session_id"])
        uuid = str(rec["uuid"])
        ts = str(rec["timestamp"])
        lno = int(rec["line_no"])
        text = str(rec["text"])
        if (
            rec["role"] == "user"
            and i + 1 < len(records)
            and records[i + 1]["role"] == "assistant"
            and records[i + 1]["session_id"] == sid
        ):
            nxt = records[i + 1]
            text = f"> {text}\n{nxt['text']}"
            uuid = f"{uuid}_{nxt['uuid']}"
            ts = str(nxt["timestamp"] or ts)
            lno = int(nxt["line_no"])
            i += 2
        else:
            i += 1
        grouped.append((sid, uuid, ts, lno, text))
    return grouped


def _store_chunk_with_policy(
    chunk: str,
    *,
    item_key: str,
    source_id: str,
    source_path: str,
    drawer_id: str,
    wing: str,
    room: str,
    hall: HallType,
    aaak_cue: str,
    why_link: str,
    trailers: dict[str, str],
    created_at: str,
    content_hash: str,
    pii_policy: str,
    dry_run: bool,
    plumbing: GitPlumbing | None,
    sweep_conn: sqlite3.Connection | None,
    existing_keys: set[str],
    seen_blobs: set[str],
    stats: dict[str, Any],
) -> None:
    cleaned, redacted, quarantined, findings = _apply_pii_policy(chunk, pii_policy=pii_policy)
    if redacted:
        stats["redacted_count"] += 1
    if quarantined or not cleaned:
        if quarantined:
            stats["quarantined_t3_count"] += 1
            if not dry_run and plumbing is not None:
                _append_t3_quarantine_entry(
                    plumbing, source_id=source_id, raw_text=chunk, findings=findings
                )
        return
    stats["chunks_would_commit"] += 1
    if dry_run or plumbing is None:
        return
    drawer = DrawerRecord(
        drawer_id=drawer_id,
        wing=wing,
        hall=hall,
        room=room,
        content=cleaned,
        aaak_cue=aaak_cue[:120],
        why_link=why_link[:160],
        trailers=trailers,
        created_at=created_at,
    )
    blob_sha, committed = _commit_drawer_safe(
        plumbing, drawer, seen_blobs=seen_blobs, cache_shas={}
    )
    if committed:
        stats["drawers_committed"] += 1
    if sweep_conn is not None:
        c_hash = content_hash or hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
        sweep_conn.execute(
            _SQL_UPSERT_MINED_ITEM,
            (item_key, source_path, c_hash, blob_sha, _utc_iso()),
        )
        existing_keys.add(item_key)


def _mine_convo_records(
    fpath: Path,
    fmt: str,
    records: list[dict[str, Any]],
    *,
    plumbing: GitPlumbing | None,
    sweep_conn: sqlite3.Connection | None,
    existing_keys: set[str],
    seen_blobs: set[str],
    wing: str,
    default_room: str,
    hall: HallType,
    pii_policy: str,
    dry_run: bool,
    chunk_size: int,
    stats: dict[str, Any],
) -> None:
    stats["formats_detected"][fmt] = stats["formats_detected"].get(fmt, 0) + 1
    src_str = str(fpath)
    cursor_by_sess: dict[str, tuple[str, int]] = {}
    if sweep_conn is not None:
        for sid, lts, lno in sweep_conn.execute(_SQL_LOAD_CURSORS, (src_str,)).fetchall():
            cursor_by_sess[str(sid)] = (str(lts), int(lno))

    max_cursor: dict[str, tuple[str, int]] = dict(cursor_by_sess)
    for sid, uuid, ts, lno, body in _group_qa_turns(records):
        prev_ts, prev_lno = cursor_by_sess.get(sid, ("", 0))
        item_key = f"convo:{src_str}:{sid}:{uuid}"
        if item_key in existing_keys or (0 < lno <= prev_lno) or (prev_ts and ts and ts < prev_ts):
            stats["skipped_existing"] += 1
            continue
        for c_idx, chunk in enumerate(_chunk_text_blocks(body, chunk_size)):
            did = _safe_slug(f"mine_{fpath.stem}_{sid[:12]}_{lno}_{c_idx}", max_len=56)
            _store_chunk_with_policy(
                chunk,
                item_key=item_key,
                source_id=f"{item_key}:{c_idx}",
                source_path=src_str,
                drawer_id=did,
                wing=wing,
                room=_detect_topic_room(chunk, default_room),
                hall=hall,
                aaak_cue=f"MINE:{fmt}:{fpath.stem}",
                why_link=f"Mined {fmt} transcript {fpath.name}",
                trailers={"Source-Path": fpath.name, "Transcript-Format": fmt},
                created_at=ts or _utc_iso(),
                content_hash="",
                pii_policy=pii_policy,
                dry_run=dry_run,
                plumbing=plumbing,
                sweep_conn=sweep_conn,
                existing_keys=existing_keys,
                seen_blobs=seen_blobs,
                stats=stats,
            )
        cur_ts, cur_lno = max_cursor.get(sid, ("", 0))
        if lno > cur_lno or (ts and ts > cur_ts):
            max_cursor[sid] = (max(cur_ts, ts), max(cur_lno, lno))

    if not dry_run and sweep_conn is not None:
        for sid, (ts_val, lno_val) in max_cursor.items():
            sweep_conn.execute(_SQL_UPSERT_CURSOR, (src_str, sid, ts_val, lno_val, _utc_iso()))
        sweep_conn.commit()


def _mine_code_file(
    fpath: Path,
    root_dir: Path,
    *,
    plumbing: GitPlumbing | None,
    sweep_conn: sqlite3.Connection | None,
    existing_keys: set[str],
    seen_blobs: set[str],
    wing: str,
    default_room: str,
    hall: HallType,
    pii_policy: str,
    dry_run: bool,
    chunk_size: int,
    stats: dict[str, Any],
) -> None:
    raw_bytes = fpath.read_bytes()
    if len(raw_bytes) > _MAX_FILE_BYTES or b"\x00" in raw_bytes[:8192]:
        return
    raw_text = raw_bytes.decode("utf-8", errors="replace")
    try:
        rel_path = fpath.relative_to(root_dir).as_posix()
    except ValueError:
        rel_path = fpath.name
    use_sha256 = plumbing.object_format == "sha256" if plumbing is not None else False
    src_blob_sha = GitPlumbing._git_blob_sha(raw_bytes, sha256=use_sha256)  # noqa: SLF001
    file_hash = hashlib.sha256(raw_bytes).hexdigest()
    for c_idx, chunk in enumerate(_chunk_text_blocks(raw_text, chunk_size)):
        item_key = f"file:{fpath}:{file_hash}:{c_idx}"
        if item_key in existing_keys:
            stats["skipped_existing"] += 1
            continue
        _store_chunk_with_policy(
            chunk,
            item_key=item_key,
            source_id=f"{rel_path}:{c_idx}",
            source_path=str(fpath),
            drawer_id=_safe_slug(f"code_{rel_path.replace('/', '_')}_{c_idx}", max_len=56),
            wing=wing,
            room=_detect_topic_room(chunk, default_room),
            hall=hall,
            aaak_cue=f"CODE:{rel_path}",
            why_link=f"Mined source file {rel_path}",
            trailers={"Source-Path": rel_path, "Source-Blob-SHA": src_blob_sha},
            created_at=_utc_iso(),
            content_hash=file_hash,
            pii_policy=pii_policy,
            dry_run=dry_run,
            plumbing=plumbing,
            sweep_conn=sweep_conn,
            existing_keys=existing_keys,
            seen_blobs=seen_blobs,
            stats=stats,
        )
    if not dry_run and sweep_conn is not None:
        sweep_conn.commit()


def _init_mine_runtime(
    dst_root: Path,
    eff_preset: str,
    state_db: Path | str | None,
    dry_run: bool,
    stats: dict[str, Any],
) -> tuple[GitPlumbing | None, sqlite3.Connection | None, set[str], set[str]]:
    if not dry_run:
        plumbing = GitPlumbing(dst_root, use_reftable=True)
        if not (dst_root / ".git").exists() and not (dst_root / "HEAD").is_file():
            plumbing.init_cortex_repo()
        wing_mode = "strict_vsm" if eff_preset == "research" else "dynamic"
        _ensure_cortex_config(plumbing, wing_mode=wing_mode, preset=eff_preset)
        seen_blobs = _load_existing_shas(plumbing)
        db_target = (
            Path(state_db).expanduser().resolve()
            if state_db is not None
            else (plumbing.git_dir / "info" / "cortex_mine_cursors.sqlite3")
        )
        sweep_conn = _open_sweep_db(db_target)
        existing_keys = {
            str(r[0]) for r in sweep_conn.execute("SELECT item_key FROM mined_items").fetchall()
        }
        stats["state_db"] = str(db_target)
        return plumbing, sweep_conn, seen_blobs, existing_keys

    existing_keys = set()
    if state_db is not None and Path(state_db).is_file():
        ro = _open_ro_sqlite(Path(state_db))
        if ro is not None:
            with contextlib.closing(ro):
                if "mined_items" in _table_names(ro):
                    existing_keys = {
                        str(r[0]) for r in ro.execute("SELECT item_key FROM mined_items").fetchall()
                    }
            stats["state_db"] = str(Path(state_db).resolve())
    return None, None, set(), existing_keys


def _process_mined_file(
    fpath: Path,
    base_root: Path,
    *,
    eff_preset: str,
    default_wing: str,
    default_room: str,
    eff_hall: HallType,
    eff_policy: str,
    dry_run: bool,
    chunk_size: int,
    plumbing: GitPlumbing | None,
    sweep_conn: sqlite3.Connection | None,
    existing_keys: set[str],
    seen_blobs: set[str],
    stats: dict[str, Any],
) -> None:
    stats["files_scanned"] += 1
    raw_wing = _infer_domain_wing(fpath) if eff_preset == "research" else default_wing
    target_wing = _resolve_target_wing(raw_wing, preset=eff_preset)
    if fpath.suffix.lower() in (".jsonl", ".json", ".txt", ".md"):
        fmt, convo_recs = parse_conversation_file(fpath)
        has_md_turns = fmt == "markdown" and any(
            str(r.get("uuid") or "").startswith("md_u_") for r in convo_recs
        )
        if convo_recs and (fmt != "markdown" or has_md_turns):
            _mine_convo_records(
                fpath,
                fmt,
                convo_recs,
                plumbing=plumbing,
                sweep_conn=sweep_conn,
                existing_keys=existing_keys,
                seen_blobs=seen_blobs,
                wing=target_wing,
                default_room=default_room,
                hall=eff_hall,
                pii_policy=eff_policy,
                dry_run=dry_run,
                chunk_size=chunk_size,
                stats=stats,
            )
            return
    _mine_code_file(
        fpath,
        base_root,
        plumbing=plumbing,
        sweep_conn=sweep_conn,
        existing_keys=existing_keys,
        seen_blobs=seen_blobs,
        wing=target_wing,
        default_room=default_room,
        hall=eff_hall,
        pii_policy=eff_policy,
        dry_run=dry_run,
        chunk_size=chunk_size,
        stats=stats,
    )


def mine_sources(
    paths: str | Path | Sequence[str | Path],
    repo_dir: Path | str,
    *,
    preset: str = "coding",
    state_db: Path | str | None = None,
    dry_run: bool = False,
    wing: str | None = None,
    room: str | None = None,
    hall: str | None = None,
    pii_policy: str = "redact",
    chunk_size: int = 800,
) -> dict[str, Any]:
    """Mine 8 conversation formats + .gitignore-aware code repos with incremental cursors."""
    eff_preset = preset.strip().lower()
    if eff_preset not in VALID_PRESETS:
        raise ValueError(f"Unsupported preset {preset!r}; expected one of {VALID_PRESETS}")
    eff_policy = pii_policy.strip().lower()
    if eff_policy not in ("redact", "quarantine_t3"):
        raise ValueError(f"Unsupported pii_policy {pii_policy!r}")

    src_list = [Path(paths)] if isinstance(paths, (str, Path)) else [Path(p) for p in paths]
    dst_root = Path(repo_dir).expanduser().resolve()
    eff_hall = _map_hall(hall, HallType.EVIDENTIARY)
    default_room = _safe_slug(room or "general", fallback="general")
    default_wing = wing or ("general" if eff_preset == "general" else "coding")

    stats: dict[str, Any] = {
        "ok": True,
        "repo_dir": str(dst_root),
        "preset": eff_preset,
        "dry_run": dry_run,
        "files_scanned": 0,
        "chunks_would_commit": 0,
        "drawers_committed": 0,
        "skipped_existing": 0,
        "redacted_count": 0,
        "quarantined_t3_count": 0,
        "formats_detected": {},
    }

    plumbing, sweep_conn, seen_blobs, existing_keys = _init_mine_runtime(
        dst_root, eff_preset, state_db, dry_run, stats
    )
    try:
        for raw_src in src_list:
            src = raw_src.expanduser().resolve()
            if not src.exists():
                raise FileNotFoundError(f"Mine source path not found: {raw_src}")
            files = [src] if src.is_file() else _walk_repo_files(src)
            base_root = src.parent if src.is_file() else src
            for fpath in files:
                _process_mined_file(
                    fpath,
                    base_root,
                    eff_preset=eff_preset,
                    default_wing=default_wing,
                    default_room=default_room,
                    eff_hall=eff_hall,
                    eff_policy=eff_policy,
                    dry_run=dry_run,
                    chunk_size=chunk_size,
                    plumbing=plumbing,
                    sweep_conn=sweep_conn,
                    existing_keys=existing_keys,
                    seen_blobs=seen_blobs,
                    stats=stats,
                )
        if not dry_run and plumbing is not None and stats["drawers_committed"] > 0:
            from git_cortex.cache import rebuild_cache  # noqa: PLC0415

            stats["cache"] = rebuild_cache(plumbing, incremental=True, enable_qvec=True)
    finally:
        if sweep_conn is not None:
            sweep_conn.close()
        if plumbing is not None:
            plumbing.close()

    return stats
