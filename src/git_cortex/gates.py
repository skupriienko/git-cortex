"""Gate-0 security, Poka-Yoke notes, Tinbergen, Ghosting, Barbell, and SMT guards."""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import stat
import subprocess  # nosec B404
import sys
import time
from pathlib import Path
from typing import Any

from git_cortex.models import (
    BARBELL_MAX_SPECULATIVE_RATIO,
    BARBELL_MAX_WIP_GRAFTS,
    COWAN_MAX_SLOTS,
    EXIT_FILTER_OR_CAUSAL_BLOCK,
    EXIT_GATE0_BLOCK,
    EXIT_GHOSTING_COOLDOWN,
    EXIT_OK,
    EXIT_WIP_LIMIT,
    GHOSTING_COOLDOWN_SECONDS,
    MAX_OUTPUT_CHARS,
    UNVERIFIED_MAX_OUT_DEGREE,
    VSM_WINGS,
    DrawerRecord,
    GateVerdict,
)
from git_cortex.rust_bridge import RustBridge

_GIT_BIN = shutil.which("git") or "/usr/bin/git"
_GIT_ENV_STRIP = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY")

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16,}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("github_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[bpas]-[A-Za-z0-9-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("bot_account", re.compile(r"[A-Za-z0-9._%+-]*@[a-z0-9_-]+_bot\b")),
    (
        "secret_assignment",
        re.compile(
            r"(?i)\b(?:api_key|secret_key|access_token|password|passwd|private_key)"
            r"\s*[:=]\s*['\"]?[A-Za-z0-9_/+=-]{8,}"
        ),
    ),
    (
        "email_pii",
        re.compile(
            r"\b[A-Za-z0-9._%+-]+@(?!test\.local\b|localhost\.localdomain\b|"
            r"example\.invalid\b|test\.invalid\b)"
            r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
        ),
    ),
    ("phone_intl", re.compile(r"(?<!\w)\+380\d{9}\b")),
)

_NOTE_PREFIXES: tuple[str, ...] = ("T:", "F:", "B:", "E:", "Z:", "P:", "W:")
_TINBERGEN_KEYS: tuple[str, ...] = ("Mechanism", "Ontogeny", "Function", "Phylogeny")
_EMPTY_TREE_SHA = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
_EMPTY_TREE_SHA256 = "6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9b939dd74decc5321"
_EMPTY_TREE_OIDS: frozenset[str] = frozenset({_EMPTY_TREE_SHA, _EMPTY_TREE_SHA256})
_ZERO_OID_RE = re.compile(r"^0+$")
_HEX_OID_RE = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
_PLACEHOLDER_RE = re.compile(r"\b(?:TODO|TBD|PLACEHOLDER|FIXME|XXX)\b", re.IGNORECASE)
_SLOT_RE = re.compile(r"^refs/focus/slot_(\d+)$")
_WING_TARGET_PREFIXES = (
    "refs/wings/",
    "refs/wunderkammer/",
    "refs/attractors/",
    "refs/autobiography/",
)


_WING_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,63}$")


def _read_cortex_config(repo_path: Path) -> dict[str, Any]:
    cfg_path = _resolve_git_dir(repo_path) / "info" / "cortex_config.json"
    if not cfg_path.is_file():
        return {}
    try:
        loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _is_valid_wing(repo_path: Path, wing: str) -> bool:
    if wing in VSM_WINGS or wing.startswith("federated/") or wing == "synthesis":
        return True
    cfg = _read_cortex_config(repo_path)
    wing_mode = str(cfg.get("wing_mode") or "")
    preset = str(cfg.get("preset") or "")
    if wing_mode == "dynamic" or (preset in ("general", "coding") and wing_mode != "strict_vsm"):
        return (
            bool(_WING_SLUG_RE.match(wing))
            and ".." not in wing
            and not wing.startswith("protected/")
        )
    return False


def _clean_git_env() -> dict[str, str]:
    env = dict(os.environ)
    for key in _GIT_ENV_STRIP:
        env.pop(key, None)
    return env


def _resolve_git_dir(repo_path: Path) -> Path:
    if (repo_path / "HEAD").is_file():
        return repo_path
    dot_git = repo_path / ".git"
    if dot_git.is_file():
        try:
            content = dot_git.read_text(encoding="utf-8", errors="replace").strip()
            if content.startswith("gitdir:"):
                raw = Path(content.split(":", 1)[1].strip())
                return raw if raw.is_absolute() else (repo_path / raw).resolve()
        except OSError:
            pass
    return dot_git


def _has_git_repo(repo_path: Path) -> bool:
    return (repo_path / ".git").exists() or (repo_path / "HEAD").is_file()


