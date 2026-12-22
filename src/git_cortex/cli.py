"""Command-line interface for git-cortex.

Provides 20 subcommands (`init`, `remember`, `switch`, `tunnel`, `brainstorm`,
`attractor`, `logbook`, `wunderkammer`, `capsule`, `operad`, `sleep`, `status`,
`mve`, `mcp`, `kg`, `diary`, `drawer`, `wake-up`, `migrate`, `mine`) with
`--json` / `--format` output and an 8,000-character output ceiling.
"""

from __future__ import annotations

import argparse
import json
import subprocess  # noqa: S404  # nosec B404
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from git_cortex.models import (
    EXIT_FILTER_OR_CAUSAL_BLOCK,
    EXIT_GATE0_BLOCK,
    EXIT_INVALID_ARGS,
    EXIT_MVE_FAIL,
    EXIT_OK,
    MAX_OUTPUT_CHARS,
    GatewayClientError,
    GitCortexError,
)


def _add_common_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--repo",
        dest="repo",
        default=argparse.SUPPRESS,
        help="Path to target git-cortex repository (default: current directory).",
    )
    parser.add_argument(
        "--json",
        dest="json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Emit structured JSON output bounded to <= 8,000 characters.",
    )
    parser.add_argument(
        "--format",
        dest="format",
        choices=["markdown", "json", "quipu", "qloom", "syntex"],
        default=argparse.SUPPRESS,
        help="Output wire format (markdown/json default; opt-in quipu|qloom|syntex).",
    )


def _resolve_readable_file(raw_path: str, repo_path: Path) -> Path:
    candidate = Path(raw_path).expanduser().resolve()
    allowed_roots = (
        Path.cwd().resolve(),
        Path.home().resolve(),
        Path(tempfile.gettempdir()).resolve(),
        repo_path.resolve(),
    )
    if not any(candidate == root or candidate.is_relative_to(root) for root in allowed_roots):
        raise GitCortexError(
            f"Path {raw_path!r} escapes allowed local roots", exit_code=EXIT_GATE0_BLOCK
        )
    if not candidate.is_file():
        raise FileNotFoundError(f"File not found: {raw_path}")
    return candidate


def _resolve_writable_file(raw_path: str, repo_path: Path) -> Path:
    raw_obj = Path(raw_path).expanduser()
    candidate = raw_obj.resolve() if raw_obj.is_absolute() else (Path.cwd() / raw_obj).resolve()
    allowed_roots = (
        repo_path.resolve(),
        Path.cwd().resolve(),
        Path(tempfile.gettempdir()).resolve(),
    )
    if not any(candidate == root or candidate.is_relative_to(root) for root in allowed_roots):
        raise GitCortexError(
            f"Output path {raw_path!r} escapes allowed local roots",
            exit_code=EXIT_GATE0_BLOCK,
        )
    if ".git" in candidate.parts:
        raise GitCortexError(
            f"Output path {raw_path!r} cannot target .git internals",
            exit_code=EXIT_GATE0_BLOCK,
        )
    return candidate


def _format_human(data: dict[str, Any], max_chars: int) -> str:
    lines: list[str] = []
    for key, value in data.items():
        if isinstance(value, (dict, list)):
            rendered = json.dumps(value, ensure_ascii=False)
        else:
            rendered = str(value)
        lines.append(f"{key}: {rendered}")
    text = "\n".join(lines)
    if len(text) <= max_chars:
        return text
    suffix = "\n... [TRUNCATED]"
    if max_chars <= len(suffix):
        return text[: max(0, max_chars)]
    return text[: max_chars - len(suffix)] + suffix


def format_output(
    data: dict[str, Any],
    *,
    as_json: bool = True,
    fmt: str | None = None,
    max_chars: int = MAX_OUTPUT_CHARS,
) -> str:
    """Format CLI response dict as bounded JSON, Markdown, or Triad format (<= max_chars)."""
    if fmt is not None:
        norm = fmt.strip().lower()
        if norm == "markdown":
            return _format_human(data, max_chars=max_chars)
        from git_cortex.triad_codec import format_triad_output  # noqa: PLC0415

        return format_triad_output(data, fmt=norm, max_chars=max_chars)
    if as_json:
        from git_cortex.mcp_server import bound_json_payload  # noqa: PLC0415

        return bound_json_payload(data, max_chars=max_chars)
    return _format_human(data, max_chars=max_chars)


def _build_tunnel_subparser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p_tunnel = sub.add_parser("tunnel", help="Link tunnel notes or run hybrid PPR walk.")
    _add_common_flags(p_tunnel)
    tsub = p_tunnel.add_subparsers(dest="tunnel_action")

    p_link = tsub.add_parser("link", help="Append single-line tunnel note between two SHAs.")
    _add_common_flags(p_link)
    p_link.add_argument("src_sha", help="Source Git object SHA.")
    p_link.add_argument("dst_sha", help="Destination Git object SHA.")
    p_link.add_argument("--hall", required=True, help="HallType value.")
    p_link.add_argument("--boundary", required=True, help="Boundary object label.")
    p_link.add_argument("--weight", type=float, default=0.85, help="Initial edge weight.")
    p_link.add_argument("--dir", dest="direction", choices=["bi", "uni"], default="bi")
    p_link.add_argument(
        "--tier",
        dest="epistemic_tier",
        choices=["verified", "inferred", "tombstone"],
        default="verified",
    )
    p_link.add_argument("--worker-id", default=None, help="Optional worker shard id.")

    p_walk = tsub.add_parser("walk", help="Run hybrid BM25 + bilingual anchor + 2-hop PPR walk.")
    _add_common_flags(p_walk)
    p_walk.add_argument("query", nargs="?", default="", help="Search query or seed text.")
    p_walk.add_argument("--seed", default=None, help="Optional seed object SHA.")
    p_walk.add_argument("--wing", default=None, help="Optional wing filter.")
    p_walk.add_argument("--hall", default=None, help="Optional hall filter.")
    p_walk.add_argument("--hops", type=int, default=2, help="PPR hop depth.")
    p_walk.add_argument("--top-k", type=int, default=10, help="Maximum hits.")
    p_walk.add_argument(
        "--include-historical", action="store_true", help="Include superseded triples."
    )
    p_walk.add_argument("--as-of", default=None, help="ISO timestamp filter for KG/memory.")
    p_walk.add_argument(
        "--question-date", default=None, help="Reference ISO timestamp for relative dates."
    )
    p_walk.add_argument(
        "--profile",
        choices=["agudeza", "via_negativa", "anti_consensus"],
        default=None,
    )


