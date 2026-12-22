"""Stdio JSON-RPC 2.0 MCP server for git-cortex.

Exposes 19 tools (`cortex_init`, `cortex_remember`, `cortex_switch`,
`cortex_tunnel`, `cortex_brainstorm`, `cortex_attractor`, `cortex_logbook`,
`cortex_wunderkammer`, `cortex_capsule_synthesize`, `cortex_operad`,
`cortex_sleep`, `cortex_status`, `cortex_mve`, `cortex_kg`, `cortex_diary`,
`cortex_drawer`, `cortex_wake_up`, `cortex_migrate`, `cortex_mine`) with an
8,000-character output ceiling (`MAX_OUTPUT_CHARS`).
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
from collections.abc import Callable
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import IO, Any

from git_cortex.gates import (
    _is_valid_wing,
    detect_palace_ghosting,
    evaluate_remember_gate,
    install_hooks,
)
from git_cortex.models import (
    COWAN_MAX_SLOTS,
    EXIT_INVALID_ARGS,
    EXIT_MISSING_SHA,
    EXIT_WIP_LIMIT,
    MAX_OUTPUT_CHARS,
    QUINTUS_MODULO,
    AttractorSpec,
    BitemporalTriple,
    CaptainLogEntry,
    DrawerRecord,
    EpigeneticMark,
    EpigeneticState,
    EpistemicTier,
    GatewayClientError,
    GitCortexError,
    HallType,
    SAEProfile,
    TaintLevel,
    TunnelEdge,
    WunderkammerAnomaly,
    encode_bitemporal_note,
    encode_epigenetic_note,
    encode_tunnel_note,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import RustBridge

MCP_PROTOCOL_VERSION = "2024-11-05"
_SUPPORTED_PROTOCOL_VERSIONS: frozenset[str] = frozenset(
    {
        "2024-11-05",
        "2025-03-26",
        "2025-06-18",
        "2025-11-25",
        "2026-07-28",
    }
)
_MAX_LINE_BYTES = 4_194_304
SERVER_NAME = "git-cortex-mcp"
SERVER_VERSION = "1.0.0"
_MCP_ENVELOPE_RESERVE = 256


def _tool_spec(
    name: str,
    description: str,
    properties: dict[str, Any],
    required: list[str] | None = None,
) -> dict[str, Any]:
    compact_props: dict[str, Any] = {
        k: {"type": v["type"]} if isinstance(v, dict) and "type" in v else v
        for k, v in properties.items()
    }
    schema: dict[str, Any] = {"type": "object", "properties": compact_props}
    if required:
        schema["required"] = required
    short_desc = description.split(".")[0][:36].strip()
    return {
        "name": name,
        "description": short_desc,
        "inputSchema": schema,
    }


MCP_TOOLS: tuple[dict[str, Any], ...] = (
    _tool_spec(
        "cortex_init",
        "Initialize git-cortex with wings, reftable storage, hooks, preset, and seed import.",
        {
            "path": {"type": "string", "description": "Optional repository path override."},
            "bare": {"type": "boolean", "default": False},
            "use_reftable": {"type": "boolean", "default": True},
            "object_format": {
                "type": "string",
                "enum": ["auto", "sha1", "sha256"],
                "default": "auto",
            },
            "preset": {
                "type": "string",
                "enum": ["general", "coding", "research", "strict"],
            },
            "wing_mode": {"type": "string", "enum": ["dynamic", "strict_vsm"]},
            "seed_workspace_path": {
                "type": "string",
                "description": "Optional knowledge root for initial import.",
            },
        },
    ),
    _tool_spec(
        "cortex_remember",
        "Gate-0-verified drawer commit to refs/wings/<wing> with INDEX.aaak and attractor score.",
        {
            "wing": {"type": "string", "default": "codebase"},
            "room": {"type": "string", "default": "general"},
            "hall": {"type": "string", "default": "evidentiary"},
            "content": {"type": "string"},
            "drawer_id": {"type": "string"},
            "aaak_cue": {"type": "string", "default": ""},
            "why_link": {"type": "string", "default": ""},
            "transfer_question": {"type": "string", "default": ""},
            "source_path": {"type": "string", "default": ""},
            "source_blob_sha": {"type": "string", "default": ""},
            "trailers": {"type": "object"},
            "route_id": {"type": "string"},
            "require_tinbergen": {"type": "boolean", "default": False},
            "synthesize": {"type": "boolean", "default": False},
        },
        required=["content"],
    ),
    _tool_spec(
        "cortex_switch",
        "Switch Cowan 4+-1 attentional working-memory focus slot (GIT_INDEX_FILE + sparse-index).",
        {
            "slot": {"type": "integer", "minimum": 1},
            "wing": {"type": "string"},
            "room": {"type": "string"},
            "force_evict": {"type": "boolean", "default": False},
        },
        required=["slot"],
    ),
    _tool_spec(
        "cortex_tunnel",
        "Link single-line tunnel notes or execute <15ms hybrid BM25 + anchor + 2-hop PPR walk.",
        {
            "action": {"type": "string", "enum": ["link", "walk"]},
            "src_sha": {"type": "string"},
            "dst_sha": {"type": "string"},
            "hall": {"type": "string"},
            "boundary_object": {"type": "string"},
            "weight": {"type": "number", "default": 0.85},
            "direction": {"type": "string", "enum": ["bi", "uni"], "default": "bi"},
            "epistemic_tier": {
                "type": "string",
                "enum": ["verified", "inferred", "tombstone"],
                "default": "verified",
            },
            "worker_id": {"type": "string"},
            "query": {"type": "string"},
            "seed_sha": {"type": "string"},
            "wing": {"type": "string"},
            "hops": {"type": "integer", "default": 2},
            "top_k": {"type": "integer", "default": 10},
            "include_historical": {"type": "boolean", "default": False},
            "as_of": {"type": "string"},
            "question_date": {"type": "string"},
            "sae_profile": {
                "type": "string",
                "enum": ["agudeza", "via_negativa", "anti_consensus"],
            },
        },
        required=["action"],
    ),
    _tool_spec(
        "cortex_brainstorm",
        "Run DMN, Llull collision, PO graft, octopus synthesis, or ECN Fire-Filter gate.",
        {
            "mode": {"type": "string", "enum": ["dmn", "llull", "po", "octopus", "ecn"]},
            "seed_sha": {"type": "string"},
            "wings": {"type": "array", "items": {"type": "string"}},
            "sae_profile": {
                "type": "string",
                "enum": ["agudeza", "via_negativa", "anti_consensus"],
            },
            "hops": {"type": "integer", "default": 2},
            "top_k": {"type": "integer", "default": 8},
            "target_commit": {"type": "string"},
            "parent_commits": {"type": "array", "items": {"type": "string"}},
            "promote_graft": {"type": "string"},
            "wing": {"type": "string"},
            "synthesis_markdown": {"type": "string"},
            "trailers": {"type": "object"},
            "scm_nodes": {"type": "array", "items": {"type": "object"}},
            "idea_payload": {"type": "object"},
            "harm_threshold": {"type": "number", "default": 0.25},
        },
        required=["mode"],
    ),
    _tool_spec(
        "cortex_attractor",
        "List, pin, or fast-score Feynman 12-Problems standing attractors.",
        {
            "action": {"type": "string", "enum": ["list", "pin", "score"], "default": "list"},
            "attractor_id": {"type": "string"},
            "title": {"type": "string"},
            "query_text": {"type": "string"},
            "wing_hint": {"type": "string", "default": ""},
            "priority": {"type": "integer", "default": 1},
            "drawer_text": {"type": "string"},
            "drawer_sha": {"type": "string", "default": "probe"},
            "top_k": {"type": "integer", "default": 3},
        },
    ),
    _tool_spec(
        "cortex_logbook",
        "Append Captain's Logbook entries and run Quintus-Locus verbatim reconciliation.",
        {
            "action": {"type": "string", "enum": ["append", "quintus"], "default": "append"},
            "epoch_id": {"type": "string", "default": "epoch-001"},
            "locus_index": {"type": "integer", "default": 1},
            "drift_hops": {"type": "integer", "default": 0},
            "token_reserve_pct": {"type": "number", "default": 100.0},
            "summary": {"type": "string", "default": ""},
            "wing_tip_sha": {"type": "string", "default": ""},
            "quintus_verified": {"type": "boolean", "default": False},
        },
    ),
    _tool_spec(
        "cortex_wunderkammer",
        "Query Kuhn paradigm-shift crisis status or record a Wunderkammer anomaly.",
        {
            "action": {"type": "string", "enum": ["status", "add"], "default": "status"},
            "theta_shift": {"type": "number", "default": 1.50},
            "min_open": {"type": "integer", "default": 3},
            "sha": {"type": "string"},
            "paradigm": {"type": "string", "default": "P1"},
            "weight": {"type": "number", "default": 0.5},
            "status": {"type": "string", "default": "open"},
            "domain": {"type": "string", "default": "research"},
            "summary": {"type": "string", "default": ""},
        },
    ),
    _tool_spec(
        "cortex_capsule_synthesize",
        "Synthesize P.0-P.15 Diamond dossiers via loopback gateway or offline fallback.",
        {
            "action": {
                "type": "string",
                "enum": ["synthesize", "synthesize_batch", "health", "codex_search"],
                "default": "synthesize",
            },
            "idea": {"type": "object"},
            "ideas": {"type": "array", "items": {"type": "object"}},
            "batch_id": {"type": "string", "default": "CORTEX-BATCH-001"},
            "query": {"type": "string"},
            "kind": {"type": "string"},
            "limit": {"type": "integer", "default": 20},
            "offline_fallback": {"type": "boolean", "default": True},
            "base_url": {"type": "string", "default": "http://127.0.0.1:8748"},
        },
    ),
    _tool_spec(
        "cortex_operad",
        "Export, verify, or import .bwiop.json operad capsules with taint and QUIPU/2.0 seals.",
        {
            "action": {"type": "string", "enum": ["export", "verify", "import"]},
            "wing": {"type": "string"},
            "max_taint": {"type": "string", "enum": ["T0", "T1", "T2", "T3"], "default": "T2"},
            "capsule": {"type": "object"},
            "secret": {"type": "string"},
        },
        required=["action"],
    ),
    _tool_spec(
        "cortex_sleep",
        "Run flock-locked sleep consolidation, note merging, evaporation, cruft, and cache.",
        {
            "rehearse_due": {"type": "boolean", "default": True},
            "unverified_ttl_days": {"type": "integer", "default": 7},
            "apoptosis_days": {"type": "integer", "default": 14},
            "evaporation_rho": {"type": "number", "default": 0.15},
            "rebuild_cache": {"type": "boolean", "default": True},
        },
    ),
    _tool_spec(
        "cortex_status",
        "Inspect focus slots, ZPD due queue, Wunderkammer threshold, cache, and object counts.",
        {
            "due_limit": {"type": "integer", "default": 10},
        },
    ),
    _tool_spec(
        "cortex_mve",
        "Execute automated MVE-1..MVE-4 falsifiable regression suite and OMNI-EPIC scoring.",
        {
            "suite": {
                "type": "string",
                "enum": ["all", "MVE-1", "MVE-2", "MVE-3", "MVE-4"],
                "default": "all",
            },
            "evolve_zpd": {"type": "boolean", "default": False},
            "work_dir": {"type": "string"},
        },
    ),
    _tool_spec(
        "cortex_kg",
        "Manage bitemporal Knowledge Graph entities and triples (add, query, timeline).",
        {
            "action": {
                "type": "string",
                "enum": ["add", "add_entity", "query", "timeline", "invalidate"],
            },
            "subject": {"type": "string"},
            "predicate": {"type": "string"},
            "object": {"type": "string"},
            "entity_name": {"type": "string"},
            "entity_type": {"type": "string", "default": "entity"},
            "properties": {"type": "object"},
            "valid_from": {"type": "string"},
            "valid_to": {"type": "string"},
            "confidence": {"type": "number", "default": 1.0},
            "source_file": {"type": "string", "default": ""},
            "source_drawer_id": {"type": "string", "default": ""},
            "triple_id": {"type": "string"},
            "as_of": {"type": "string"},
            "direction": {"type": "string", "enum": ["both", "out", "in"], "default": "both"},
            "include_invalidated": {"type": "boolean", "default": False},
            "limit": {"type": "integer", "default": 100},
        },
        required=["action"],
    ),
    _tool_spec(
        "cortex_diary",
        "Write or read Gate-0-checked specialist agent diary entries.",
        {
            "action": {"type": "string", "enum": ["write", "read"], "default": "read"},
            "agent": {"type": "string", "default": "agent"},
            "content": {"type": "string"},
            "wing": {"type": "string"},
            "room": {"type": "string"},
            "hall": {"type": "string", "default": "mnemonic_index"},
            "limit": {"type": "integer", "default": 20},
            "since": {"type": "string"},
        },
    ),
    _tool_spec(
        "cortex_drawer",
        "Inspect, list, non-destructively update/tombstone, or deduplicate memory drawers.",
        {
            "action": {
                "type": "string",
                "enum": ["get", "list", "update", "delete", "dedup"],
            },
            "drawer_id": {"type": "string"},
            "sha": {"type": "string"},
            "wing": {"type": "string"},
            "room": {"type": "string"},
            "hall": {"type": "string"},
            "content": {"type": "string"},
            "aaak_cue": {"type": "string"},
            "why_link": {"type": "string"},
            "limit": {"type": "integer", "default": 50},
            "include_historical": {"type": "boolean", "default": False},
            "threshold": {"type": "number", "default": 0.95},
            "dry_run": {"type": "boolean", "default": False},
        },
        required=["action"],
    ),
    _tool_spec(
        "cortex_wake_up",
        "Synthesize compact L0 identity + L1 essential memory brief bounded <= 8,000 chars.",
        {
            "wing": {"type": "string"},
            "room": {"type": "string"},
            "limit": {"type": "integer", "default": 8},
            "max_chars": {"type": "integer", "default": 1200},
            "format": {
                "type": "string",
                "enum": ["markdown", "json", "quipu", "qloom", "syntex"],
                "default": "markdown",
            },
        },
    ),
    _tool_spec(
        "cortex_migrate",
        "Migrate external memory stores (e.g. MemPalace ?mode=ro keyset) with Gate-0 PII policy.",
        {
            "target": {"type": "string", "enum": ["mempalace"], "default": "mempalace"},
            "source_dir": {"type": "string", "default": "~/.mempalace"},
            "pii_policy": {
                "type": "string",
                "enum": ["redact", "quarantine_t3"],
                "default": "redact",
            },
            "dry_run": {"type": "boolean", "default": False},
            "batch_size": {"type": "integer", "default": 1000},
            "max_rows": {"type": "integer"},
        },
    ),
    _tool_spec(
        "cortex_mine",
        "Mine 8 conversation formats and .gitignore-aware codebases with incremental cursors.",
        {
            "paths": {"type": "array", "items": {"type": "string"}},
            "preset": {
                "type": "string",
                "enum": ["general", "coding", "research"],
                "default": "coding",
            },
            "state_db": {"type": "string"},
            "dry_run": {"type": "boolean", "default": False},
            "wing": {"type": "string"},
            "room": {"type": "string"},
            "hall": {"type": "string"},
            "pii_policy": {
                "type": "string",
                "enum": ["redact", "quarantine_t3"],
                "default": "redact",
            },
        },
        required=["paths"],
    ),
)


def to_jsonable(value: Any) -> Any:
    """Convert dataclasses, Enums, Paths, and nested structures into JSON-serializable values."""
    if is_dataclass(value) and not isinstance(value, type):
        return {k: to_jsonable(v) for k, v in asdict(value).items()}
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, Enum):
        return value.value
    return value


def _shrink_value(value: Any, str_limit: int, list_limit: int) -> Any:
    if isinstance(value, str):
        if len(value) <= str_limit:
            return value
        marker = "...[truncated]"
        keep = max(0, str_limit - len(marker))
        return value[:keep] + marker
    if isinstance(value, list):
        sub_lim = max(1, list_limit // 2)
        trimmed = [_shrink_value(item, str_limit, sub_lim) for item in value[:list_limit]]
        if len(value) > list_limit:
            trimmed.append({"_omitted": len(value) - list_limit})
        return trimmed
    if isinstance(value, dict):
        return {k: _shrink_value(v, str_limit, list_limit) for k, v in value.items()}
    return value


def bound_json_payload(
    data: dict[str, Any],
    *,
    max_chars: int = MAX_OUTPUT_CHARS,
    ensure_ascii: bool = False,
) -> str:
    """Serialize *data* as valid JSON guaranteed to stay within *max_chars*."""
    clean = to_jsonable(data)
    pretty = json.dumps(clean, indent=2, ensure_ascii=ensure_ascii)
    if len(pretty) <= max_chars:
        return pretty

    compact = json.dumps(clean, separators=(",", ":"), ensure_ascii=ensure_ascii)
    if len(compact) <= max_chars:
        return compact

    # Progressively shrink strings and lists while keeping valid JSON structure.
    for str_limit, list_limit in ((512, 16), (256, 8), (128, 4), (64, 2), (24, 1), (8, 1)):
        shrunk = _shrink_value(clean, str_limit, list_limit)
        if isinstance(shrunk, dict):
            shrunk["_truncated"] = True
        candidate = json.dumps(shrunk, separators=(",", ":"), ensure_ascii=ensure_ascii)
        if len(candidate) <= max_chars:
            return candidate

    minimal = json.dumps(
        {"ok": bool(clean.get("ok", True)), "_truncated": True},
        separators=(",", ":"),
        ensure_ascii=ensure_ascii,
    )
    if len(minimal) <= max_chars:
        return minimal
    return minimal[: max(0, max_chars)]


def _make_bounded_tool_result(
    req_id: Any,
    payload: dict[str, Any],
    *,
    is_error: bool,
    max_chars: int = MAX_OUTPUT_CHARS,
) -> dict[str, Any]:
    budget = max(256, max_chars - _MCP_ENVELOPE_RESERVE)
    for _ in range(8):
        bounded = bound_json_payload(payload, max_chars=budget, ensure_ascii=True)
        resp = _jsonrpc_result(
            req_id,
            {
                "content": [{"type": "text", "text": bounded}],
                "isError": is_error,
            },
        )
        if len(json.dumps(resp)) <= max_chars and len(bounded) <= max_chars:
            return resp
        budget = max(64, int(budget * 0.7))
    fallback_text = json.dumps({"ok": not is_error, "_truncated": True}, separators=(",", ":"))
    return _jsonrpc_result(
        req_id,
        {"content": [{"type": "text", "text": fallback_text}], "isError": is_error},
    )


def _parse_hall(raw: str) -> HallType:
    try:
        return HallType(raw)
    except ValueError as exc:
        allowed = ", ".join(h.value for h in HallType)
        raise GitCortexError(
            f"Invalid hall {raw!r}; expected one of: {allowed}",
            exit_code=EXIT_INVALID_ARGS,
        ) from exc


def _parse_sae_profile(raw: str | None) -> SAEProfile | None:
    if raw is None or raw == "":
        return None
    try:
        return SAEProfile(raw)
    except ValueError as exc:
        allowed = ", ".join(p.value for p in SAEProfile)
        raise GitCortexError(
            f"Invalid SAE profile {raw!r}; expected one of: {allowed}",
            exit_code=EXIT_INVALID_ARGS,
        ) from exc


def _parse_taint(raw: str) -> TaintLevel:
    try:
        return TaintLevel(raw)
    except ValueError as exc:
        raise GitCortexError(
            f"Invalid taint level {raw!r}; expected T0..T3",
            exit_code=EXIT_INVALID_ARGS,
        ) from exc


def _count_active_slots(plumbing: GitPlumbing) -> int:
    try:
        slots = plumbing.get_focus_slots()
    except (GitCortexError, OSError):
        return 1
    occupied = sum(1 for s in slots if s.wing or s.room or s.active)
    return max(1, min(COWAN_MAX_SLOTS, occupied))


def _ensure_bridge(bridge: RustBridge | None) -> tuple[RustBridge, bool]:
    if bridge is not None:
        return bridge, False
    return RustBridge(), True


def _ensure_cache_ro(
    repo_path: Path, plumbing: GitPlumbing, bridge: RustBridge
) -> sqlite3.Connection | None:
    from git_cortex.cache import (  # noqa: PLC0415
        open_readonly_cache,
        rebuild_cache,
        resolve_cache_path,
    )

    cache_path = resolve_cache_path(repo_path)
    ro_conn = open_readonly_cache(cache_path)
    if ro_conn is not None:
        return ro_conn
    wings_check = plumbing.run_git(
        ["for-each-ref", "--format=%(refname)", "refs/wings/"], check=False
    )
    if wings_check.stdout.strip():
        rebuild_cache(plumbing, incremental=True, bridge=bridge, enable_qvec=True)
        return open_readonly_cache(cache_path)
    return None


def _tool_init(repo_path: Path, args: dict[str, Any], _bridge: RustBridge) -> dict[str, Any]:
    target = Path(str(args["path"])).expanduser() if args.get("path") else repo_path
    bare = bool(args.get("bare", False))
    use_reftable = bool(args.get("use_reftable", True))
    object_format = str(args.get("object_format") or "auto").strip().lower()
    seed_raw = args.get("seed_workspace_path")
    seed_path = Path(str(seed_raw)).expanduser() if isinstance(seed_raw, str) and seed_raw else None
    preset = str(args["preset"]) if args.get("preset") else None
    wing_mode = str(args["wing_mode"]) if args.get("wing_mode") else None
    plumbing = GitPlumbing(target, use_reftable=use_reftable, object_format=object_format)
    result = plumbing.init_cortex_repo(
        bare=bare,
        seed_workspace_path=seed_path,
        preset=preset,
        wing_mode=wing_mode,
        object_format=object_format,
    )
    hooks = install_hooks(plumbing.repo_path)
    return {
        "ok": True,
        "repo_path": str(plumbing.repo_path),
        "bare": bare,
        "use_reftable": use_reftable,
        "hooks": {k: str(v) for k, v in hooks.items()},
        **result,
    }


def _tool_remember(repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.cache import rebuild_cache, score_attractors_fast  # noqa: PLC0415
    from git_cortex.capsule_bridge import CapsuleGatewayAdapter  # noqa: PLC0415
    from git_cortex.creativity import count_barbell_state  # noqa: PLC0415

    wing = str(args.get("wing") or "codebase").strip()
    room = str(args.get("room") or "general").strip()
    hall_raw = str(args.get("hall") or "evidentiary").strip()
    content = str(args.get("content", ""))
    if not content:
        raise GitCortexError(
            "content is required for remember",
            exit_code=EXIT_INVALID_ARGS,
        )
    hall = _parse_hall(hall_raw)
    drawer_id = str(
        args.get("drawer_id") or f"drw-{hashlib.sha256(content.encode('utf-8')).hexdigest()[:12]}"
    )
    raw_trailers = args.get("trailers")
    trailers = (
        {str(k): str(v) for k, v in raw_trailers.items()} if isinstance(raw_trailers, dict) else {}
    )

    route_id = args.get("route_id")
    if isinstance(route_id, str) and route_id:
        ghost_verdict = detect_palace_ghosting(repo_path, route_id, content)
        if not ghost_verdict.passed:
            raise GitCortexError(
                "; ".join(ghost_verdict.reasons) or "Palace ghosting cooldown active",
                exit_code=ghost_verdict.exit_code,
            )

    drawer = DrawerRecord(
        drawer_id=drawer_id,
        wing=wing,
        hall=hall,
        room=room,
        content=content,
        aaak_cue=str(args.get("aaak_cue", "")),
        why_link=str(args.get("why_link", "")),
        transfer_question=str(args.get("transfer_question", "")),
        source_path=str(args.get("source_path", "")),
        source_blob_sha=str(args.get("source_blob_sha", "")),
        trailers=trailers,
    )
    plumbing = GitPlumbing(repo_path)
    active_slots = _count_active_slots(plumbing)
    core_count, graft_count = count_barbell_state(plumbing)
    verdict = evaluate_remember_gate(
        repo_path,
        drawer,
        bridge=bridge,
        active_slots=active_slots,
        speculative_count=graft_count,
        total_core_count=core_count,
        require_tinbergen=bool(args.get("require_tinbergen", False)),
    )
    if not verdict.passed:
        raise GitCortexError(
            "; ".join(verdict.reasons) or "Remember gate blocked transaction",
            exit_code=verdict.exit_code,
        )

    blob_sha, commit_sha = plumbing.commit_drawer(drawer)
    rebuild_cache(plumbing, incremental=True, bridge=bridge, enable_qvec=True)
    attractors = score_attractors_fast(repo_path, content, blob_sha, top_k=3)

    out: dict[str, Any] = {
        "ok": True,
        "drawer_id": drawer_id,
        "wing": wing,
        "room": room,
        "hall": hall.value,
        "blob_sha": blob_sha,
        "commit_sha": commit_sha,
        "attractor_hits": [{"attractor_id": aid, "score": sc} for aid, sc in attractors],
        "gate_verdict": to_jsonable(verdict),
    }
    if bool(args.get("synthesize", False)):
        with CapsuleGatewayAdapter(bridge=bridge) as adapter:
            diamond = adapter.synthesize(
                {
                    "id": drawer_id,
                    "title": f"{wing}/{room}",
                    "domain": wing,
                    "problem": content[:500],
                    "ifr": drawer.why_link or content[:200],
                },
                offline_fallback=True,
            )
        out["synthesis"] = {
            "idea_id": diamond.idea_id,
            "verdict": diamond.verdict,
            "mcda_base": diamond.mcda_base,
            "quipu_knot": diamond.quipu_knot,
        }
    return out


def _tool_switch(repo_path: Path, args: dict[str, Any], _bridge: RustBridge) -> dict[str, Any]:
    raw_slot = args.get("slot")
    if not isinstance(raw_slot, int) or isinstance(raw_slot, bool):
        raise GitCortexError("slot must be an integer", exit_code=EXIT_INVALID_ARGS)
    if raw_slot < 1:
        raise GitCortexError("slot must be >= 1", exit_code=EXIT_INVALID_ARGS)
    if raw_slot > COWAN_MAX_SLOTS:
        raise GitCortexError(
            f"Cowan working-memory limit exceeded: slot {raw_slot} > {COWAN_MAX_SLOTS}",
            exit_code=EXIT_WIP_LIMIT,
        )
    force_evict = bool(args.get("force_evict", False))
    plumbing = GitPlumbing(repo_path)
    wing = str(args["wing"]) if args.get("wing") else None
    room = str(args["room"]) if args.get("room") else None
    state = plumbing.switch_focus_slot(raw_slot, wing=wing, room=room, force_evict=force_evict)
    return {"ok": True, "focus_slot": to_jsonable(state)}


def _tool_tunnel_link(plumbing: GitPlumbing, args: dict[str, Any]) -> dict[str, Any]:
    src_sha = str(args.get("src_sha", "")).strip()
    dst_sha = str(args.get("dst_sha", "")).strip()
    hall_raw = str(args.get("hall", "")).strip()
    boundary = str(args.get("boundary_object", "")).strip()
    if not src_sha or not dst_sha or not hall_raw or not boundary:
        raise GitCortexError(
            "src_sha, dst_sha, hall, and boundary_object are required for tunnel link",
            exit_code=EXIT_INVALID_ARGS,
        )
    found = plumbing.cat_file_batch([src_sha, dst_sha])
    if src_sha not in found or dst_sha not in found:
        raise GitCortexError(
            f"Missing object SHA(s) for tunnel link: {src_sha}, {dst_sha}",
            exit_code=EXIT_MISSING_SHA,
        )
    hall = _parse_hall(hall_raw)
    tier_raw = str(args.get("epistemic_tier", "verified"))
    try:
        tier = EpistemicTier(tier_raw)
    except ValueError as exc:
        raise GitCortexError(
            f"Invalid epistemic_tier {tier_raw!r}", exit_code=EXIT_INVALID_ARGS
        ) from exc
    edge = TunnelEdge(
        src_sha=src_sha,
        dst_sha=dst_sha,
        hall=hall,
        boundary_object=boundary,
        weight=float(args.get("weight", 0.85)),
        direction=str(args.get("direction", "bi")),
        epistemic_tier=tier,
    )
    note_line = encode_tunnel_note(edge)
    worker_id = str(args["worker_id"]) if args.get("worker_id") else None
    note_commit = plumbing.append_note_line(
        "refs/notes/tunnels", src_sha, note_line, worker_id=worker_id
    )
    return {
        "ok": True,
        "action": "link",
        "note_commit": note_commit,
        "note_line": note_line,
        "edge": to_jsonable(edge),
    }


def _tool_tunnel_walk(
    repo_path: Path, plumbing: GitPlumbing, args: dict[str, Any], bridge: RustBridge
) -> dict[str, Any]:
    from git_cortex.cache import (  # noqa: PLC0415
        open_readonly_cache,
        query_hybrid_walk,
        rebuild_cache,
        resolve_cache_path,
    )

    query = str(args.get("query", "")).strip()
    seed_sha = str(args["seed_sha"]).strip() if args.get("seed_sha") else None
    if not query and seed_sha:
        query = seed_sha
    if not query:
        raise GitCortexError(
            "query or seed_sha is required for tunnel walk", exit_code=EXIT_INVALID_ARGS
        )
    walk_hall: HallType | None = _parse_hall(str(args["hall"])) if args.get("hall") else None
    raw_prof = str(args["sae_profile"]) if args.get("sae_profile") else None
    sae_profile = _parse_sae_profile(raw_prof)
    cache_path = resolve_cache_path(repo_path)
    ro_conn = open_readonly_cache(cache_path)
    if ro_conn is not None:
        ro_conn.close()
    else:
        wings_check = plumbing.run_git(
            ["for-each-ref", "--format=%(refname)", "refs/wings/"], check=False
        )
        if wings_check.stdout.strip():
            rebuild_cache(plumbing, incremental=True, bridge=bridge, enable_qvec=True)
    hits = query_hybrid_walk(
        repo_path,
        query,
        seed_sha=seed_sha,
        wing=str(args["wing"]) if args.get("wing") else None,
        hall=walk_hall,
        hops=int(args.get("hops", 2)),
        top_k=int(args.get("top_k", 10)),
        include_historical=bool(args.get("include_historical", False)),
        sae_profile=sae_profile,
        bridge=bridge,
        as_of=str(args["as_of"]) if args.get("as_of") else None,
        question_date=str(args["question_date"]) if args.get("question_date") else None,
    )
    return {
        "ok": True,
        "action": "walk",
        "query": query,
        "count": len(hits),
        "hits": [to_jsonable(h) for h in hits],
    }


def _tool_tunnel(repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    action = str(args.get("action", "")).strip()
    plumbing = GitPlumbing(repo_path)
    if action == "link":
        return _tool_tunnel_link(plumbing, args)
    if action == "walk":
        return _tool_tunnel_walk(repo_path, plumbing, args, bridge)
    raise GitCortexError(
        f"Unsupported tunnel action {action!r}; expected link or walk",
        exit_code=EXIT_INVALID_ARGS,
    )


def _brainstorm_po_or_octopus(
    plumbing: GitPlumbing, mode: str, args: dict[str, Any], bridge: RustBridge
) -> dict[str, Any]:
    from git_cortex.creativity import (  # noqa: PLC0415
        commit_bisociation_octopus,
        promote_graft_to_wing,
        run_po_graft,
    )

    promote_graft = args.get("promote_graft")
    wing = str(args.get("wing", "architecture"))
    if isinstance(promote_graft, str) and promote_graft:
        scm_nodes = list(args.get("scm_nodes") or [])
        commit_sha = promote_graft_to_wing(
            plumbing,
            promote_graft,
            wing,
            scm_nodes,
            harm_threshold=float(args.get("harm_threshold", 0.25)),
            bridge=bridge,
        )
        return {"ok": True, "mode": mode, "promoted_commit": commit_sha, "wing": wing}

    if mode == "po":
        target_commit = str(args.get("target_commit", "")).strip()
        parents = [str(p) for p in (args.get("parent_commits") or [])]
        if not target_commit or not parents:
            raise GitCortexError(
                "target_commit and parent_commits are required for po graft",
                exit_code=EXIT_INVALID_ARGS,
            )
        raw_po_scm = args.get("scm_nodes")
        po_scm = list(raw_po_scm) if isinstance(raw_po_scm, list) and raw_po_scm else None
        res = run_po_graft(plumbing, target_commit, parents, scm_nodes=po_scm, bridge=bridge)
        return {"ok": True, "mode": "po", **res}

    parents = [str(p) for p in (args.get("parent_commits") or [])]
    synth = str(args.get("synthesis_markdown", ""))
    if not parents or not synth:
        raise GitCortexError(
            "parent_commits and synthesis_markdown are required for octopus synthesis",
            exit_code=EXIT_INVALID_ARGS,
        )
    raw_tr = args.get("trailers")
    trailers = {str(k): str(v) for k, v in raw_tr.items()} if isinstance(raw_tr, dict) else None
    commit_sha = commit_bisociation_octopus(
        plumbing, wing, parents, synth, trailers=trailers, bridge=bridge
    )
    return {"ok": True, "mode": "octopus", "commit_sha": commit_sha, "wing": wing}


def _tool_brainstorm(repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.creativity import (  # noqa: PLC0415
        run_dmn_wandering,
        run_ecn_gate,
        run_llull_collision,
    )

    mode = str(args.get("mode", "")).strip()
    plumbing = GitPlumbing(repo_path)
    raw_prof = str(args.get("sae_profile")) if args.get("sae_profile") else None
    sae_profile = _parse_sae_profile(raw_prof)

    if mode == "dmn":
        hits = run_dmn_wandering(
            repo_path,
            seed_sha=str(args["seed_sha"]) if args.get("seed_sha") else None,
            hops=int(args.get("hops", 2)),
            profile=sae_profile or SAEProfile.AGUDEZA,
            top_k=int(args.get("top_k", 8)),
            bridge=bridge,
        )
        return {
            "ok": True,
            "mode": "dmn",
            "count": len(hits),
            "hits": [to_jsonable(h) for h in hits],
        }
    if mode == "llull":
        wings = tuple(str(w) for w in (args.get("wings") or ["research", "architecture"]))
        res = run_llull_collision(
            plumbing, wings, profile=sae_profile or SAEProfile.ANTI_CONSENSUS, bridge=bridge
        )
        return {"ok": True, "mode": "llull", **res}
    if mode in ("po", "octopus"):
        return _brainstorm_po_or_octopus(plumbing, mode, args, bridge)
    if mode == "ecn":
        idea = dict(args.get("idea_payload") or {})
        if not idea:
            raise GitCortexError(
                "idea_payload is required for ecn mode", exit_code=EXIT_INVALID_ARGS
            )
        diamond = run_ecn_gate(idea, bridge=bridge)
        return {"ok": True, "mode": "ecn", "result": to_jsonable(diamond)}
    raise GitCortexError(
        f"Unsupported brainstorm mode {mode!r}; expected dmn|llull|po|octopus|ecn",
        exit_code=EXIT_INVALID_ARGS,
    )


def _tool_attractor(repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.cache import (  # noqa: PLC0415
        rebuild_cache,
        resolve_cache_path,
        score_attractors_fast,
    )

    action = str(args.get("action", "list"))
    plumbing = GitPlumbing(repo_path)
    if action == "list":
        specs = plumbing.list_attractors()
        return {"ok": True, "count": len(specs), "attractors": [to_jsonable(s) for s in specs]}
    if action == "pin":
        aid = str(args.get("attractor_id", "")).strip()
        title = str(args.get("title", "")).strip()
        qtext = str(args.get("query_text", "")).strip()
        if not aid or not title or not qtext:
            raise GitCortexError(
                "attractor_id, title, and query_text are required to pin an attractor",
                exit_code=EXIT_INVALID_ARGS,
            )
        spec = AttractorSpec(
            attractor_id=aid,
            title=title,
            query_text=qtext,
            wing_hint=str(args.get("wing_hint", "")),
            priority=int(args.get("priority", 1)),
        )
        ref_oid = plumbing.pin_attractor(spec)
        cache_path = resolve_cache_path(repo_path)
        if cache_path.is_file() and cache_path.stat().st_size > 0:
            rebuild_cache(plumbing, incremental=True, bridge=bridge, enable_qvec=True)
        return {"ok": True, "action": "pin", "ref_oid": ref_oid, "attractor": to_jsonable(spec)}
    if action == "score":
        text = str(args.get("drawer_text", "")).strip()
        sha = str(args.get("drawer_sha", "probe"))
        if not text:
            raise GitCortexError(
                "drawer_text is required for attractor score", exit_code=EXIT_INVALID_ARGS
            )
        hits = score_attractors_fast(repo_path, text, sha, top_k=int(args.get("top_k", 3)))
        return {
            "ok": True,
            "action": "score",
            "hits": [{"attractor_id": aid, "score": sc} for aid, sc in hits],
        }
    raise GitCortexError(f"Unsupported attractor action {action!r}", exit_code=EXIT_INVALID_ARGS)


def _tool_logbook(repo_path: Path, args: dict[str, Any], _bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.sleep import quintus_celestial_fix  # noqa: PLC0415

    action = str(args.get("action", "append"))
    plumbing = GitPlumbing(repo_path)
    epoch_id = str(args.get("epoch_id", "epoch-001")).strip() or "epoch-001"
    if action == "quintus":
        entry = quintus_celestial_fix(plumbing, epoch_id)
        return {"ok": True, "action": "quintus", "entry": to_jsonable(entry)}
    if action == "append":
        locus_index = int(args.get("locus_index", 1))
        drift_hops = int(args.get("drift_hops", 0))
        entry = CaptainLogEntry(
            epoch_id=epoch_id,
            locus_index=locus_index,
            drift_hops=drift_hops,
            token_reserve_pct=float(args.get("token_reserve_pct", 100.0)),
            summary=str(args.get("summary", "")),
            wing_tip_sha=str(args.get("wing_tip_sha", "")),
            quintus_verified=bool(args.get("quintus_verified", False)),
        )
        commit_sha = plumbing.append_captains_log(entry)
        res: dict[str, Any] = {
            "ok": True,
            "action": "append",
            "commit_sha": commit_sha,
            "entry": to_jsonable(entry),
            "quintus_triggered": False,
        }
        if (locus_index > 0 and locus_index % QUINTUS_MODULO == 0) or drift_hops >= QUINTUS_MODULO:
            fixed = quintus_celestial_fix(plumbing, epoch_id)
            res["quintus_triggered"] = True
            res["quintus_fix"] = to_jsonable(fixed)
        return res
    raise GitCortexError(f"Unsupported logbook action {action!r}", exit_code=EXIT_INVALID_ARGS)


def _tool_wunderkammer(
    repo_path: Path, args: dict[str, Any], _bridge: RustBridge
) -> dict[str, Any]:
    from git_cortex.creativity import (  # noqa: PLC0415
        get_wunderkammer_status,
        record_wunderkammer_anomaly,
    )

    action = str(args.get("action", "status"))
    plumbing = GitPlumbing(repo_path)
    if action == "status":
        status = get_wunderkammer_status(
            plumbing,
            theta_shift=float(args.get("theta_shift", 1.50)),
            min_open=int(args.get("min_open", 3)),
        )
        return {"ok": True, **status}
    if action == "add":
        summary = str(args.get("summary", "")).strip()
        if not summary:
            raise GitCortexError(
                "summary is required for wunderkammer add", exit_code=EXIT_INVALID_ARGS
            )
        oid_len = 64 if plumbing.object_format == "sha256" else 40
        sha = str(args.get("sha") or hashlib.sha256(summary.encode("utf-8")).hexdigest()[:oid_len])
        anomaly = WunderkammerAnomaly(
            sha=sha,
            paradigm=str(args.get("paradigm", "P1")),
            weight=float(args.get("weight", 0.5)),
            status=str(args.get("status", "open")),
            domain=str(args.get("domain", "research")),
            summary=summary,
        )
        res = record_wunderkammer_anomaly(plumbing, anomaly)
        return {"ok": True, "action": "add", **res}
    raise GitCortexError(f"Unsupported wunderkammer action {action!r}", exit_code=EXIT_INVALID_ARGS)


def _tool_capsule_synthesize(
    _repo_path: Path, args: dict[str, Any], bridge: RustBridge
) -> dict[str, Any]:
    from git_cortex.capsule_bridge import CapsuleGatewayAdapter  # noqa: PLC0415

    action = str(args.get("action", "synthesize"))
    base_url = str(args.get("base_url", "http://127.0.0.1:8748"))
    offline_fallback = bool(args.get("offline_fallback", True))
    with CapsuleGatewayAdapter(base_url=base_url, bridge=bridge) as adapter:
        if action == "health":
            return {"ok": True, "action": "health", "health": adapter.health()}
        if action == "synthesize":
            idea = dict(args.get("idea") or {})
            if not idea:
                raise GitCortexError(
                    "idea object is required for synthesize", exit_code=EXIT_INVALID_ARGS
                )
            diamond = adapter.synthesize(idea, offline_fallback=offline_fallback)
            return {"ok": True, "action": "synthesize", "result": to_jsonable(diamond)}
        if action == "synthesize_batch":
            ideas = [dict(item) for item in (args.get("ideas") or [])]
            if not ideas:
                raise GitCortexError(
                    "ideas list is required for synthesize_batch", exit_code=EXIT_INVALID_ARGS
                )
            batch = adapter.synthesize_batch(
                ideas,
                batch_id=str(args.get("batch_id", "CORTEX-BATCH-001")),
                offline_fallback=offline_fallback,
            )
            return {"ok": True, "action": "synthesize_batch", "result": to_jsonable(batch)}
        if action == "codex_search":
            query = str(args.get("query", "")).strip()
            if not query:
                raise GitCortexError(
                    "query is required for codex_search", exit_code=EXIT_INVALID_ARGS
                )
            hits = adapter.codex_search(
                query,
                kind=str(args["kind"]) if args.get("kind") else None,
                limit=int(args.get("limit", 20)),
            )
            return {"ok": True, "action": "codex_search", "count": len(hits), "results": hits}
    raise GitCortexError(f"Unsupported capsule action {action!r}", exit_code=EXIT_INVALID_ARGS)


def _tool_operad(repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.capsule_bridge import (  # noqa: PLC0415
        export_bwiop_capsule,
        import_bwiop_capsule,
        verify_bwiop_capsule,
    )

    action = str(args.get("action", "")).strip()
    raw_secret = args.get("secret")
    secret: str | None = str(raw_secret) if isinstance(raw_secret, str) and raw_secret else None
    plumbing = GitPlumbing(repo_path)
    if action == "export":
        wing = str(args.get("wing", "")).strip()
        if not wing:
            raise GitCortexError("wing is required for operad export", exit_code=EXIT_INVALID_ARGS)
        max_taint = _parse_taint(str(args.get("max_taint", "T2")))
        capsule = export_bwiop_capsule(
            plumbing, wing, max_taint=max_taint, secret=secret, bridge=bridge
        )
        return {"ok": True, "action": "export", "capsule": capsule.to_dict()}
    if action == "verify":
        capsule_obj = args.get("capsule")
        if not isinstance(capsule_obj, dict):
            raise GitCortexError(
                "capsule object is required for operad verify", exit_code=EXIT_INVALID_ARGS
            )
        res = verify_bwiop_capsule(capsule_obj, secret=secret, bridge=bridge)
        return {"ok": bool(res.get("verified", False)), "action": "verify", **res}
    if action == "import":
        capsule_obj = args.get("capsule")
        if not isinstance(capsule_obj, dict):
            raise GitCortexError(
                "capsule object is required for operad import", exit_code=EXIT_INVALID_ARGS
            )
        res = import_bwiop_capsule(plumbing, capsule_obj, secret=secret, bridge=bridge)
        return {"ok": True, "action": "import", **res}
    raise GitCortexError(
        f"Unsupported operad action {action!r}; expected export|verify|import",
        exit_code=EXIT_INVALID_ARGS,
    )


def _tool_sleep(repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.sleep import run_sleep_consolidation  # noqa: PLC0415

    plumbing = GitPlumbing(repo_path)
    res = run_sleep_consolidation(
        plumbing,
        rehearse_due=bool(args.get("rehearse_due", True)),
        unverified_ttl_days=int(args.get("unverified_ttl_days", 7)),
        apoptosis_days=int(args.get("apoptosis_days", 14)),
        evaporation_rho=float(args.get("evaporation_rho", 0.15)),
        rebuild_cache=bool(args.get("rebuild_cache", True)),
        bridge=bridge,
    )
    return {"ok": True, **res}


def _tool_status(repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.cache import (  # noqa: PLC0415
        compute_cache_checksum,
        resolve_cache_path,
        zpd_review_queue,
    )
    from git_cortex.compat import audit_git3_readiness  # noqa: PLC0415
    from git_cortex.creativity import get_wunderkammer_status  # noqa: PLC0415

    due_limit = int(args.get("due_limit", 10))
    plumbing = GitPlumbing(repo_path, use_reftable=False)
    cache_path = resolve_cache_path(repo_path)
    cache_exists = cache_path.is_file() and cache_path.stat().st_size > 0
    cache_checksum = compute_cache_checksum(cache_path) if cache_exists else ""

    initialized = plumbing.git_dir.exists()
    focus_slots: list[dict[str, Any]] = []
    objects: dict[str, int] = {}
    attractors_count = 0
    wunderkammer: dict[str, Any] = {
        "open_anomalies": 0,
        "psi_crisis": 0.0,
        "trigger": "NORMAL_SCIENCE",
    }
    git_compat: dict[str, Any] = {}
    object_format = "sha1"
    if initialized:
        try:
            focus_slots = [to_jsonable(s) for s in plumbing.get_focus_slots()]
            objects = plumbing.count_objects()
            attractors_count = len(plumbing.list_attractors())
            wunderkammer = get_wunderkammer_status(plumbing)
            object_format = plumbing.object_format
            git_compat = audit_git3_readiness(plumbing)
        except (GitCortexError, OSError):
            initialized = False

    due = zpd_review_queue(repo_path, limit=due_limit) if cache_exists else []
    return {
        "ok": True,
        "initialized": initialized,
        "repo_path": str(repo_path),
        "object_format": object_format,
        "git_compat": git_compat,
        "focus_slots": focus_slots,
        "zpd_due_count": len(due),
        "zpd_due": due,
        "wunderkammer": wunderkammer,
        "attractors_count": attractors_count,
        "cache": {
            "path": str(cache_path),
            "exists": cache_exists,
            "checksum": cache_checksum,
        },
        "git_objects": objects,
        "rust_bridge": bridge.ping(),
    }


def _tool_mve(_repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.sleep import run_mve_suite  # noqa: PLC0415

    suite = str(args.get("suite", "all"))
    evolve_zpd = bool(args.get("evolve_zpd", False))
    raw_dir = args.get("work_dir")
    work_dir = Path(str(raw_dir)).expanduser() if isinstance(raw_dir, str) and raw_dir else None
    report = run_mve_suite(suite=suite, evolve_zpd=evolve_zpd, bridge=bridge, work_dir=work_dir)
    return report.to_dict()


def _utc_iso_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tool_kg(repo_path: Path, args: dict[str, Any], _bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.cache import (  # noqa: PLC0415
        add_entity,
        add_triple,
        invalidate_triple,
        query_entity,
        timeline,
    )

    action = str(args.get("action") or "").strip().lower()
    if action == "add_entity":
        ename = str(args.get("entity_name") or args.get("subject") or "").strip()
        if not ename:
            raise GitCortexError("entity_name is required", exit_code=EXIT_INVALID_ARGS)
        props = args.get("properties")
        ent = add_entity(
            repo_path,
            ename,
            entity_type=str(args.get("entity_type") or "entity"),
            properties=props if isinstance(props, dict) else None,
        )
        return {"ok": True, "action": "add_entity", "entity": ent}
    if action == "add":
        subj = str(args.get("subject") or "").strip()
        pred = str(args.get("predicate") or "").strip()
        obj = str(args.get("object") or args.get("obj") or "").strip()
        if not subj or not pred or not obj:
            raise GitCortexError(
                "subject, predicate, and object are required for kg add",
                exit_code=EXIT_INVALID_ARGS,
            )
        triple = add_triple(
            repo_path,
            subj,
            pred,
            obj,
            valid_from=str(args["valid_from"]) if args.get("valid_from") else None,
            valid_to=str(args["valid_to"]) if args.get("valid_to") else None,
            confidence=float(args.get("confidence", 1.0)),
            source_file=str(args.get("source_file") or ""),
            source_drawer_id=str(args.get("source_drawer_id") or ""),
            triple_id=str(args["triple_id"]) if args.get("triple_id") else None,
        )
        return {"ok": True, "action": "add", "triple": triple}
    if action == "query":
        ename = str(args.get("entity_name") or args.get("subject") or "").strip()
        if not ename:
            raise GitCortexError(
                "entity_name is required for kg query", exit_code=EXIT_INVALID_ARGS
            )
        facts = query_entity(
            repo_path,
            ename,
            as_of=str(args["as_of"]) if args.get("as_of") else None,
            predicate=str(args["predicate"]) if args.get("predicate") else None,
            direction=str(args.get("direction") or "both"),
            include_invalidated=bool(args.get("include_invalidated", False)),
        )
        return {"ok": True, "action": "query", "entity": ename, "count": len(facts), "facts": facts}
    if action == "timeline":
        tl_entity = str(args.get("entity_name") or "").strip() or None
        facts = timeline(
            repo_path,
            tl_entity,
            predicate=str(args["predicate"]) if args.get("predicate") else None,
            limit=max(1, min(int(args.get("limit", 100)), 500)),
        )
        return {
            "ok": True,
            "action": "timeline",
            "entity": tl_entity,
            "count": len(facts),
            "facts": facts,
        }
    if action == "invalidate":
        tid = str(args["triple_id"]) if args.get("triple_id") else None
        subj = str(args.get("subject") or "").strip()
        pred = str(args.get("predicate") or "").strip()
        obj = str(args.get("object") or args.get("obj") or "").strip()
        if tid is None and (not subj or not pred or not obj):
            raise GitCortexError(
                "triple_id or (subject, predicate, object) required for kg invalidate",
                exit_code=EXIT_INVALID_ARGS,
            )
        updated = invalidate_triple(
            repo_path,
            subj,
            pred,
            obj,
            valid_to=str(args["valid_to"]) if args.get("valid_to") else None,
            triple_id=tid,
        )
        return {"ok": True, "action": "invalidate", "invalidated": updated}
    raise GitCortexError(
        f"Unsupported kg action {action!r}; expected add|add_entity|query|timeline|invalidate",
        exit_code=EXIT_INVALID_ARGS,
    )


def _diary_slug(agent: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", agent.strip()).strip("._-")
    return clean[:40] or "agent"


def _diary_write(
    repo_path: Path,
    plumbing: GitPlumbing,
    agent: str,
    slug: str,
    args: dict[str, Any],
    bridge: RustBridge,
) -> dict[str, Any]:
    from git_cortex.cache import rebuild_cache  # noqa: PLC0415

    content = str(args.get("content") or "")
    if not content.strip():
        raise GitCortexError("content is required for diary write", exit_code=EXIT_INVALID_ARGS)
    req_wing = str(args["wing"]).strip() if args.get("wing") else ""
    wing = req_wing or ("diary" if _is_valid_wing(repo_path, "diary") else "codebase")
    room = str(args.get("room") or f"diary_{slug}").strip()
    hall = _parse_hall(str(args.get("hall") or "mnemonic_index"))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:8]
    drawer_id = f"diary-{slug}-{stamp}-{digest}"[:56]
    drawer = DrawerRecord(
        drawer_id=drawer_id,
        wing=wing,
        hall=hall,
        room=room,
        content=content,
        aaak_cue=f"DIARY:{slug}",
        why_link=f"Specialist agent diary entry by {agent}",
        trailers={"Agent-Name": agent, "Diary-Entry": "true"},
    )
    verdict = evaluate_remember_gate(
        repo_path, drawer, bridge=bridge, active_slots=_count_active_slots(plumbing)
    )
    if not verdict.passed:
        raise GitCortexError(
            "; ".join(verdict.reasons) or "Diary entry blocked by Gate-0",
            exit_code=verdict.exit_code,
        )
    blob_sha, commit_sha = plumbing.commit_drawer(drawer)
    rebuild_cache(plumbing, incremental=True, bridge=bridge, enable_qvec=True)
    return {
        "ok": True,
        "action": "write",
        "agent": agent,
        "drawer_id": drawer_id,
        "wing": wing,
        "room": room,
        "blob_sha": blob_sha,
        "commit_sha": commit_sha,
    }


def _diary_read(
    repo_path: Path,
    plumbing: GitPlumbing,
    agent: str,
    slug: str,
    args: dict[str, Any],
    bridge: RustBridge,
) -> dict[str, Any]:
    limit = max(1, min(int(args.get("limit", 20)), 200))
    since = str(args.get("since") or "").strip()
    conn = _ensure_cache_ro(repo_path, plumbing, bridge)
    if conn is None:
        return {"ok": True, "action": "read", "agent": agent, "count": 0, "entries": []}
    try:
        sql = (
            "SELECT d.sha, d.drawer_id, d.wing, d.room, d.aaak_cue, d.content, d.created_at "
            "FROM drawers d "
            "WHERE (d.wing = 'diary' OR d.room = 'diary' OR d.room LIKE 'diary_%' "
            "OR d.aaak_cue LIKE 'DIARY:%') "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM epigenetic_marks e "
            "  WHERE e.sha = d.sha AND e.state = 'methylated'"
            ") "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM bitemporal_triples b "
            "  WHERE b.subject = d.sha "
            "  AND b.superseded_by IS NOT NULL AND b.superseded_by != ''"
            ") "
            "ORDER BY d.created_at DESC, d.drawer_id DESC"
        )
        rows = conn.execute(sql).fetchall()
    finally:
        conn.close()
    filter_agent = args.get("agent")
    out_entries: list[dict[str, Any]] = []
    for r in rows:
        created_at = str(r["created_at"] or "")
        if since and created_at and created_at < since:
            continue
        r_room = str(r["room"] or "")
        r_cue = str(r["aaak_cue"] or "")
        if filter_agent and r_room != f"diary_{slug}" and r_cue != f"DIARY:{slug}":
            continue
        out_entries.append(
            {
                "sha": str(r["sha"]),
                "drawer_id": str(r["drawer_id"]),
                "wing": str(r["wing"]),
                "room": r_room,
                "content": str(r["content"]),
                "created_at": created_at,
            }
        )
        if len(out_entries) >= limit:
            break
    return {
        "ok": True,
        "action": "read",
        "agent": agent,
        "count": len(out_entries),
        "entries": out_entries,
    }


def _tool_diary(repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    action = str(args.get("action") or "read").strip().lower()
    agent = str(args.get("agent") or "agent").strip() or "agent"
    slug = _diary_slug(agent)
    plumbing = GitPlumbing(repo_path)
    if action == "write":
        return _diary_write(repo_path, plumbing, agent, slug, args, bridge)
    if action == "read":
        return _diary_read(repo_path, plumbing, agent, slug, args, bridge)
    raise GitCortexError(
        f"Unsupported diary action {action!r}; expected write or read",
        exit_code=EXIT_INVALID_ARGS,
    )


def _lookup_drawer_row(conn: sqlite3.Connection, ident: str) -> sqlite3.Row | None:
    row = conn.execute(
        "SELECT d.sha, d.commit_sha, d.wing, d.hall, d.room, d.drawer_id, "
        "d.aaak_cue, d.content, d.created_at, d.source_path, d.source_blob_sha "
        "FROM drawers d WHERE d.sha = ? OR d.drawer_id = ? "
        "ORDER BY d.created_at DESC LIMIT 1",
        (ident, ident),
    ).fetchone()
    return row if isinstance(row, sqlite3.Row) else None


def _tombstone_drawer(
    plumbing: GitPlumbing,
    *,
    old_sha: str,
    created_at: str,
    superseded_by: str,
    now_iso: str,
) -> None:
    mark = EpigeneticMark(
        sha=old_sha,
        state=EpigeneticState.METHYLATED,
        slot_tag="",
        weight=0.0,
        updated_at=now_iso,
    )
    plumbing.append_note_line("refs/notes/epigenetics", old_sha, encode_epigenetic_note(mark))
    bt = BitemporalTriple(
        subject=old_sha,
        predicate="superseded_by",
        obj=superseded_by,
        valid_from=created_at or now_iso,
        valid_to=now_iso,
        superseded_by=superseded_by,
        tx_at=now_iso,
        note_sha=old_sha,
    )
    plumbing.append_note_line(
        "refs/notes/bitemporal", old_sha, encode_bitemporal_note(bt, note_sha=old_sha)
    )


def _drawer_get(
    repo_path: Path, plumbing: GitPlumbing, args: dict[str, Any], bridge: RustBridge
) -> dict[str, Any]:
    ident = str(args.get("sha") or args.get("drawer_id") or "").strip()
    if not ident:
        raise GitCortexError("sha or drawer_id is required", exit_code=EXIT_INVALID_ARGS)
    conn = _ensure_cache_ro(repo_path, plumbing, bridge)
    if conn is None:
        raise GitCortexError(f"Drawer not found: {ident}", exit_code=EXIT_MISSING_SHA)
    try:
        row = _lookup_drawer_row(conn, ident)
    finally:
        conn.close()
    if row is None:
        raise GitCortexError(f"Drawer not found: {ident}", exit_code=EXIT_MISSING_SHA)
    sha = str(row["sha"])
    raw_map = plumbing.cat_file_batch([sha])
    content = (
        raw_map[sha].decode("utf-8", errors="replace") if sha in raw_map else str(row["content"])
    )
    return {
        "ok": True,
        "action": "get",
        "drawer": {
            "sha": sha,
            "commit_sha": str(row["commit_sha"]),
            "drawer_id": str(row["drawer_id"]),
            "wing": str(row["wing"]),
            "hall": str(row["hall"]),
            "room": str(row["room"]),
            "aaak_cue": str(row["aaak_cue"]),
            "content": content,
            "created_at": str(row["created_at"]),
            "source_path": str(row["source_path"] or ""),
            "source_blob_sha": str(row["source_blob_sha"] or ""),
        },
    }


def _drawer_list(
    repo_path: Path, plumbing: GitPlumbing, args: dict[str, Any], bridge: RustBridge
) -> dict[str, Any]:
    limit = max(1, min(int(args.get("limit", 50)), 200))
    include_hist = bool(args.get("include_historical", False))
    wing = str(args["wing"]) if args.get("wing") else None
    room = str(args["room"]) if args.get("room") else None
    hall = str(args["hall"]) if args.get("hall") else None
    conn = _ensure_cache_ro(repo_path, plumbing, bridge)
    if conn is None:
        return {"ok": True, "action": "list", "count": 0, "drawers": []}
    try:
        rows = conn.execute(
            "SELECT d.sha, d.drawer_id, d.wing, d.hall, d.room, d.aaak_cue, "
            "SUBSTR(d.content, 1, 200) AS snippet, d.created_at "
            "FROM drawers d "
            "WHERE (? IS NULL OR d.wing = ?) "
            "AND (? IS NULL OR d.room = ?) "
            "AND (? IS NULL OR d.hall = ?) "
            "AND (? = 1 OR NOT EXISTS ("
            "  SELECT 1 FROM epigenetic_marks e WHERE e.sha = d.sha AND e.state = 'methylated'"
            ")) "
            "AND (? = 1 OR NOT EXISTS ("
            "  SELECT 1 FROM bitemporal_triples b "
            "  WHERE b.subject = d.sha AND b.superseded_by IS NOT NULL AND b.superseded_by != ''"
            ")) "
            "ORDER BY d.created_at DESC, d.drawer_id ASC LIMIT ?",
            (
                wing,
                wing,
                room,
                room,
                hall,
                hall,
                1 if include_hist else 0,
                1 if include_hist else 0,
                limit,
            ),
        ).fetchall()
    finally:
        conn.close()
    items = [
        {
            "sha": str(r["sha"]),
            "drawer_id": str(r["drawer_id"]),
            "wing": str(r["wing"]),
            "hall": str(r["hall"]),
            "room": str(r["room"]),
            "snippet": str(r["snippet"] or ""),
            "created_at": str(r["created_at"] or ""),
        }
        for r in rows
    ]
    return {"ok": True, "action": "list", "count": len(items), "drawers": items}


def _drawer_update(
    repo_path: Path, plumbing: GitPlumbing, args: dict[str, Any], bridge: RustBridge
) -> dict[str, Any]:
    from git_cortex.cache import rebuild_cache  # noqa: PLC0415

    ident = str(args.get("sha") or args.get("drawer_id") or "").strip()
    content = str(args.get("content") or "")
    if not ident or not content.strip():
        raise GitCortexError(
            "drawer_id/sha and non-empty content are required for update",
            exit_code=EXIT_INVALID_ARGS,
        )
    conn = _ensure_cache_ro(repo_path, plumbing, bridge)
    if conn is None:
        raise GitCortexError(f"Drawer not found: {ident}", exit_code=EXIT_MISSING_SHA)
    try:
        row = _lookup_drawer_row(conn, ident)
    finally:
        conn.close()
    if row is None:
        raise GitCortexError(f"Drawer not found: {ident}", exit_code=EXIT_MISSING_SHA)
    old_sha = str(row["sha"])
    did = str(row["drawer_id"])
    new_drawer = DrawerRecord(
        drawer_id=did,
        wing=str(args.get("wing") or row["wing"]),
        hall=_parse_hall(str(args.get("hall") or row["hall"])),
        room=str(args.get("room") or row["room"]),
        content=content,
        aaak_cue=str(args.get("aaak_cue") if args.get("aaak_cue") is not None else row["aaak_cue"]),
        why_link=str(args.get("why_link") or f"Updated drawer {did}"),
        source_path=str(row["source_path"] or ""),
        source_blob_sha=str(row["source_blob_sha"] or ""),
        trailers={"Supersedes-SHA": old_sha},
    )
    verdict = evaluate_remember_gate(
        repo_path, new_drawer, bridge=bridge, active_slots=_count_active_slots(plumbing)
    )
    if not verdict.passed:
        raise GitCortexError(
            "; ".join(verdict.reasons) or "Updated drawer blocked by Gate-0",
            exit_code=verdict.exit_code,
        )
    new_blob_sha, new_commit_sha = plumbing.commit_drawer(new_drawer)
    if new_blob_sha != old_sha:
        _tombstone_drawer(
            plumbing,
            old_sha=old_sha,
            created_at=str(row["created_at"] or ""),
            superseded_by=new_blob_sha,
            now_iso=_utc_iso_now(),
        )
    rebuild_cache(plumbing, incremental=True, bridge=bridge, enable_qvec=True)
    return {
        "ok": True,
        "action": "update",
        "drawer_id": did,
        "old_sha": old_sha,
        "new_sha": new_blob_sha,
        "commit_sha": new_commit_sha,
    }


def _drawer_delete(
    repo_path: Path, plumbing: GitPlumbing, args: dict[str, Any], bridge: RustBridge
) -> dict[str, Any]:
    from git_cortex.cache import rebuild_cache  # noqa: PLC0415

    ident = str(args.get("sha") or args.get("drawer_id") or "").strip()
    if not ident:
        raise GitCortexError("sha or drawer_id is required", exit_code=EXIT_INVALID_ARGS)
    conn = _ensure_cache_ro(repo_path, plumbing, bridge)
    if conn is None:
        raise GitCortexError(f"Drawer not found: {ident}", exit_code=EXIT_MISSING_SHA)
    try:
        row = _lookup_drawer_row(conn, ident)
    finally:
        conn.close()
    if row is None:
        raise GitCortexError(f"Drawer not found: {ident}", exit_code=EXIT_MISSING_SHA)
    old_sha = str(row["sha"])
    _tombstone_drawer(
        plumbing,
        old_sha=old_sha,
        created_at=str(row["created_at"] or ""),
        superseded_by="tombstone",
        now_iso=_utc_iso_now(),
    )
    rebuild_cache(plumbing, incremental=True, bridge=bridge, enable_qvec=True)
    return {
        "ok": True,
        "action": "delete",
        "drawer_id": str(row["drawer_id"]),
        "sha": old_sha,
        "tombstoned": True,
    }


def _simhash_hamming(a: bytes, b: bytes) -> int:
    if len(a) != 8 or len(b) != 8:
        return 64
    return sum((x ^ y).bit_count() for x, y in zip(a, b, strict=True))


def _drawer_dedup(
    repo_path: Path, plumbing: GitPlumbing, args: dict[str, Any], bridge: RustBridge
) -> dict[str, Any]:
    from git_cortex.cache import rebuild_cache  # noqa: PLC0415
    from git_cortex.rust_bridge import compute_simhash64  # noqa: PLC0415

    wing = str(args["wing"]) if args.get("wing") else None
    threshold = float(args.get("threshold", 0.95))
    dry_run = bool(args.get("dry_run", False))
    max_hamming = 0 if threshold >= 0.99 else 4 if threshold >= 0.90 else 8

    conn = _ensure_cache_ro(repo_path, plumbing, bridge)
    if conn is None:
        return {"ok": True, "action": "dedup", "duplicates_found": 0, "tombstoned": 0}
    try:
        rows = conn.execute(
            "SELECT d.sha, d.drawer_id, d.content, d.created_at "
            "FROM drawers d "
            "WHERE (? IS NULL OR d.wing = ?) "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM epigenetic_marks e WHERE e.sha = d.sha AND e.state = 'methylated'"
            ") "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM bitemporal_triples b "
            "  WHERE b.subject = d.sha AND b.superseded_by IS NOT NULL AND b.superseded_by != ''"
            ") "
            "ORDER BY d.created_at ASC, d.drawer_id ASC",
            (wing, wing),
        ).fetchall()
    finally:
        conn.close()

    kept: list[tuple[str, str, bytes]] = []
    dups: list[tuple[str, str, str, str]] = []
    for r in rows:
        sha = str(r["sha"])
        norm = re.sub(r"\s+", " ", str(r["content"] or "").strip().lower())
        sh = compute_simhash64(norm)
        canon_sha = ""
        for k_sha, k_norm, k_sh in kept:
            if norm == k_norm or (len(norm) >= 16 and _simhash_hamming(sh, k_sh) <= max_hamming):
                canon_sha = k_sha
                break
        if canon_sha:
            dups.append((sha, str(r["drawer_id"]), str(r["created_at"] or ""), canon_sha))
        else:
            kept.append((sha, norm, sh))

    now_iso = _utc_iso_now()
    tombstoned = 0
    if not dry_run and dups:
        for d_sha, _, created_at, canon_sha in dups:
            _tombstone_drawer(
                plumbing,
                old_sha=d_sha,
                created_at=created_at,
                superseded_by=canon_sha,
                now_iso=now_iso,
            )
            tombstoned += 1
        rebuild_cache(plumbing, incremental=True, bridge=bridge, enable_qvec=True)

    return {
        "ok": True,
        "action": "dedup",
        "dry_run": dry_run,
        "scanned": len(rows),
        "duplicates_found": len(dups),
        "tombstoned": tombstoned,
        "clusters": [
            {"duplicate_sha": s, "drawer_id": did, "canonical_sha": c} for s, did, _, c in dups[:20]
        ],
    }


def _tool_drawer(repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    action = str(args.get("action") or "").strip().lower()
    plumbing = GitPlumbing(repo_path)
    if action == "get":
        return _drawer_get(repo_path, plumbing, args, bridge)
    if action == "list":
        return _drawer_list(repo_path, plumbing, args, bridge)
    if action == "update":
        return _drawer_update(repo_path, plumbing, args, bridge)
    if action == "delete":
        return _drawer_delete(repo_path, plumbing, args, bridge)
    if action == "dedup":
        return _drawer_dedup(repo_path, plumbing, args, bridge)
    raise GitCortexError(
        f"Unsupported drawer action {action!r}; expected get|list|update|delete|dedup",
        exit_code=EXIT_INVALID_ARGS,
    )


def _tool_wake_up(repo_path: Path, args: dict[str, Any], bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.triad_codec import format_triad_output  # noqa: PLC0415

    wing = str(args["wing"]) if args.get("wing") else None
    room = str(args["room"]) if args.get("room") else None
    limit = max(1, min(int(args.get("limit", 8)), 30))
    max_chars = max(200, min(int(args.get("max_chars", 1200)), MAX_OUTPUT_CHARS - 128))
    fmt = str(args.get("format") or "markdown").strip().lower()

    plumbing = GitPlumbing(repo_path)
    id_file = plumbing.git_dir / "info" / "cortex_identity.txt"
    identity = (
        id_file.read_text(encoding="utf-8", errors="replace").strip()
        if id_file.is_file()
        else "git-cortex L0 cognitive memory workspace"
    )
    essentials: list[dict[str, Any]] = []
    conn = _ensure_cache_ro(repo_path, plumbing, bridge)
    if conn is not None:
        try:
            rows = conn.execute(
                "SELECT d.sha, d.drawer_id, d.wing, d.room, d.aaak_cue, "
                "SUBSTR(d.content, 1, 180) AS snippet, d.created_at "
                "FROM drawers d "
                "LEFT JOIN epigenetic_marks e ON e.sha = d.sha "
                "WHERE (? IS NULL OR d.wing = ?) "
                "AND (? IS NULL OR d.room = ?) "
                "AND COALESCE(e.state, '') != 'methylated' "
                "AND NOT EXISTS ("
                "  SELECT 1 FROM bitemporal_triples b "
                "  WHERE b.subject = d.sha "
                "  AND b.superseded_by IS NOT NULL AND b.superseded_by != ''"
                ") "
                "ORDER BY (CASE WHEN e.state = 'acetylated' THEN 2 "
                "               WHEN e.state = 'poised' THEN 1 ELSE 0 END) DESC, "
                "d.created_at DESC LIMIT ?",
                (wing, wing, room, room, limit),
            ).fetchall()
            essentials = [
                {
                    "sha": str(r["sha"]),
                    "drawer_id": str(r["drawer_id"]),
                    "wing": str(r["wing"]),
                    "room": str(r["room"]),
                    "snippet": str(r["snippet"] or "").replace("\n", " ").strip(),
                }
                for r in rows
            ]
        finally:
            conn.close()

    brief_lines = [f"L0: {identity}"]
    for item in essentials:
        line = f"- [{item['wing']}/{item['room']}] {item['snippet']}"
        if sum(len(x) + 1 for x in brief_lines) + len(line) > max_chars:
            break
        brief_lines.append(line)
    brief = "\n".join(brief_lines)[:max_chars]
    payload: dict[str, Any] = {
        "ok": True,
        "identity": identity[:240],
        "essential_count": len(essentials),
        "essentials": essentials,
        "brief": brief,
    }
    if fmt == "syntex":
        payload["triad_brief"] = format_triad_output(
            {"ok": True, "hits": essentials}, fmt="syntex", max_chars=max_chars
        )
    return payload


def _tool_migrate(repo_path: Path, args: dict[str, Any], _bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.migrators import migrate_mempalace  # noqa: PLC0415

    target = str(args.get("target") or "mempalace").strip().lower()
    if target == "reftable":
        from git_cortex.compat import migrate_ref_storage_to_reftable  # noqa: PLC0415

        plumbing = GitPlumbing(repo_path, use_reftable=False)
        try:
            return migrate_ref_storage_to_reftable(
                plumbing,
                dry_run=bool(args.get("dry_run", False)),
            )
        finally:
            plumbing.close()
    if target == "git3":
        from git_cortex.compat import migrate_vault_to_git3  # noqa: PLC0415

        dst_raw = str(args.get("dst_path") or "").strip()
        if not dst_raw:
            raise GitCortexError(
                "dst_path is required for git3 migration",
                exit_code=EXIT_INVALID_ARGS,
            )
        return migrate_vault_to_git3(
            repo_path,
            Path(dst_raw).expanduser(),
            object_format=str(args.get("object_format") or "sha256"),
            bare=bool(args.get("bare", False)),
        )
    if target != "mempalace":
        raise GitCortexError(
            f"Unsupported migrate target {target!r}; expected 'mempalace', 'reftable', or 'git3'",
            exit_code=EXIT_INVALID_ARGS,
        )
    source_dir = str(args.get("source_dir") or "~/.mempalace")
    pii_policy = str(args.get("pii_policy") or "redact")
    dry_run = bool(args.get("dry_run", False))
    batch_size = int(args.get("batch_size", 1000))
    raw_max = args.get("max_rows")
    max_rows = int(raw_max) if isinstance(raw_max, int) and not isinstance(raw_max, bool) else None
    res = migrate_mempalace(
        source_dir,
        repo_path,
        pii_policy=pii_policy,
        dry_run=dry_run,
        batch_size=batch_size,
        max_rows=max_rows,
    )
    if isinstance(res.get("wings_touched"), set):
        res["wings_touched"] = sorted(res["wings_touched"])
    return res


def _tool_mine(repo_path: Path, args: dict[str, Any], _bridge: RustBridge) -> dict[str, Any]:
    from git_cortex.migrators import mine_sources  # noqa: PLC0415

    raw_paths = args.get("paths")
    if isinstance(raw_paths, str) and raw_paths.strip():
        paths: list[str] = [raw_paths.strip()]
    elif isinstance(raw_paths, list) and raw_paths:
        paths = [str(p) for p in raw_paths if str(p).strip()]
    else:
        raise GitCortexError("paths list is required for cortex_mine", exit_code=EXIT_INVALID_ARGS)
    return mine_sources(
        paths,
        repo_path,
        preset=str(args.get("preset") or "coding"),
        state_db=str(args["state_db"]) if args.get("state_db") else None,
        dry_run=bool(args.get("dry_run", False)),
        wing=str(args["wing"]) if args.get("wing") else None,
        room=str(args["room"]) if args.get("room") else None,
        hall=str(args["hall"]) if args.get("hall") else None,
        pii_policy=str(args.get("pii_policy") or "redact"),
    )


_ToolHandler = Callable[[Path, dict[str, Any], RustBridge], dict[str, Any]]

_TOOL_HANDLERS: dict[str, _ToolHandler] = {
    "cortex_init": _tool_init,
    "cortex_remember": _tool_remember,
    "cortex_switch": _tool_switch,
    "cortex_tunnel": _tool_tunnel,
    "cortex_brainstorm": _tool_brainstorm,
    "cortex_attractor": _tool_attractor,
    "cortex_logbook": _tool_logbook,
    "cortex_wunderkammer": _tool_wunderkammer,
    "cortex_capsule_synthesize": _tool_capsule_synthesize,
    "cortex_operad": _tool_operad,
    "cortex_sleep": _tool_sleep,
    "cortex_status": _tool_status,
    "cortex_mve": _tool_mve,
    "cortex_kg": _tool_kg,
    "cortex_diary": _tool_diary,
    "cortex_drawer": _tool_drawer,
    "cortex_wake_up": _tool_wake_up,
    "cortex_migrate": _tool_migrate,
    "cortex_mine": _tool_mine,
}


def call_tool(
    name: str,
    arguments: dict[str, Any],
    *,
    repo_path: Path,
    bridge: RustBridge | None = None,
) -> dict[str, Any]:
    """Execute one named git-cortex MCP tool and return its structured response dict."""
    handler = _TOOL_HANDLERS.get(name)
    if handler is None:
        raise ValueError(f"Unknown tool: {name!r}")
    active_bridge, owned = _ensure_bridge(bridge)
    try:
        return handler(repo_path, arguments, active_bridge)
    finally:
        if owned:
            active_bridge.close()


def _jsonrpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _handle_tools_call(
    req_id: Any, params: Any, repo_path: Path, bridge: RustBridge | None
) -> dict[str, Any]:
    if not isinstance(params, dict):
        return _jsonrpc_error(req_id, -32602, "Invalid params for tools/call")
    tool_name = params.get("name")
    if not isinstance(tool_name, str) or tool_name not in _TOOL_HANDLERS:
        return _jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name!r}")
    raw_args = {} if params.get("arguments") is None else params.get("arguments")
    if not isinstance(raw_args, dict):
        return _jsonrpc_error(req_id, -32602, "Tool arguments must be an object")
    try:
        payload = call_tool(tool_name, raw_args, repo_path=repo_path, bridge=bridge)
        return _make_bounded_tool_result(req_id, payload, is_error=False)
    except GitCortexError as exc:
        err = {"ok": False, "error": str(exc), "exit_code": exc.exit_code}
        return _make_bounded_tool_result(req_id, err, is_error=True)
    except GatewayClientError as exc:
        err = {"ok": False, "error": str(exc), "status": exc.status}
        return _make_bounded_tool_result(req_id, err, is_error=True)
    except (ValueError, TypeError, KeyError, OSError, json.JSONDecodeError) as exc:
        err = {"ok": False, "error": str(exc), "exit_code": EXIT_INVALID_ARGS}
        return _make_bounded_tool_result(req_id, err, is_error=True)


def handle_jsonrpc_request(
    request: dict[str, Any],
    *,
    repo_path: Path,
    bridge: RustBridge | None = None,
) -> dict[str, Any]:
    """Handle one decoded JSON-RPC 2.0 MCP request with <= 8,000-char bounded output."""
    req_id = request.get("id")
    method = request.get("method")
    if not isinstance(method, str) or not method:
        return _jsonrpc_error(req_id, -32600, "Invalid Request: missing method")

    if method == "initialize":
        params = request.get("params")
        req_ver = params.get("protocolVersion") if isinstance(params, dict) else None
        ver = (
            req_ver
            if isinstance(req_ver, str) and req_ver in _SUPPORTED_PROTOCOL_VERSIONS
            else MCP_PROTOCOL_VERSION
        )
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": ver,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )
    if method.startswith("notifications/") or method == "ping":
        return _jsonrpc_result(req_id, {})
    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": list(MCP_TOOLS)})
    if method == "tools/call":
        return _handle_tools_call(req_id, request.get("params"), repo_path, bridge)
    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")


def _read_bounded_line(stream: IO[str], max_bytes: int = _MAX_LINE_BYTES) -> tuple[str, bool]:
    """Read one newline-delimited request capped at *max_bytes* to prevent OOM."""
    chunk = stream.readline(max_bytes + 1)
    if not chunk:
        return "", False
    if not chunk.endswith("\n") and len(chunk) > max_bytes:
        while True:
            rest = stream.readline(65536)
            if not rest or rest.endswith("\n"):
                break
        return "", True
    if len(chunk.rstrip("\r\n").encode("utf-8")) > max_bytes:
        return "", True
    return chunk, False


def serve_stdio(
    repo_path: Path,
    *,
    stdin: IO[str] | None = None,
    stdout: IO[str] | None = None,
) -> int:
    """Run the newline-delimited JSON-RPC 2.0 MCP server loop over stdio."""
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout
    with RustBridge() as bridge:
        while True:
            raw_line, too_long = _read_bounded_line(in_stream)
            if too_long:
                err = _jsonrpc_error(None, -32600, f"Request line exceeds {_MAX_LINE_BYTES} bytes")
                out_stream.write(json.dumps(err, ensure_ascii=False) + "\n")
                out_stream.flush()
                continue
            if not raw_line:
                break
            line = raw_line.strip()
            if not line:
                continue
            try:
                decoded = json.loads(line)
            except json.JSONDecodeError as exc:
                err = _jsonrpc_error(None, -32700, f"Parse error: {exc}")
                out_stream.write(json.dumps(err, ensure_ascii=False) + "\n")
                out_stream.flush()
                continue
            if not isinstance(decoded, dict):
                err = _jsonrpc_error(None, -32600, "Invalid Request: expected JSON object")
                out_stream.write(json.dumps(err, ensure_ascii=False) + "\n")
                out_stream.flush()
                continue
            if "id" not in decoded:
                continue
            resp = handle_jsonrpc_request(decoded, repo_path=repo_path, bridge=bridge)
            out_stream.write(json.dumps(resp, ensure_ascii=False, separators=(",", ":")) + "\n")
            out_stream.flush()
    return 0