def _run_git_ro(repo_path: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    cmd = [_GIT_BIN]
    if _has_git_repo(repo_path):
        cmd.extend(["--git-dir", str(_resolve_git_dir(repo_path))])
    cmd.extend(args)
    return subprocess.run(  # noqa: S603  # nosec B603
        cmd,
        cwd=str(repo_path),
        env=_clean_git_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        check=False,
    )


def _cat_file_batch(repo_path: Path, oids: list[str]) -> dict[str, str]:
    unique_oids = [o for o in dict.fromkeys(oids) if o and not _ZERO_OID_RE.match(o)]
    if not unique_oids or not _has_git_repo(repo_path):
        return {}
    cmd = [_GIT_BIN, "--git-dir", str(_resolve_git_dir(repo_path)), "cat-file", "--batch"]
    payload = ("\n".join(unique_oids) + "\n").encode("utf-8")
    proc = subprocess.run(  # noqa: S603  # nosec B603
        cmd,
        cwd=str(repo_path),
        env=_clean_git_env(),
        input=payload,
        capture_output=True,
        timeout=15,
        check=False,
    )
    if proc.returncode != 0:
        return {}
    raw = proc.stdout
    out: dict[str, str] = {}
    pos = 0
    total = len(raw)
    while pos < total:
        nl = raw.find(b"\n", pos)
        if nl < 0:
            break
        header = raw[pos:nl].decode("utf-8", errors="replace").strip()
        pos = nl + 1
        parts = header.split()
        if len(parts) < 3 or parts[1] == "missing":
            continue
        oid = parts[0]
        try:
            size = int(parts[2])
        except ValueError:
            break
        body = raw[pos : pos + size]
        pos += size
        if pos < total and raw[pos : pos + 1] == b"\n":
            pos += 1
        out[oid] = body.decode("utf-8", errors="replace")
    return out


def scan_secrets_and_pii(text: str) -> list[str]:
    """Scan text for secrets, tokens, bot handles, and PII; return list of findings."""
    findings: list[str] = []
    if not text:
        return findings
    for label, pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            findings.append(f"GATE0_PII_OR_SECRET:{label}")
    return findings


def scrub_secrets_and_pii(text: str) -> str:
    """Idempotently redact all Gate-0 secret and PII matches with deterministic markers."""
    if not text:
        return text
    cleaned = text
    for label, pattern in _SECRET_PATTERNS:
        marker = f"[REDACTED_{label.upper()}]"
        cleaned = pattern.sub(marker, cleaned)
    return cleaned


def validate_single_line_note(note_line: str) -> list[str]:
    """Enforce Poka-Yoke single-line pipe-delimited codec for cat_sort_uniq safety."""
    errors: list[str] = []
    if not note_line or not note_line.strip():
        errors.append("NOTE_EMPTY")
        return errors
    if "\n" in note_line or "\r" in note_line or "\x00" in note_line:
        errors.append("NOTE_MULTILINE_OR_NULL")
    stripped = note_line.strip()
    if stripped.startswith(("{", "[")):
        errors.append("NOTE_JSON_FORBIDDEN")
    if "|" not in stripped:
        errors.append("NOTE_MISSING_PIPE_DELIMITER")
    if not stripped.startswith(_NOTE_PREFIXES):
        errors.append("NOTE_INVALID_PREFIX")
    return errors


def validate_tinbergen_trailers(trailers: dict[str, str], *, required: bool = False) -> list[str]:
    """Validate Tinbergen 4-Q trailers (Mechanism, Ontogeny, Function, Phylogeny)."""
    norm = {k.strip().lower(): str(v).strip() for k, v in trailers.items()}
    present = [k for k in _TINBERGEN_KEYS if k.lower() in norm]
    if not required and not present:
        return []
    errors: list[str] = []
    for key in _TINBERGEN_KEYS:
        val = norm.get(key.lower(), "")
        if not val:
            errors.append(f"TINBERGEN_MISSING:{key}")
    return errors


def validate_conceptual_transfer(why_link: str, transfer_question: str, *, wing: str) -> list[str]:
    """Enforce Q.6 conceptual transfer fields and valid VSM wing routing."""
    errors: list[str] = []
    is_federated = wing.startswith("federated/") or wing == "synthesis"
    if wing not in VSM_WINGS and not is_federated:
        errors.append(f"INVALID_WING:{wing}")
    if not why_link or len(why_link.strip()) < 3:
        errors.append("Q6_MISSING_WHY_LINK")
    if not transfer_question or len(transfer_question.strip()) < 3:
        errors.append("Q6_MISSING_TRANSFER_QUESTION")
    return errors


def _lexical_overlap(a: str, b: str) -> float:
    toks_a = {t for t in re.findall(r"[0-9A-Za-zА-Яа-яІіЇїЄєҐґ]+", a.lower()) if len(t) >= 2}
    toks_b = {t for t in re.findall(r"[0-9A-Za-zА-Яа-яІіЇїЄєҐґ]+", b.lower()) if len(t) >= 2}
    if not toks_a or not toks_b:
        return 0.0
    return len(toks_a & toks_b) / float(len(toks_a | toks_b))


def _collect_commit_text(repo_path: Path, rev: str) -> str:
    body_res = _run_git_ro(repo_path, ["log", "-1", "--format=%B", rev])
    chunks = [body_res.stdout] if body_res.returncode == 0 else []
    tree_files = _run_git_ro(repo_path, ["ls-tree", "-r", "--object-only", rev])
    if tree_files.returncode == 0 and tree_files.stdout.strip():
        oids = [line.strip() for line in tree_files.stdout.splitlines() if line.strip()]
        chunks.extend(_cat_file_batch(repo_path, oids).values())
    return "\n".join(chunks)


def _is_reset_commit(tree_sha: str, commit_body: str) -> bool:
    return (
        tree_sha in _EMPTY_TREE_OIDS
        or "EMPTY_ROOM_RESET" in commit_body
        or "Room-Reset: true" in commit_body
    )


def detect_palace_ghosting(
    repo_path: Path,
    route_id: str,
    new_text: str,
    *,
    cooldown_seconds: int = GHOSTING_COOLDOWN_SECONDS,
) -> GateVerdict:
    """Block reuse of a temp palace route occupied < cooldown_seconds without empty-room reset."""
    if not _has_git_repo(repo_path):
        return GateVerdict(passed=True, exit_code=EXIT_OK)

    ref_name = f"refs/palaces/temp/{route_id}"
    show = _run_git_ro(repo_path, ["show-ref", "--verify", ref_name])
    if show.returncode != 0:
        return GateVerdict(passed=True, exit_code=EXIT_OK)

    meta = _run_git_ro(repo_path, ["log", "-1", "--format=%ct%x00%T%x00%B", ref_name])
    if meta.returncode != 0 or "\x00" not in meta.stdout:
        return GateVerdict(passed=True, exit_code=EXIT_OK)

    parts = meta.stdout.split("\x00", 2)
    try:
        commit_ts = int(parts[0].strip())
    except ValueError:
        commit_ts = 0
    tree_sha = parts[1].strip() if len(parts) > 1 else ""
    commit_body = parts[2] if len(parts) > 2 else ""

    age = max(0.0, time.time() - float(commit_ts))
    if age >= float(cooldown_seconds):
        return GateVerdict(passed=True, exit_code=EXIT_OK)

    is_empty_reset = _is_reset_commit(tree_sha, commit_body)
    target_rev = ref_name
    if is_empty_reset:
        prev_check = _run_git_ro(repo_path, ["rev-parse", "--verify", "--quiet", f"{ref_name}~1"])
        if prev_check.returncode == 0:
            target_rev = f"{ref_name}~1"
    prev_text = _collect_commit_text(repo_path, target_rev)
    overlap = _lexical_overlap(prev_text, new_text)

    if is_empty_reset and overlap < 0.35:
        return GateVerdict(passed=True, exit_code=EXIT_OK)

    return GateVerdict(
        passed=False,
        exit_code=EXIT_GHOSTING_COOLDOWN,
        reasons=[
            (
                f"PALACE_GHOSTING_COOLDOWN: route '{route_id}' occupied {int(age)}s ago "
                f"(< {cooldown_seconds}s); empty-room reset + low lexical overlap required"
            )
        ],
    )


def check_barbell_budget(
    total_core_count: int,
    speculative_count: int,
    *,
    max_ratio: float = BARBELL_MAX_SPECULATIVE_RATIO,
    max_wip: int = BARBELL_MAX_WIP_GRAFTS,
) -> GateVerdict:
    """Enforce Taleb 90/10 Barbell speculative graft ratio and Goldratt WIP cap."""
    reasons: list[str] = []
    if speculative_count < 0 or total_core_count < 0:
        reasons.append("BARBELL_NEGATIVE_COUNT")
    if speculative_count > max_wip:
        reasons.append(f"BARBELL_WIP_EXCEEDED:{speculative_count}>{max_wip}")
    if speculative_count > 0:
        denom = max(1, total_core_count)
        ratio = speculative_count / float(denom)
        if total_core_count == 0 or ratio > max_ratio + 1e-12:
            reasons.append(
                f"BARBELL_RATIO_EXCEEDED:{speculative_count}/{total_core_count}={ratio:.3f}>{max_ratio:.2f}"
            )
    if reasons:
        return GateVerdict(
            passed=False,
            exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK,
            reasons=reasons,
        )
    return GateVerdict(passed=True, exit_code=EXIT_OK)


def check_plumbing_smt(
    bridge: RustBridge,
    *,
    core_split_index: bool,
    sparse_index: bool,
    active_focus_slots: int,
    swarm_multi_writer: bool,
    reftable_or_flock: bool,
    unverified_out_degree: int = 0,
    valid_from_epoch: float = 0.0,
    valid_to_epoch: float | None = None,
) -> GateVerdict:
    """Compile and solve Git plumbing + cognitive invariants via smt_solve."""
    constraints: list[dict[str, Any]] = [
        {
            "id": "git_split_sparse_mutex",
            "kind": "mutex",
            "vars": ["core_split_index", "sparse_index"],
        },
        {
            "id": "cowan_4_slots",
            "kind": "le",
            "var": "active_focus_slots",
            "rhs": float(COWAN_MAX_SLOTS),
        },
        {"id": "cowan_min", "kind": "ge", "var": "active_focus_slots", "rhs": 1.0},
        {
            "id": "swarm_requires_reftable",
            "kind": "implies",
            "if": "swarm_multi_writer",
            "then": "reftable_or_flock",
        },
        {
            "id": "r4_degree_cap",
            "kind": "le",
            "var": "unverified_out_degree",
            "rhs": float(UNVERIFIED_MAX_OUT_DEGREE),
        },
    ]
    variables: dict[str, Any] = {
        "core_split_index": core_split_index,
        "sparse_index": sparse_index,
        "active_focus_slots": [float(active_focus_slots), float(active_focus_slots)],
        "swarm_multi_writer": swarm_multi_writer,
        "reftable_or_flock": reftable_or_flock,
        "unverified_out_degree": [float(unverified_out_degree), float(unverified_out_degree)],
    }
    if valid_to_epoch is not None:
        constraints.append(
            {
                "id": "valid_window",
                "kind": "le",
                "terms": {"valid_from_epoch": 1.0, "valid_to_epoch": -1.0},
                "rhs": 0.0,
            }
        )
        variables["valid_from_epoch"] = [float(valid_from_epoch), float(valid_from_epoch)]
        variables["valid_to_epoch"] = [float(valid_to_epoch), float(valid_to_epoch)]

    res = bridge.smt_solve(constraints, variables=variables)
    if res.get("sat"):
        return GateVerdict(passed=True, exit_code=EXIT_OK, smt_status="SAT")

    core = [str(c) for c in (res.get("conflict_core") or [])]
    cowan_only = "cowan_4_slots" in core and len(core) == 1
    exit_code = EXIT_WIP_LIMIT if cowan_only else EXIT_FILTER_OR_CAUSAL_BLOCK
    return GateVerdict(
        passed=False,
        exit_code=exit_code,
        reasons=[f"SMT_UNSAT:{','.join(core) or 'unknown'}"],
        smt_status="UNSAT",
        conflict_core=core,
    )


def _check_q_placeholders(payload: dict[str, Any]) -> list[str]:
    violations: list[str] = []
    for k, code in (
        ("content", "Q.2:empty_content"),
        ("title", "Q.1:empty_title"),
        ("problem", "Q.2:empty_problem"),
        ("ifr", "Q.2:empty_ifr"),
    ):
        if k in payload and not str(payload.get(k) or "").strip():
            violations.append(code)
    for k in ("content", "summary", "title", "problem", "ifr"):
        val = str(payload.get(k) or "").strip()
        if val and _PLACEHOLDER_RE.search(val):
            violations.append(f"Q.2:placeholder_{k}")
    return violations


def _check_q_transfer_and_layers(payload: dict[str, Any]) -> list[str]:
    violations: list[str] = []
    need_q6 = bool(
        payload.get("require_transfer")
        or ("why_link" in payload and "transfer_question" in payload and payload.get("strict_q6"))
    )
    if need_q6:
        if not str(payload.get("why_link") or "").strip():
            violations.append("Q.6:missing_why_link")
        if not str(payload.get("transfer_question") or "").strip():
            violations.append("Q.6:missing_transfer_question")
    additive = payload.get("additive_layers")
    over_layers = isinstance(additive, (int, float)) and int(additive) > 3
    if over_layers or payload.get("loc_over_budget"):
        violations.append("Q.15:additive_layer_bloat")
    return violations


def evaluate_q_antipatterns(payload: dict[str, Any]) -> list[str]:
    """Screen memory/dossier payloads for deterministic Q.1-Q.20 anti-patterns."""
    violations = _check_q_placeholders(payload)
    if payload.get("require_mve") and not payload.get("mve_verified", False):
        violations.append("Q.5:unverified_mve")
    violations.extend(_check_q_transfer_and_layers(payload))
    if payload.get("causal_claim") and not payload.get("causal_do_passed", False):
        violations.append("Q.12:causal_rung1_without_do_x")
    if payload.get("require_sae") and not payload.get("sae_steered", False):
        violations.append("Q.13:unsteered_mode_collapse")
    cos_dist = payload.get("cosine_distance")
    if isinstance(cos_dist, (int, float)) and float(cos_dist) < 0.45:
        violations.append("Q.19:cosine_distance_below_0.45")
    if payload.get("shared_write_conflict") or payload.get("operad_verified") is False:
        violations.append("Q.17:non_operadic_coupling")
    content_str = str(payload.get("content") or "")
    has_claim_todo = "Claim 1:" in content_str and bool(_PLACEHOLDER_RE.search(content_str))
    if payload.get("claim_1_defective") or has_claim_todo:
        violations.append("Q.20:defective_claim_1")
    return violations


def _read_git_bool(repo_path: Path, key: str, default: bool = False) -> bool:
    if not _has_git_repo(repo_path):
        return default
    res = _run_git_ro(repo_path, ["config", "--bool", "--get", key])
    if res.returncode != 0:
        return default
    return res.stdout.strip().lower() == "true"


def _probe_flock_file(lock_path: Path) -> bool:
    if not lock_path.is_file():
        return False
    try:
        with lock_path.open("a+b") as handle:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            return True
    except OSError:
        return False


def _is_reftable_or_flock_active(repo_path: Path) -> bool:
    if not _has_git_repo(repo_path):
        return False
    cfg = _run_git_ro(repo_path, ["config", "--get", "extensions.refStorage"])
    if cfg.returncode == 0 and cfg.stdout.strip() == "reftable":
        return True
    gdir = _resolve_git_dir(repo_path)
    return _probe_flock_file(gdir / "info" / "cortex_ref_tx.lock") or _probe_flock_file(
        gdir / "info" / "cortex_maint.lock"
    )


def evaluate_remember_gate(
    repo_path: Path,
    drawer: DrawerRecord,
    *,
    bridge: RustBridge | None = None,
    active_slots: int = 1,
    speculative_count: int = 0,
    total_core_count: int = 10,
    require_tinbergen: bool = False,
) -> GateVerdict:
    """Enforce Gate-0 PII/secrets, wing validity, Barbell, Q.1-Q.20, Tinbergen, and SMT."""
    pii_hits = scan_secrets_and_pii(
        f"{drawer.content}\n{drawer.aaak_cue}\n{drawer.why_link}\n{drawer.transfer_question}"
    )
    if pii_hits:
        return GateVerdict(
            passed=False,
            exit_code=EXIT_GATE0_BLOCK,
            reasons=pii_hits,
        )

    reasons: list[str] = []
    if not _is_valid_wing(repo_path, drawer.wing):
        reasons.append(f"INVALID_WING:{drawer.wing}")

    tin_errors = validate_tinbergen_trailers(drawer.trailers, required=require_tinbergen)
    reasons.extend(tin_errors)

    strict_q6 = require_tinbergen or drawer.trailers.get("Enforce-Q6", "").lower() == "true"
    q_violations = evaluate_q_antipatterns(
        {
            "content": drawer.content,
            "why_link": drawer.why_link,
            "transfer_question": drawer.transfer_question,
            "require_transfer": strict_q6,
            "strict_q6": strict_q6,
        }
    )
    reasons.extend(q_violations)

    barbell = check_barbell_budget(total_core_count, speculative_count)
    if not barbell.passed:
        reasons.extend(barbell.reasons)

    local_bridge = bridge or RustBridge(force_fallback=True)
    core_split = _read_git_bool(repo_path, "core.splitIndex", False)
    sparse_idx = _read_git_bool(repo_path, "index.sparse", False)
    reftable_or_flock = _is_reftable_or_flock_active(repo_path)

    smt_verdict = check_plumbing_smt(
        local_bridge,
        core_split_index=core_split,
        sparse_index=sparse_idx,
        active_focus_slots=active_slots,
        swarm_multi_writer=False,
        reftable_or_flock=reftable_or_flock,
    )
    if not smt_verdict.passed:
        reasons.extend(smt_verdict.reasons)

    if reasons:
        code = smt_verdict.exit_code if not smt_verdict.passed else EXIT_FILTER_OR_CAUSAL_BLOCK
        return GateVerdict(
            passed=False,
            exit_code=code,
            reasons=reasons,
            smt_status=smt_verdict.smt_status,
            conflict_core=smt_verdict.conflict_core,
            q_violations=q_violations,
        )
    return GateVerdict(passed=True, exit_code=EXIT_OK, smt_status="SAT")


def _extract_tree_oids(tree_stdout: str) -> list[str]:
    blob_oids: list[str] = []
    for line in tree_stdout.splitlines():
        tokens = line.strip().split()
        if len(tokens) == 1:
            blob_oids.append(tokens[0])
        elif len(tokens) >= 4:
            blob_oids.append(tokens[3])
    return blob_oids


def _inspect_commit_payload_pii(repo_path: Path, old_oid: str, new_oid: str) -> list[str]:
    findings: list[str] = []
    commit_res = _run_git_ro(repo_path, ["cat-file", "-p", new_oid])
    if commit_res.returncode == 0:
        findings.extend(scan_secrets_and_pii(commit_res.stdout))

    if _ZERO_OID_RE.match(old_oid):
        tree_res = _run_git_ro(repo_path, ["ls-tree", "-r", "--object-only", new_oid])
    else:
        tree_res = _run_git_ro(
            repo_path,
            ["diff-tree", "-r", "--no-commit-id", "--diff-filter=AM", old_oid, new_oid],
        )
        if tree_res.returncode != 0:
            tree_res = _run_git_ro(repo_path, ["ls-tree", "-r", "--object-only", new_oid])
    if tree_res.returncode == 0:
        blob_oids = _extract_tree_oids(tree_res.stdout)
        for content in _cat_file_batch(repo_path, blob_oids).values():
            findings.extend(scan_secrets_and_pii(content))
    return sorted(set(findings))


def _validate_focus_slot_ref(
    ref_name: str, is_delete: bool, slot_refs: set[str]
) -> GateVerdict | None:
    if is_delete:
        slot_refs.discard(ref_name)
        return None
    slot_refs.add(ref_name)
    m = _SLOT_RE.match(ref_name)
    if m is None:
        return GateVerdict(
            passed=False,
            exit_code=EXIT_WIP_LIMIT,
            reasons=[f"COWAN_SLOT_INVALID_NAME:{ref_name}"],
        )
    slot_num = int(m.group(1))
    if slot_num < 1 or slot_num > COWAN_MAX_SLOTS:
        return GateVerdict(
            passed=False,
            exit_code=EXIT_WIP_LIMIT,
            reasons=[f"COWAN_SLOT_OUT_OF_RANGE:{slot_num}"],
        )
    return None


def _validate_palace_update(
    repo_path: Path, ref_name: str, old_oid: str, new_oid: str
) -> GateVerdict | None:
    pii = _inspect_commit_payload_pii(repo_path, old_oid, new_oid)
    if pii:
        return GateVerdict(passed=False, exit_code=EXIT_GATE0_BLOCK, reasons=pii)
    meta = _run_git_ro(repo_path, ["log", "-1", "--format=%T%n%B", new_oid])
    if meta.returncode == 0:
        tree_sha, _, body = meta.stdout.partition("\n")
        if _is_reset_commit(tree_sha.strip(), body):
            return None
    route_id = ref_name.removeprefix("refs/palaces/temp/")
    new_text = _collect_commit_text(repo_path, new_oid)
    ghost_verdict = detect_palace_ghosting(repo_path, route_id, new_text)
    return None if ghost_verdict.passed else ghost_verdict


def _collect_reachable_wing_oids(repo_path: Path, updates: list[tuple[str, str, str]]) -> set[str]:
    tips: list[str] = []
    ref_list = _run_git_ro(
        repo_path, ["for-each-ref", "--format=%(objectname)", *_WING_TARGET_PREFIXES]
    )
    if ref_list.returncode == 0:
        tips.extend(ln.strip() for ln in ref_list.stdout.splitlines() if ln.strip())
    for _, new_oid, ref_name in updates:
        if (
            ref_name.startswith(_WING_TARGET_PREFIXES)
            and new_oid
            and not _ZERO_OID_RE.match(new_oid)
        ):
            tips.append(new_oid)
    unique_tips = list(dict.fromkeys(tips))
    if not unique_tips:
        return set()
    rev_res = _run_git_ro(repo_path, ["rev-list", "--objects", *unique_tips])
    if rev_res.returncode != 0:
        return set()
    reachable: set[str] = set()
    for line in rev_res.stdout.splitlines():
        tok = line.strip().split(None, 1)
        if tok:
            reachable.add(tok[0])
    return reachable


def _validate_note_blob(blob_txt: str) -> GateVerdict | None:
    pii = scan_secrets_and_pii(blob_txt)
    if pii:
        return GateVerdict(passed=False, exit_code=EXIT_GATE0_BLOCK, reasons=pii)
    for note_line in blob_txt.splitlines():
        if not note_line.strip():
            continue
        errs = validate_single_line_note(note_line)
        if errs:
            return GateVerdict(
                passed=False,
                exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK,
                reasons=errs,
            )
    return None


def _validate_notes_update(
    repo_path: Path, new_oid: str, reachable_oids: set[str]
) -> GateVerdict | None:
    tree_res = _run_git_ro(repo_path, ["ls-tree", "-r", new_oid])
    if tree_res.returncode != 0:
        return GateVerdict(
            passed=False,
            exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK,
            reasons=[f"NOTES_TREE_UNREADABLE:{new_oid}"],
        )
    blob_entries: list[tuple[str, str]] = []
    for line in tree_res.stdout.splitlines():
        if "\t" not in line:
            continue
        meta_part, path_part = line.split("\t", 1)
        tokens = meta_part.strip().split()
        if len(tokens) >= 3 and tokens[1] == "blob":
            blob_entries.append((tokens[2], path_part.replace("/", "").strip()))
    blobs = _cat_file_batch(repo_path, [b for b, _ in blob_entries])
    for blob_oid, target_oid in blob_entries:
        if _HEX_OID_RE.match(target_oid) and target_oid not in reachable_oids:
            return GateVerdict(
                passed=False,
                exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK,
                reasons=[f"DANGLING_NOTE_TARGET:{target_oid}"],
            )
        verdict = _validate_note_blob(blobs.get(blob_oid, ""))
        if verdict is not None:
            return verdict
    return None


def _validate_focus_ref(
    ref_name: str, new_oid: str, is_delete: bool, slot_refs: set[str]
) -> GateVerdict | None:
    if ref_name == "refs/focus/active":
        if not is_delete and new_oid.startswith("ref:"):
            target = new_oid.removeprefix("ref:")
            m = _SLOT_RE.match(target)
            if m is None or not (1 <= int(m.group(1)) <= COWAN_MAX_SLOTS):
                return GateVerdict(
                    passed=False,
                    exit_code=EXIT_WIP_LIMIT,
                    reasons=[f"COWAN_ACTIVE_TARGET_INVALID:{target}"],
                )
        return None
    if ref_name.startswith("refs/focus/slot_"):
        return _validate_focus_slot_ref(ref_name, is_delete, slot_refs)
    if is_delete:
        return None
    return GateVerdict(
        passed=False,
        exit_code=EXIT_WIP_LIMIT,
        reasons=[f"COWAN_SLOT_INVALID_NAME:{ref_name}"],
    )


def _validate_single_ref_update(
    repo_path: Path,
    old_oid: str,
    new_oid: str,
    ref_name: str,
    slot_refs: set[str],
    reachable_oids: set[str],
) -> GateVerdict | None:
    is_delete = bool(_ZERO_OID_RE.match(new_oid))
    if ref_name.startswith("refs/wings/protected/"):
        return GateVerdict(
            passed=False,
            exit_code=EXIT_GATE0_BLOCK,
            reasons=[f"PROTECTED_REF_BLOCKED:{ref_name}"],
        )
    if ref_name.startswith("refs/focus/"):
        return _validate_focus_ref(ref_name, new_oid, is_delete, slot_refs)
    if is_delete:
        return None
    if ref_name.startswith("refs/palaces/temp/"):
        return _validate_palace_update(repo_path, ref_name, old_oid, new_oid)
    if ref_name.startswith("refs/notes/"):
        return _validate_notes_update(repo_path, new_oid, reachable_oids)
    if ref_name.startswith(_WING_TARGET_PREFIXES):
        pii_hits = _inspect_commit_payload_pii(repo_path, old_oid, new_oid)
        if pii_hits:
            return GateVerdict(passed=False, exit_code=EXIT_GATE0_BLOCK, reasons=pii_hits)
    return None


def _detect_swarm_multi_writer(repo_path: Path, updates: list[tuple[str, str, str]]) -> bool:
    if len(updates) > 1 or any(r.startswith("refs/notes/workers/") for _, _, r in updates):
        return True
    if not _has_git_repo(repo_path):
        return False
    workers = _run_git_ro(repo_path, ["for-each-ref", "--count=1", "refs/notes/workers/"])
    return workers.returncode == 0 and bool(workers.stdout.strip())


def evaluate_reference_transaction(
    repo_path: Path,
    phase: str,
    updates: list[tuple[str, str, str]],
    *,
    bridge: RustBridge | None = None,
) -> GateVerdict:
    """Enforce Gate-0, ghosting, Poka-Yoke single-line notes, and SMT during ref transactions."""
    if phase != "prepared":
        return GateVerdict(passed=True, exit_code=EXIT_OK)

    slot_refs: set[str] = set()
    existing = _run_git_ro(repo_path, ["for-each-ref", "--format=%(refname)", "refs/focus/"])
    if existing.returncode == 0:
        slot_refs.update(
            ln.strip()
            for ln in existing.stdout.splitlines()
            if ln.strip().startswith("refs/focus/slot_")
        )

    has_note_updates = any(
        r.startswith("refs/notes/") and not _ZERO_OID_RE.match(n) for _, n, r in updates
    )
    reachable_oids = _collect_reachable_wing_oids(repo_path, updates) if has_note_updates else set()

    for old_oid, new_oid, ref_name in updates:
        verdict = _validate_single_ref_update(
            repo_path, old_oid, new_oid, ref_name, slot_refs, reachable_oids
        )
        if verdict is not None:
            return verdict

    if len(slot_refs) > COWAN_MAX_SLOTS:
        return GateVerdict(
            passed=False,
            exit_code=EXIT_WIP_LIMIT,
            reasons=[f"COWAN_MAX_SLOTS_EXCEEDED:{len(slot_refs)}>{COWAN_MAX_SLOTS}"],
        )

    smt_verdict = check_plumbing_smt(
        bridge or RustBridge(force_fallback=True),
        core_split_index=_read_git_bool(repo_path, "core.splitIndex", False),
        sparse_index=_read_git_bool(repo_path, "index.sparse", False),
        active_focus_slots=max(1, len(slot_refs)),
        swarm_multi_writer=_detect_swarm_multi_writer(repo_path, updates),
        reftable_or_flock=_is_reftable_or_flock_active(repo_path),
    )
    if not smt_verdict.passed:
        return smt_verdict
    return GateVerdict(passed=True, exit_code=EXIT_OK, smt_status="SAT")


def install_hooks(repo_path: Path) -> dict[str, Path]:
    """Install bounded <=8000-char reference-transaction Gate-0 hook in .git/hooks."""
    git_dir = _resolve_git_dir(repo_path)
    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    src_root = Path(__file__).resolve().parents[1]
    hook_path = hooks_dir / "reference-transaction"
    helper_path = hooks_dir / "_cortex_ref_gate.py"

    helper_script = (
        f"#!{sys.executable}\n"
        "from __future__ import annotations\n"
        "import os\n"
        "import sys\n"
        "from pathlib import Path\n"
        f"_SRC = {str(src_root)!r}\n"
        "if _SRC not in sys.path:\n"
        "    sys.path.insert(0, _SRC)\n"
        "from git_cortex.gates import evaluate_reference_transaction\n"
        "from git_cortex.models import MAX_OUTPUT_CHARS\n"
        "phase = sys.argv[1] if len(sys.argv) > 1 else 'prepared'\n"
        "updates = []\n"
        "for raw in sys.stdin:\n"
        "    parts = raw.strip().split()\n"
        "    if len(parts) >= 3:\n"
        "        updates.append((parts[0], parts[1], parts[2]))\n"
        "repo = Path(os.environ.get('GIT_DIR') or os.environ.get('GIT_WORK_TREE') or os.getcwd())\n"
        "verdict = evaluate_reference_transaction(repo, phase, updates)\n"
        "if not verdict.passed:\n"
        "    msg = '; '.join(verdict.reasons)[:MAX_OUTPUT_CHARS]\n"
        "    sys.stderr.write(msg + '\\n')\n"
        "    sys.exit(verdict.exit_code)\n"
        "sys.exit(0)\n"
    )
    if len(helper_script) > MAX_OUTPUT_CHARS:
        raise ValueError(f"Hook helper exceeds {MAX_OUTPUT_CHARS} chars")
    helper_path.write_text(helper_script, encoding="utf-8")
    helper_path.chmod(helper_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    # Prefer Rust git-cortex-rs --hook binary when available; fallback to POSIX sh
    from git_cortex.rust_bridge import RustBridge

    _rb = RustBridge()
    rust_bin = _rb.binary_path
    _rb.close()
    if rust_bin is not None:
        sh_script = (
            f'#!/bin/sh\n# {sys.executable}|{helper_path}\nexec "{rust_bin}" --hook "$0" "$@"\n'
        )
    else:
        sh_script = (
            "#!/bin/sh\n"
            "set -f\n"
            'phase="$1"\n'
            '[ "$phase" != "prepared" ] && exit 0\n'
            "need_deep=0\n"
            'nl="\n"\n'
            'buf=""\n'
            "while IFS= read -r line; do\n"
            '  buf="${buf}${line}${nl}"\n'
            "  set -- $line\n"
            '  new_oid="$2"\n'
            '  ref_name="$3"\n'
            '  case "$ref_name" in\n'
            "    refs/wings/protected/*)\n"
            '      echo "PROTECTED_REF_BLOCKED" >&2\n'
            "      exit 3\n"
            "      ;;\n"
            "    refs/focus/active)\n"
            '      case "$new_oid" in\n'
            "        ref:refs/focus/slot_1|ref:refs/focus/slot_2|"
            "ref:refs/focus/slot_3|ref:refs/focus/slot_4) ;;\n"
            "        ref:*)\n"
            '          echo "COWAN_ACTIVE_TARGET_INVALID" >&2\n'
            "          exit 5\n"
            "          ;;\n"
            "      esac\n"
            "      ;;\n"
            "    refs/focus/slot_*)\n"
            '      case "$new_oid" in\n'
            "        *[!0]*)\n"
            '          case "$ref_name" in\n'
            "            refs/focus/slot_1|refs/focus/slot_2|refs/focus/slot_3|refs/focus/slot_4)\n"
            "              need_deep=1\n"
            "              ;;\n"
            "            *)\n"
            '              echo "COWAN_MAX_SLOTS_EXCEEDED" >&2\n'
            "              exit 5\n"
            "              ;;\n"
            "          esac\n"
            "          ;;\n"
            "      esac\n"
            "      ;;\n"
            "    refs/focus/*)\n"
            '      case "$new_oid" in\n'
            "        *[!0]*)\n"
            '          echo "COWAN_SLOT_INVALID_NAME" >&2\n'
            "          exit 5\n"
            "          ;;\n"
            "      esac\n"
            "      ;;\n"
            "    refs/wings/*|refs/notes/*|refs/palaces/temp/*|"
            "refs/autobiography/*|refs/wunderkammer/*|refs/attractors/*)\n"
            "      need_deep=1\n"
            "      ;;\n"
            "  esac\n"
            "done\n"
            '[ "$need_deep" -eq 0 ] && exit 0\n'
            f'printf "%s" "$buf" | {sys.executable} "{helper_path}" "$phase"\n'
        )
    if len(sh_script) > MAX_OUTPUT_CHARS:
        raise ValueError(f"Hook script exceeds {MAX_OUTPUT_CHARS} chars")
    hook_path.write_text(sh_script, encoding="utf-8")
    hook_path.chmod(hook_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return {"reference-transaction": hook_path}