def _build_brainstorm_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p_brain = sub.add_parser("brainstorm", help="Run DMN, Llull, PO graft, octopus, or ECN gate.")
    _add_common_flags(p_brain)
    p_brain.add_argument("--mode", required=True, choices=["dmn", "llull", "po", "octopus", "ecn"])
    p_brain.add_argument("--seed", default=None, help="Seed SHA for DMN wandering.")
    p_brain.add_argument(
        "--wings", default="science,creativity", help="Comma-separated wings for Llull."
    )
    p_brain.add_argument(
        "--profile",
        choices=["agudeza", "via_negativa", "anti_consensus"],
        default=None,
    )
    p_brain.add_argument("--hops", type=int, default=2)
    p_brain.add_argument("--top-k", type=int, default=8)
    p_brain.add_argument("--target", default=None, help="Target commit SHA for PO graft.")
    p_brain.add_argument("--parents", default="", help="Comma-separated parent commit SHAs.")
    p_brain.add_argument(
        "--promote-graft", default=None, help="Graft commit OID to promote after Pearl do(X)."
    )
    p_brain.add_argument("--wing", default="creativity", help="Target wing for octopus/promotion.")
    p_brain.add_argument("--synthesis", default="", help="Synthesis markdown for octopus mode.")
    p_brain.add_argument("--file", default=None, help="JSON file containing idea_payload or scm.")
    p_brain.add_argument("--idea-json", default=None, help="Inline JSON for ECN idea_payload.")
    p_brain.add_argument("--scm-json", default=None, help="Inline JSON list for SCM causal nodes.")
    p_brain.add_argument("--title", default="", help="Idea title for ECN mode.")
    p_brain.add_argument("--problem", default="", help="Problem statement for ECN mode.")
    p_brain.add_argument("--ifr", default="", help="Ideal final result for ECN mode.")
    p_brain.add_argument("--harm-threshold", type=float, default=0.25)


def _build_creativity_subparsers(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    _build_brainstorm_parser(sub)

    p_attr = sub.add_parser("attractor", help="Manage Feynman 12-Problems standing attractors.")
    _add_common_flags(p_attr)
    asub = p_attr.add_subparsers(dest="attractor_action")
    p_alist = asub.add_parser("list", help="List pinned attractors.")
    _add_common_flags(p_alist)
    p_apin = asub.add_parser("pin", help="Pin a standing attractor.")
    _add_common_flags(p_apin)
    p_apin.add_argument("--id", required=True, dest="attractor_id")
    p_apin.add_argument("--title", required=True)
    p_apin.add_argument("--query", required=True, dest="query_text")
    p_apin.add_argument("--wing-hint", default="")
    p_apin.add_argument("--priority", type=int, default=1)
    p_ascore = asub.add_parser("score", help="Score drawer text against pinned attractors.")
    _add_common_flags(p_ascore)
    p_ascore.add_argument("--text", required=True)
    p_ascore.add_argument("--sha", default="probe")
    p_ascore.add_argument("--top-k", type=int, default=3)

    p_log = sub.add_parser("logbook", help="Captain's Logbook and Quintus-Locus celestial fix.")
    _add_common_flags(p_log)
    lsub = p_log.add_subparsers(dest="logbook_action")
    p_lapp = lsub.add_parser("append", help="Append a Captain's Logbook entry.")
    _add_common_flags(p_lapp)
    p_lapp.add_argument("--epoch", default="epoch-001")
    p_lapp.add_argument("--locus", type=int, default=1)
    p_lapp.add_argument("--drift-hops", type=int, default=0)
    p_lapp.add_argument("--reserve-pct", type=float, default=100.0)
    p_lapp.add_argument("--summary", default="")
    p_lapp.add_argument("--wing-tip", default="")
    p_lapp.add_argument("--quintus-verified", action="store_true")
    p_lquin = lsub.add_parser("quintus", help="Execute Quintus-Locus celestial fix.")
    _add_common_flags(p_lquin)
    p_lquin.add_argument("--epoch", default="epoch-001")

    p_wund = sub.add_parser("wunderkammer", help="Kuhn anomaly vault and paradigm-shift radar.")
    _add_common_flags(p_wund)
    wsub = p_wund.add_subparsers(dest="wunderkammer_action")
    p_wstat = wsub.add_parser("status", help="Inspect Wunderkammer crisis status.")
    _add_common_flags(p_wstat)
    p_wstat.add_argument("--theta", type=float, default=1.50)
    p_wstat.add_argument("--min-open", type=int, default=3)
    p_wadd = wsub.add_parser("add", help="Record an anomaly in refs/wunderkammer.")
    _add_common_flags(p_wadd)
    p_wadd.add_argument("--wing", default="science")
    p_wadd.add_argument("--paradigm", default="P1")
    p_wadd.add_argument("--weight", type=float, default=0.5)
    p_wadd.add_argument("--summary", required=True)
    p_wadd.add_argument("--status", default="open")
    p_wadd.add_argument("--sha", default=None)


def _build_capsule_subparser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p_cap = sub.add_parser("capsule", help="Loopback gateway & offline P.0-P.15 synthesizer.")
    _add_common_flags(p_cap)
    csub = p_cap.add_subparsers(dest="capsule_action")
    p_chealth = csub.add_parser("health", help="Probe 127.0.0.1:8748 loopback gateway.")
    _add_common_flags(p_chealth)
    p_chealth.add_argument("--base-url", default="http://127.0.0.1:8748")

    p_csynth = csub.add_parser("synthesize", help="Synthesize a P.0-P.15 Diamond dossier.")
    _add_common_flags(p_csynth)
    p_csynth.add_argument("--id", default="CORTEX-IDEA-001", dest="idea_id")
    p_csynth.add_argument("--title", required=True)
    p_csynth.add_argument("--domain", default="research")
    p_csynth.add_argument("--problem", required=True)
    p_csynth.add_argument("--ifr", default="")
    p_csynth.add_argument("--novelty", type=float, default=0.85)
    p_csynth.add_argument("--feasibility", type=float, default=0.85)
    p_csynth.add_argument("--benefit", type=float, default=10000.0)
    p_csynth.add_argument("--cost", type=float, default=500.0)
    p_csynth.add_argument("--hours", type=float, default=24.0)
    p_csynth.add_argument("--no-offline-fallback", action="store_true")
    p_csynth.add_argument("--base-url", default="http://127.0.0.1:8748")

    p_cbatch = csub.add_parser("batch", help="Synthesize a batch of ideas from a JSON file.")
    _add_common_flags(p_cbatch)
    p_cbatch.add_argument("--file", required=True)
    p_cbatch.add_argument("--batch-id", default="CORTEX-BATCH-001")
    p_cbatch.add_argument("--no-offline-fallback", action="store_true")
    p_cbatch.add_argument("--base-url", default="http://127.0.0.1:8748")

    p_ccodex = csub.add_parser("codex", help="Search Codex entries via loopback gateway.")
    _add_common_flags(p_ccodex)
    p_ccodex.add_argument("--query", required=True)
    p_ccodex.add_argument("--kind", default=None)
    p_ccodex.add_argument("--limit", type=int, default=20)
    p_ccodex.add_argument("--base-url", default="http://127.0.0.1:8748")


def _build_capsule_and_ops_subparsers(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    _build_capsule_subparser(sub)

    p_op = sub.add_parser("operad", help="Export, verify, or import .bwiop.json capsules.")
    _add_common_flags(p_op)
    osub = p_op.add_subparsers(dest="operad_action")
    p_oexp = osub.add_parser("export", help="Export a wing to a sealed .bwiop.json capsule.")
    _add_common_flags(p_oexp)
    p_oexp.add_argument("--wing", required=True)
    p_oexp.add_argument("--out", default=None, help="Optional output .bwiop.json file path.")
    p_oexp.add_argument("--max-taint", choices=["T0", "T1", "T2", "T3"], default="T2")
    p_oexp.add_argument("--secret", default=None)

    p_over = osub.add_parser("verify", help="Verify an exported .bwiop.json capsule.")
    _add_common_flags(p_over)
    p_over.add_argument("--file", required=True)
    p_over.add_argument("--secret", default=None)

    p_oimp = osub.add_parser(
        "import", help="Import a verified .bwiop.json capsule into refs/wings/federated."
    )
    _add_common_flags(p_oimp)
    p_oimp.add_argument("--file", required=True)
    p_oimp.add_argument("--secret", default=None)

    p_sleep = sub.add_parser("sleep", help="Run flock-locked NREM/REM sleep consolidation.")
    _add_common_flags(p_sleep)
    p_sleep.add_argument("--no-rehearse-due", action="store_true")
    p_sleep.add_argument("--unverified-ttl-days", type=int, default=7)
    p_sleep.add_argument("--apoptosis-days", type=int, default=14)
    p_sleep.add_argument("--evaporation-rho", type=float, default=0.15)
    p_sleep.add_argument("--no-rebuild-cache", action="store_true")

    p_status = sub.add_parser("status", help="Show focus slots, ZPD queue, and object counts.")
    _add_common_flags(p_status)
    p_status.add_argument("--due-limit", type=int, default=10)

    p_mve = sub.add_parser("mve", help="Run automated MVE-1..MVE-4 falsification suite.")
    _add_common_flags(p_mve)
    p_mve.add_argument(
        "--suite", choices=["all", "MVE-1", "MVE-2", "MVE-3", "MVE-4"], default="all"
    )
    p_mve.add_argument("--evolve-zpd", action="store_true")
    p_mve.add_argument("--work-dir", default=None)

    p_mcp = sub.add_parser("mcp", help="Run Stdio JSON-RPC 2.0 MCP server.")
    _add_common_flags(p_mcp)
    _build_v03_subparsers(sub)


def _build_kg_subparser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p_kg = sub.add_parser("kg", help="Manage bitemporal Knowledge Graph entities and triples.")
    _add_common_flags(p_kg)
    ksub = p_kg.add_subparsers(dest="kg_action")

    p_kadd = ksub.add_parser("add", help="Insert a bitemporal KG triple.")
    _add_common_flags(p_kadd)
    p_kadd.add_argument("--subject", required=True)
    p_kadd.add_argument("--predicate", required=True)
    p_kadd.add_argument("--object", dest="obj", required=True)
    p_kadd.add_argument("--valid-from", default=None)
    p_kadd.add_argument("--valid-to", default=None)
    p_kadd.add_argument("--confidence", type=float, default=1.0)
    p_kadd.add_argument("--source-file", default="")
    p_kadd.add_argument("--source-drawer-id", default="")
    p_kadd.add_argument("--triple-id", default=None)

    p_kent = ksub.add_parser("add-entity", help="Upsert a KG entity node.")
    _add_common_flags(p_kent)
    p_kent.add_argument("name", nargs="?", default=None)
    p_kent.add_argument("--name", dest="name_flag", default=None)
    p_kent.add_argument("--type", dest="entity_type", default="entity")
    p_kent.add_argument("--properties", default=None)

    p_kq = ksub.add_parser("query", help="Query KG triples for an entity.")
    _add_common_flags(p_kq)
    p_kq.add_argument("entity", nargs="?", default=None)
    p_kq.add_argument("--entity", dest="entity_flag", default=None)
    p_kq.add_argument("--as-of", default=None)
    p_kq.add_argument("--predicate", default=None)
    p_kq.add_argument("--direction", choices=["both", "out", "in"], default="both")
    p_kq.add_argument("--include-invalidated", action="store_true")

    p_kt = ksub.add_parser("timeline", help="Show chronological KG timeline.")
    _add_common_flags(p_kt)
    p_kt.add_argument("entity", nargs="?", default=None)
    p_kt.add_argument("--entity", dest="entity_flag", default=None)
    p_kt.add_argument("--predicate", default=None)
    p_kt.add_argument("--limit", type=int, default=100)

    p_ki = ksub.add_parser("invalidate", help="Invalidate an active KG triple.")
    _add_common_flags(p_ki)
    p_ki.add_argument("--subject", default="")
    p_ki.add_argument("--predicate", default="")
    p_ki.add_argument("--object", dest="obj", default="")
    p_ki.add_argument("--triple-id", default=None)
    p_ki.add_argument("--valid-to", default=None)


def _build_drawer_subparser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p_dr = sub.add_parser("drawer", help="Get, list, update, delete, or deduplicate drawers.")
    _add_common_flags(p_dr)
    dsub = p_dr.add_subparsers(dest="drawer_action")

    for act_name, help_msg in (
        ("get", "Fetch verbatim drawer content by drawer ID or SHA."),
        ("delete", "Non-destructively tombstone a drawer without mutating commits."),
    ):
        p_act = dsub.add_parser(act_name, help=help_msg)
        _add_common_flags(p_act)
        p_act.add_argument("target", nargs="?", default=None)
        p_act.add_argument("--id", dest="drawer_id", default=None)
        p_act.add_argument("--sha", default=None)

    p_dlist = dsub.add_parser("list", help="List drawers from read-only cache.")
    _add_common_flags(p_dlist)
    p_dlist.add_argument("--wing", default=None)
    p_dlist.add_argument("--room", default=None)
    p_dlist.add_argument("--hall", default=None)
    p_dlist.add_argument("--limit", type=int, default=50)
    p_dlist.add_argument("--include-historical", action="store_true")

    p_dup = dsub.add_parser("update", help="Append new drawer version and supersede prior SHA.")
    _add_common_flags(p_dup)
    p_dup.add_argument("target", nargs="?", default=None)
    p_dup.add_argument("--id", dest="drawer_id", default=None)
    p_dup.add_argument("--sha", default=None)
    p_dup.add_argument("--content", default=None)
    p_dup.add_argument("--file", default=None)
    p_dup.add_argument("--stdin", action="store_true")
    p_dup.add_argument("--wing", default=None)
    p_dup.add_argument("--room", default=None)
    p_dup.add_argument("--hall", default=None)
    p_dup.add_argument("--aaak", dest="aaak_cue", default=None)
    p_dup.add_argument("--why", dest="why_link", default=None)

    p_ddedup = dsub.add_parser("dedup", help="Detect and tombstone duplicate drawers.")
    _add_common_flags(p_ddedup)
    p_ddedup.add_argument("--wing", default=None)
    p_ddedup.add_argument("--threshold", type=float, default=0.95)
    p_ddedup.add_argument("--dry-run", action="store_true")


def _build_v03_subparsers(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    _build_kg_subparser(sub)
    _build_drawer_subparser(sub)

    p_di = sub.add_parser("diary", help="Write or read Gate-0-checked agent diaries.")
    _add_common_flags(p_di)
    disub = p_di.add_subparsers(dest="diary_action")
    p_dw = disub.add_parser("write", help="Write an agent diary entry.")
    _add_common_flags(p_dw)
    p_dw.add_argument("--agent", default="agent")
    p_dw.add_argument("--content", default=None)
    p_dw.add_argument("--file", default=None)
    p_dw.add_argument("--stdin", action="store_true")
    p_dw.add_argument("--wing", default=None)
    p_dw.add_argument("--room", default=None)
    p_dw.add_argument("--hall", default="mnemonic_index")
    p_dr_read = disub.add_parser("read", help="Read agent diary entries.")
    _add_common_flags(p_dr_read)
    p_dr_read.add_argument("--agent", default=None)
    p_dr_read.add_argument("--limit", type=int, default=20)
    p_dr_read.add_argument("--since", default=None)

    p_wk = sub.add_parser("wake-up", help="Emit compact L0 identity + L1 essential memory brief.")
    _add_common_flags(p_wk)
    p_wk.add_argument("--wing", default=None)
    p_wk.add_argument("--room", default=None)
    p_wk.add_argument("--limit", type=int, default=8)
    p_wk.add_argument("--max-chars", type=int, default=1200)

    p_mig = sub.add_parser(
        "migrate", help="Migrate external memory stores (MemPalace) or upgrade vault to Git 3.0+."
    )
    _add_common_flags(p_mig)
    p_mig.add_argument(
        "--to-git3",
        dest="to_git3",
        default=None,
        help="Destination path for lossless SHA-256 + reftable Git 3.0+ vault migration.",
    )
    p_mig.add_argument(
        "--object-format",
        dest="object_format",
        choices=["sha256", "sha1"],
        default="sha256",
        help="Target Git object format for --to-git3 migration (default: sha256).",
    )
    p_mig.add_argument(
        "--bare",
        action="store_true",
        help="Initialize --to-git3 destination as a bare repository.",
    )
    p_mig.add_argument(
        "--reftable-in-place",
        action="store_true",
        help="Migrate ref storage in-place from files to reftable via git refs migrate.",
    )
    p_mig.add_argument("--dry-run", action="store_true")
    msub = p_mig.add_subparsers(dest="migrate_target")
    p_mp = msub.add_parser("mempalace", help="Migrate ~/.mempalace strictly ?mode=ro via keyset.")
    _add_common_flags(p_mp)
    p_mp.add_argument("--source", default="~/.mempalace")
    p_mp.add_argument("--pii-policy", choices=["redact", "quarantine_t3"], default="redact")
    p_mp.add_argument("--dry-run", action="store_true")
    p_mp.add_argument("--batch-size", type=int, default=1000)
    p_mp.add_argument("--max-rows", type=int, default=None)

    p_mine = sub.add_parser("mine", help="Mine 8 conversation formats or .gitignore codebases.")
    _add_common_flags(p_mine)
    p_mine.add_argument("paths", nargs="+")
    p_mine.add_argument("--preset", choices=["general", "coding", "research"], default="coding")
    p_mine.add_argument("--state-db", default=None)
    p_mine.add_argument("--dry-run", action="store_true")
    p_mine.add_argument("--wing", default=None)
    p_mine.add_argument("--room", default=None)
    p_mine.add_argument("--hall", default=None)
    p_mine.add_argument("--pii-policy", choices=["redact", "quarantine_t3"], default="redact")


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level ArgumentParser for all 20 git-cortex subcommands."""
    parser = argparse.ArgumentParser(
        prog="git-cortex",
        description=(
            "Git-Cortex: zero-daemon cognitive memory, attention routing, "
            "and synthesis engine over Git plumbing."
        ),
    )
    parser.add_argument("--repo", default=".", help="Repository path (default: current directory).")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    parser.add_argument(
        "--format",
        choices=["markdown", "json", "quipu", "qloom", "syntex"],
        default=argparse.SUPPRESS,
        help="Output wire format (markdown|json default; opt-in quipu|qloom|syntex).",
    )

    sub = parser.add_subparsers(dest="command")

    p_init = sub.add_parser("init", help="Initialize a git-cortex repository.")
    _add_common_flags(p_init)
    p_init.add_argument(
        "--path", default=None, help="Target directory for git-cortex initialization."
    )
    p_init.add_argument("--bare", action="store_true", help="Initialize as a bare repository.")
    p_init.add_argument("--reftable", action=argparse.BooleanOptionalAction, default=True)
    p_init.add_argument(
        "--object-format",
        dest="object_format",
        choices=["auto", "sha1", "sha256"],
        default="auto",
        help="Git object hash format: auto (Git default), sha1, or sha256 (Git 3.0 default).",
    )
    p_init.add_argument(
        "--preset",
        choices=["general", "coding", "research", "strict"],
        default=None,
        help="Wing/taxonomy preset (general|coding|research=dynamic wings, strict=strict wings).",
    )
    p_init.add_argument(
        "--wing-mode",
        choices=["dynamic", "strict_vsm"],
        default=None,
        help="Optional explicit wing validation mode override.",
    )
    p_init.add_argument(
        "--seed-workspace",
        default=None,
        help="Optional knowledge root path to import initial wings/tunnels.",
    )

    p_rem = sub.add_parser(
        "remember", help="Commit a verbatim drawer with Gate-0 and attractor scoring."
    )
    _add_common_flags(p_rem)
    p_rem.add_argument("--wing", default="coding")
    p_rem.add_argument("--room", default="general")
    p_rem.add_argument("--hall", default="evidentiary")
    p_rem.add_argument("--id", dest="drawer_id", default=None)
    p_rem.add_argument("--file", default=None, help="Read drawer content from UTF-8 file.")
    p_rem.add_argument("--content", default=None, help="Inline drawer content.")
    p_rem.add_argument("--stdin", action="store_true", help="Read drawer content from stdin.")
    p_rem.add_argument("--aaak", dest="aaak_cue", default="")
    p_rem.add_argument("--why", dest="why_link", default="")
    p_rem.add_argument("--transfer", dest="transfer_question", default="")
    p_rem.add_argument("--source-path", default="", help="Optional source file path for staleness.")
    p_rem.add_argument("--source-blob-sha", default="", help="Optional Git blob SHA at capture.")
    p_rem.add_argument("--route-id", default=None)
    p_rem.add_argument("--trailer", action="append", default=[], help="KEY=VALUE git trailer.")
    p_rem.add_argument("--require-tinbergen", action="store_true")
    p_rem.add_argument("--synthesize", action="store_true")

    p_sw = sub.add_parser("switch", help="Switch Cowan 4+-1 focus slot without working-tree churn.")
    _add_common_flags(p_sw)
    p_sw.add_argument("--slot", required=True, type=int, help="Target focus slot (1..4).")
    p_sw.add_argument("--wing", default=None)
    p_sw.add_argument("--room", default=None)
    p_sw.add_argument("--force-evict", action="store_true")

    _build_tunnel_subparser(sub)
    _build_creativity_subparsers(sub)
    _build_capsule_and_ops_subparsers(sub)
    return parser


def _parse_trailers(raw_list: list[str]) -> dict[str, str]:
    trailers: dict[str, str] = {}
    for item in raw_list:
        if "=" not in item:
            raise GitCortexError(
                f"Invalid --trailer {item!r}; expected KEY=VALUE", exit_code=EXIT_INVALID_ARGS
            )
        key, value = item.split("=", 1)
        trailers[key.strip()] = value.strip()
    return trailers


def _parse_json_arg(raw: str | None, file_path: str | None, repo_path: Path) -> Any:
    if raw:
        return json.loads(raw)
    if file_path:
        resolved = _resolve_readable_file(file_path, repo_path)
        return json.loads(resolved.read_text(encoding="utf-8"))
    return None


def _dispatch_init(args: argparse.Namespace, repo_path: Path) -> tuple[str, dict[str, Any]]:
    seed = args.seed_workspace
    return "cortex_init", {
        "path": args.path or str(repo_path),
        "bare": bool(args.bare),
        "use_reftable": bool(args.reftable),
        "object_format": str(getattr(args, "object_format", "auto") or "auto"),
        "preset": args.preset,
        "wing_mode": args.wing_mode,
        "seed_workspace_path": seed,
    }


def _read_text_input(
    content: str | None, file_path: str | None, use_stdin: bool, repo_path: Path
) -> str:
    resolved = content
    if resolved is None and file_path:
        resolved = _resolve_readable_file(file_path, repo_path).read_text(encoding="utf-8")
    elif resolved is None and use_stdin:
        resolved = sys.stdin.read()
    if not resolved:
        raise GitCortexError(
            "One of --content, --file, or --stdin with non-empty content is required",
            exit_code=EXIT_INVALID_ARGS,
        )
    return resolved


def _dispatch_remember(args: argparse.Namespace, repo_path: Path) -> tuple[str, dict[str, Any]]:
    content = _read_text_input(args.content, args.file, bool(args.stdin), repo_path)
    return "cortex_remember", {
        "wing": args.wing,
        "room": args.room,
        "hall": args.hall,
        "content": content,
        "drawer_id": args.drawer_id,
        "aaak_cue": args.aaak_cue,
        "why_link": args.why_link,
        "transfer_question": args.transfer_question,
        "source_path": args.source_path,
        "source_blob_sha": args.source_blob_sha,
        "trailers": _parse_trailers(args.trailer),
        "route_id": args.route_id,
        "require_tinbergen": bool(args.require_tinbergen),
        "synthesize": bool(args.synthesize),
    }


def _dispatch_switch(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    return "cortex_switch", {
        "slot": int(args.slot),
        "wing": args.wing,
        "room": args.room,
        "force_evict": bool(args.force_evict),
    }


def _dispatch_tunnel(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    tact = getattr(args, "tunnel_action", None)
    if tact == "link":
        return "cortex_tunnel", {
            "action": "link",
            "src_sha": args.src_sha,
            "dst_sha": args.dst_sha,
            "hall": args.hall,
            "boundary_object": args.boundary,
            "weight": float(args.weight),
            "direction": args.direction,
            "epistemic_tier": args.epistemic_tier,
            "worker_id": args.worker_id,
        }
    if tact == "walk":
        return "cortex_tunnel", {
            "action": "walk",
            "query": args.query,
            "seed_sha": args.seed,
            "wing": args.wing,
            "hall": args.hall,
            "hops": int(args.hops),
            "top_k": int(args.top_k),
            "include_historical": bool(args.include_historical),
            "as_of": args.as_of,
            "question_date": args.question_date,
            "sae_profile": args.profile,
        }
    raise GitCortexError("Specify tunnel subcommand: link or walk", exit_code=EXIT_INVALID_ARGS)


def _dispatch_brainstorm(args: argparse.Namespace, repo_path: Path) -> tuple[str, dict[str, Any]]:
    wings = [w.strip() for w in str(args.wings).split(",") if w.strip()]
    parents = [p.strip() for p in str(args.parents).split(",") if p.strip()]
    scm_nodes = _parse_json_arg(args.scm_json, None, repo_path)
    idea_payload = _parse_json_arg(args.idea_json, args.file, repo_path)
    if idea_payload is None and (args.title or args.problem):
        idea_payload = {
            "id": "CORTEX-ECN-001",
            "title": args.title or "Brainstorm Synthesis",
            "domain": args.wing,
            "problem": args.problem or args.title,
            "ifr": args.ifr or args.problem or "Zero-churn synthesis",
        }
    if isinstance(idea_payload, list) and scm_nodes is None:
        scm_nodes = idea_payload
        idea_payload = None
    return "cortex_brainstorm", {
        "mode": args.mode,
        "seed_sha": args.seed,
        "wings": wings,
        "sae_profile": args.profile,
        "hops": int(args.hops),
        "top_k": int(args.top_k),
        "target_commit": args.target,
        "parent_commits": parents,
        "promote_graft": args.promote_graft,
        "wing": args.wing,
        "synthesis_markdown": args.synthesis,
        "scm_nodes": scm_nodes,
        "idea_payload": idea_payload,
        "harm_threshold": float(args.harm_threshold),
    }


def _dispatch_attractor(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    aact = getattr(args, "attractor_action", None) or "list"
    if aact == "list":
        return "cortex_attractor", {"action": "list"}
    if aact == "pin":
        return "cortex_attractor", {
            "action": "pin",
            "attractor_id": args.attractor_id,
            "title": args.title,
            "query_text": args.query_text,
            "wing_hint": args.wing_hint,
            "priority": int(args.priority),
        }
    return "cortex_attractor", {
        "action": "score",
        "drawer_text": args.text,
        "drawer_sha": args.sha,
        "top_k": int(args.top_k),
    }


def _dispatch_logbook(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    lact = getattr(args, "logbook_action", None) or "append"
    if lact == "quintus":
        return "cortex_logbook", {"action": "quintus", "epoch_id": args.epoch}
    return "cortex_logbook", {
        "action": "append",
        "epoch_id": args.epoch,
        "locus_index": int(args.locus),
        "drift_hops": int(args.drift_hops),
        "token_reserve_pct": float(args.reserve_pct),
        "summary": args.summary,
        "wing_tip_sha": args.wing_tip,
        "quintus_verified": bool(args.quintus_verified),
    }


def _dispatch_wunderkammer(
    args: argparse.Namespace, _repo_path: Path
) -> tuple[str, dict[str, Any]]:
    wact = getattr(args, "wunderkammer_action", None) or "status"
    if wact == "status":
        return "cortex_wunderkammer", {
            "action": "status",
            "theta_shift": float(args.theta),
            "min_open": int(args.min_open),
        }
    return "cortex_wunderkammer", {
        "action": "add",
        "sha": args.sha,
        "paradigm": args.paradigm,
        "weight": float(args.weight),
        "status": args.status,
        "domain": args.wing,
        "summary": args.summary,
    }


def _dispatch_capsule(args: argparse.Namespace, repo_path: Path) -> tuple[str, dict[str, Any]]:
    cact = getattr(args, "capsule_action", None) or "health"
    if cact == "health":
        return "cortex_capsule_synthesize", {"action": "health", "base_url": args.base_url}
    if cact == "synthesize":
        return "cortex_capsule_synthesize", {
            "action": "synthesize",
            "base_url": args.base_url,
            "offline_fallback": not bool(args.no_offline_fallback),
            "idea": {
                "id": args.idea_id,
                "title": args.title,
                "domain": args.domain,
                "problem": args.problem,
                "ifr": args.ifr or args.problem,
                "novelty": float(args.novelty),
                "feasibility": float(args.feasibility),
                "benefit_usd": float(args.benefit),
                "cost_usd": float(args.cost),
                "hours": float(args.hours),
            },
        }
    if cact == "batch":
        raw_batch = _parse_json_arg(None, args.file, repo_path)
        if not isinstance(raw_batch, list):
            raise GitCortexError(
                "Batch file must contain a JSON list of idea dicts", exit_code=EXIT_INVALID_ARGS
            )
        return "cortex_capsule_synthesize", {
            "action": "synthesize_batch",
            "base_url": args.base_url,
            "batch_id": args.batch_id,
            "ideas": raw_batch,
            "offline_fallback": not bool(args.no_offline_fallback),
        }
    return "cortex_capsule_synthesize", {
        "action": "codex_search",
        "base_url": args.base_url,
        "query": args.query,
        "kind": args.kind,
        "limit": int(args.limit),
    }


def _dispatch_operad(args: argparse.Namespace, repo_path: Path) -> tuple[str, dict[str, Any]]:
    oact = getattr(args, "operad_action", None)
    if oact == "export":
        return "cortex_operad", {
            "action": "export",
            "wing": args.wing,
            "max_taint": args.max_taint,
            "secret": args.secret,
        }
    if oact in ("verify", "import"):
        capsule = _parse_json_arg(None, args.file, repo_path)
        if not isinstance(capsule, dict):
            raise GitCortexError(
                "Capsule file must contain a JSON object", exit_code=EXIT_INVALID_ARGS
            )
        return "cortex_operad", {
            "action": oact,
            "capsule": capsule,
            "secret": args.secret,
        }
    raise GitCortexError(
        "Specify operad subcommand: export, verify, or import", exit_code=EXIT_INVALID_ARGS
    )


def _dispatch_sleep(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    return "cortex_sleep", {
        "rehearse_due": not bool(args.no_rehearse_due),
        "unverified_ttl_days": int(args.unverified_ttl_days),
        "apoptosis_days": int(args.apoptosis_days),
        "evaporation_rho": float(args.evaporation_rho),
        "rebuild_cache": not bool(args.no_rebuild_cache),
    }


def _dispatch_status(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    return "cortex_status", {"due_limit": int(args.due_limit)}


def _dispatch_mve(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    return "cortex_mve", {
        "suite": args.suite,
        "evolve_zpd": bool(args.evolve_zpd),
        "work_dir": args.work_dir,
    }


def _dispatch_kg(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    kact = getattr(args, "kg_action", None)
    if kact == "add":
        return "cortex_kg", {
            "action": "add",
            "subject": args.subject,
            "predicate": args.predicate,
            "object": args.obj,
            "valid_from": args.valid_from,
            "valid_to": args.valid_to,
            "confidence": float(args.confidence),
            "source_file": args.source_file,
            "source_drawer_id": args.source_drawer_id,
            "triple_id": args.triple_id,
        }
    if kact == "add-entity":
        props = json.loads(args.properties) if args.properties else None
        return "cortex_kg", {
            "action": "add_entity",
            "entity_name": args.name or args.name_flag or "",
            "entity_type": args.entity_type,
            "properties": props,
        }
    if kact == "query":
        return "cortex_kg", {
            "action": "query",
            "entity_name": args.entity or args.entity_flag or "",
            "as_of": args.as_of,
            "predicate": args.predicate,
            "direction": args.direction,
            "include_invalidated": bool(args.include_invalidated),
        }
    if kact == "timeline":
        return "cortex_kg", {
            "action": "timeline",
            "entity_name": args.entity or args.entity_flag or "",
            "predicate": args.predicate,
            "limit": int(args.limit),
        }
    if kact == "invalidate":
        return "cortex_kg", {
            "action": "invalidate",
            "subject": args.subject,
            "predicate": args.predicate,
            "object": args.obj,
            "triple_id": args.triple_id,
            "valid_to": args.valid_to,
        }
    raise GitCortexError(
        "Specify kg subcommand: add, add-entity, query, timeline, or invalidate",
        exit_code=EXIT_INVALID_ARGS,
    )


def _dispatch_diary(args: argparse.Namespace, repo_path: Path) -> tuple[str, dict[str, Any]]:
    dact = getattr(args, "diary_action", None) or "read"
    if dact == "write":
        content = _read_text_input(args.content, args.file, bool(args.stdin), repo_path)
        return "cortex_diary", {
            "action": "write",
            "agent": args.agent,
            "content": content,
            "wing": args.wing,
            "room": args.room,
            "hall": args.hall,
        }
    return "cortex_diary", {
        "action": "read",
        "agent": args.agent,
        "limit": int(args.limit),
        "since": args.since,
    }


def _dispatch_drawer(args: argparse.Namespace, repo_path: Path) -> tuple[str, dict[str, Any]]:
    dact = getattr(args, "drawer_action", None)
    if dact == "get":
        ident = args.target or args.drawer_id or args.sha or ""
        return "cortex_drawer", {"action": "get", "drawer_id": ident, "sha": args.sha or ident}
    if dact == "list":
        return "cortex_drawer", {
            "action": "list",
            "wing": args.wing,
            "room": args.room,
            "hall": args.hall,
            "limit": int(args.limit),
            "include_historical": bool(args.include_historical),
        }
    if dact == "update":
        ident = args.target or args.drawer_id or args.sha or ""
        content = _read_text_input(args.content, args.file, bool(args.stdin), repo_path)
        return "cortex_drawer", {
            "action": "update",
            "drawer_id": ident,
            "sha": args.sha or ident,
            "content": content,
            "wing": args.wing,
            "room": args.room,
            "hall": args.hall,
            "aaak_cue": args.aaak_cue,
            "why_link": args.why_link,
        }
    if dact == "delete":
        ident = args.target or args.drawer_id or args.sha or ""
        return "cortex_drawer", {"action": "delete", "drawer_id": ident, "sha": args.sha or ident}
    if dact == "dedup":
        return "cortex_drawer", {
            "action": "dedup",
            "wing": args.wing,
            "threshold": float(args.threshold),
            "dry_run": bool(args.dry_run),
        }
    raise GitCortexError(
        "Specify drawer subcommand: get, list, update, delete, or dedup",
        exit_code=EXIT_INVALID_ARGS,
    )


def _dispatch_wake_up(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    return "cortex_wake_up", {
        "wing": args.wing,
        "room": args.room,
        "limit": int(args.limit),
        "max_chars": int(args.max_chars),
        "format": getattr(args, "format", "markdown"),
    }


def _dispatch_migrate(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    if getattr(args, "reftable_in_place", False):
        return "cortex_migrate", {
            "target": "reftable",
            "dry_run": bool(getattr(args, "dry_run", False)),
        }
    if getattr(args, "to_git3", None):
        return "cortex_migrate", {
            "target": "git3",
            "dst_path": str(args.to_git3),
            "object_format": str(getattr(args, "object_format", "sha256") or "sha256"),
            "bare": bool(getattr(args, "bare", False)),
        }
    target = getattr(args, "migrate_target", None)
    if target != "mempalace":
        raise GitCortexError(
            "Specify migrate target: mempalace, --reftable-in-place, or --to-git3 <dst>",
            exit_code=EXIT_INVALID_ARGS,
        )
    return "cortex_migrate", {
        "target": "mempalace",
        "source_dir": args.source,
        "pii_policy": args.pii_policy,
        "dry_run": bool(args.dry_run),
        "batch_size": int(args.batch_size),
        "max_rows": args.max_rows,
    }


def _dispatch_mine(args: argparse.Namespace, _repo_path: Path) -> tuple[str, dict[str, Any]]:
    return "cortex_mine", {
        "paths": list(args.paths),
        "preset": args.preset,
        "state_db": args.state_db,
        "dry_run": bool(args.dry_run),
        "wing": args.wing,
        "room": args.room,
        "hall": args.hall,
        "pii_policy": args.pii_policy,
    }


_DISPATCHERS: dict[str, Callable[[argparse.Namespace, Path], tuple[str, dict[str, Any]]]] = {
    "init": _dispatch_init,
    "remember": _dispatch_remember,
    "switch": _dispatch_switch,
    "tunnel": _dispatch_tunnel,
    "brainstorm": _dispatch_brainstorm,
    "attractor": _dispatch_attractor,
    "logbook": _dispatch_logbook,
    "wunderkammer": _dispatch_wunderkammer,
    "capsule": _dispatch_capsule,
    "operad": _dispatch_operad,
    "sleep": _dispatch_sleep,
    "status": _dispatch_status,
    "mve": _dispatch_mve,
    "kg": _dispatch_kg,
    "diary": _dispatch_diary,
    "drawer": _dispatch_drawer,
    "wake-up": _dispatch_wake_up,
    "migrate": _dispatch_migrate,
    "mine": _dispatch_mine,
}


def _dispatch_command(args: argparse.Namespace, repo_path: Path) -> tuple[str, dict[str, Any]]:
    cmd = str(args.command)
    handler = _DISPATCHERS.get(cmd)
    if handler is None:
        raise GitCortexError(f"Unknown command {cmd!r}", exit_code=EXIT_INVALID_ARGS)
    return handler(args, repo_path)


def _execute_cli_command(
    args: argparse.Namespace,
    repo_path: Path,
    as_json: bool,
    fmt: str | None = None,
) -> int:
    from git_cortex.mcp_server import call_tool  # noqa: PLC0415

    tool_name, tool_args = _dispatch_command(args, repo_path)
    out_target: Path | None = None
    if args.command == "operad" and getattr(args, "operad_action", None) == "export":
        out_file = getattr(args, "out", None)
        if out_file:
            out_target = _resolve_writable_file(str(out_file), repo_path)
    result = call_tool(tool_name, tool_args, repo_path=repo_path)
    if out_target is not None:
        out_target.parent.mkdir(parents=True, exist_ok=True)
        out_target.write_text(
            json.dumps(result["capsule"], indent=2, ensure_ascii=False), encoding="utf-8"
        )
    sys.stdout.write(
        format_output(result, as_json=as_json, fmt=fmt, max_chars=MAX_OUTPUT_CHARS - 1) + "\n"
    )
    if args.command == "mve" and not bool(result.get("ok", False)):
        return EXIT_MVE_FAIL
    if (
        args.command == "operad"
        and getattr(args, "operad_action", None) == "verify"
        and not bool(result.get("verified", False))
    ):
        return EXIT_FILTER_OR_CAUSAL_BLOCK
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """Entry point for the git-cortex CLI."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_INVALID_ARGS

    if not getattr(args, "command", None):
        parser.print_help()
        return EXIT_INVALID_ARGS

    repo_path = Path(str(getattr(args, "repo", "."))).expanduser()
    fmt = getattr(args, "format", None)
    as_json = bool(getattr(args, "json", False)) or fmt == "json"

    if args.command == "mcp":
        from git_cortex.mcp_server import serve_stdio  # noqa: PLC0415

        return serve_stdio(repo_path)

    try:
        return _execute_cli_command(args, repo_path, as_json, fmt=fmt)
    except GitCortexError as exc:
        err = {"ok": False, "error": str(exc), "exit_code": exc.exit_code}
        if as_json or fmt is not None:
            payload = format_output(err, as_json=as_json, fmt=fmt, max_chars=MAX_OUTPUT_CHARS - 1)
            sys.stdout.write(payload + "\n")
        else:
            sys.stderr.write(f"Error ({exc.exit_code}): {exc}\n")
        return exc.exit_code
    except GatewayClientError as exc:
        err = {"ok": False, "error": str(exc), "status": exc.status}
        if as_json or fmt is not None:
            payload = format_output(err, as_json=as_json, fmt=fmt, max_chars=MAX_OUTPUT_CHARS - 1)
            sys.stdout.write(payload + "\n")
        else:
            sys.stderr.write(f"Gateway error ({exc.status}): {exc}\n")
        return EXIT_FILTER_OR_CAUSAL_BLOCK
    except (
        ValueError,
        KeyError,
        FileNotFoundError,
        PermissionError,
        json.JSONDecodeError,
        subprocess.CalledProcessError,
        OSError,
    ) as exc:
        err = {"ok": False, "error": str(exc), "exit_code": EXIT_INVALID_ARGS}
        if as_json or fmt is not None:
            payload = format_output(err, as_json=as_json, fmt=fmt, max_chars=MAX_OUTPUT_CHARS - 1)
            sys.stdout.write(payload + "\n")
        else:
            sys.stderr.write(f"Error: {exc}\n")
        return EXIT_INVALID_ARGS


if __name__ == "__main__":
    raise SystemExit(main())
