"""Frozen domain models, exit codes, constants, and single-line note codecs for git-cortex."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

EXIT_OK = 0
EXIT_INVALID_ARGS = 2
EXIT_GATE0_BLOCK = 3
EXIT_GHOSTING_COOLDOWN = 4
EXIT_WIP_LIMIT = 5
EXIT_MISSING_SHA = 6
EXIT_FILTER_OR_CAUSAL_BLOCK = 7
EXIT_MVE_FAIL = 8

MAX_OUTPUT_CHARS = 8000
COWAN_MAX_SLOTS = 4
BARBELL_MAX_SPECULATIVE_RATIO = 0.10
BARBELL_MAX_WIP_GRAFTS = 10
UNVERIFIED_MAX_OUT_DEGREE = 12
GHOSTING_COOLDOWN_SECONDS = 604800
QUINTUS_MODULO = 5

DEFAULT_WINGS: tuple[str, ...] = (
    "architecture",
    "codebase",
    "decisions",
    "incidents",
    "operations",
    "research",
    "security",
    "workflows",
)

VSM_WINGS: dict[str, str] = {
    "architecture": "S5",
    "codebase": "S1",
    "decisions": "S5",
    "incidents": "S3",
    "operations": "S1",
    "research": "S4",
    "security": "S3",
    "workflows": "S2",
}


class HallType(StrEnum):
    METHODOLOGICAL = "methodological"
    EVIDENTIARY = "evidentiary"
    FORMAL_ISOMORPHISM = "formal_isomorphism"
    VERIFICATION_GATE = "verification_gate"
    MNEMONIC_INDEX = "mnemonic_index"
    ALGEDONIC_BYPASS = "algedonic_bypass"


class EpigeneticState(StrEnum):
    ACETYLATED = "acetylated"
    METHYLATED = "methylated"
    POISED = "poised"


class ZeigarnikStatus(StrEnum):
    OPEN = "open"
    PARKED = "parked"
    CLOSED = "closed"


class SAEProfile(StrEnum):
    AGUDEZA = "agudeza"
    VIA_NEGATIVA = "via_negativa"
    ANTI_CONSENSUS = "anti_consensus"


class TaintLevel(StrEnum):
    T0 = "T0"
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"


class BrainstormMode(StrEnum):
    DMN = "dmn"
    LLULL = "llull"
    PO = "po"
    OCTOPUS = "octopus"
    ECN = "ecn"


class EpistemicTier(StrEnum):
    VERIFIED = "verified"
    INFERRED = "inferred"
    TOMBSTONE = "tombstone"


class GitCortexError(RuntimeError):
    """Base error carrying a canonical process exit code."""

    def __init__(self, message: str, exit_code: int = EXIT_INVALID_ARGS) -> None:
        super().__init__(message)
        self.exit_code = exit_code


class GateBlockedError(GitCortexError):
    """Raised when Gate-0 or reference-transaction rejects a write."""

    def __init__(self, message: str, exit_code: int = EXIT_GATE0_BLOCK) -> None:
        super().__init__(message, exit_code=exit_code)


class CapacityError(GitCortexError):
    """Raised when Cowan slot or attractor capacity limits are exceeded."""

    def __init__(self, message: str, exit_code: int = EXIT_WIP_LIMIT) -> None:
        super().__init__(message, exit_code=exit_code)


class CausalBlockError(GitCortexError):
    """Raised when Pearl do(X) counterfactual harm or Q/SMT guard blocks promotion."""

    def __init__(self, message: str, exit_code: int = EXIT_FILTER_OR_CAUSAL_BLOCK) -> None:
        super().__init__(message, exit_code=exit_code)


class GatewayClientError(RuntimeError):
    """Raised on loopback gateway HTTP errors (RFC 9457)."""

    def __init__(self, status: int, message: str, problem: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.problem = problem


@dataclass(frozen=True)
class DrawerRecord:
    drawer_id: str
    wing: str
    hall: HallType
    room: str
    content: str
    aaak_cue: str = ""
    why_link: str = ""
    transfer_question: str = ""
    trailers: dict[str, str] = field(default_factory=dict)
    blob_sha: str = ""
    commit_sha: str = ""
    created_at: str = ""
    source_path: str = ""
    source_blob_sha: str = ""


@dataclass(frozen=True)
class TunnelEdge:
    src_sha: str
    dst_sha: str
    hall: HallType
    boundary_object: str
    weight: float = 0.85
    direction: str = "bi"
    epistemic_tier: EpistemicTier = EpistemicTier.VERIFIED
    pheromone: float = 1.0
    created_at: str = ""


@dataclass(frozen=True)
class FSRSState:
    sha: str
    difficulty: float = 5.0
    stability: float = 1.0
    reps: int = 0
    lapses: int = 0
    last_review: str = ""
    target_retention: float = 0.90


@dataclass(frozen=True)
class BitemporalTriple:
    subject: str
    predicate: str
    obj: str
    valid_from: str
    valid_to: str | None = None
    superseded_by: str | None = None
    tx_at: str = ""
    note_sha: str = ""


@dataclass(frozen=True)
class EpigeneticMark:
    sha: str
    state: EpigeneticState
    slot_tag: str = "global"
    weight: float = 1.0
    updated_at: str = ""


@dataclass(frozen=True)
class ZeigarnikLoop:
    sha: str
    status: ZeigarnikStatus
    tension: float = 0.5
    schema_mismatch: int = 0
    updated_at: str = ""


@dataclass(frozen=True)
class AttractorSpec:
    attractor_id: str
    title: str
    query_text: str
    wing_hint: str = ""
    priority: int = 1


@dataclass(frozen=True)
class CaptainLogEntry:
    epoch_id: str
    locus_index: int
    drift_hops: int
    token_reserve_pct: float
    summary: str
    wing_tip_sha: str
    quintus_verified: bool = False
    created_at: str = ""


@dataclass(frozen=True)
class WunderkammerAnomaly:
    sha: str
    paradigm: str
    weight: float
    status: str
    domain: str
    summary: str
    created_at: str = ""


@dataclass(frozen=True)
class FocusSlotState:
    slot: int
    ref_name: str
    wing: str
    room: str
    index_file: str
    active: bool = False
    updated_at: str = ""


@dataclass(frozen=True)
class SearchHit:
    sha: str
    wing: str
    room: str
    hall: str
    score: float
    bm25: float
    trigram: float
    anchor_overlap: float
    ppr_score: float
    fsrs_urgency: float
    snippet: str
    verbatim_loaded: bool = False
    stale: bool = False


@dataclass(frozen=True)
class GateVerdict:
    passed: bool
    exit_code: int
    reasons: list[str] = field(default_factory=list)
    smt_status: str = "SAT"
    conflict_core: list[str] = field(default_factory=list)
    q_violations: list[str] = field(default_factory=list)


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _coerce_float(*candidates: Any, default: float = 0.0) -> float:
    for item in candidates:
        if isinstance(item, (int, float, str)):
            try:
                return float(item)
            except ValueError:
                continue
    return default


@dataclass
class IdeaDiamondResult:
    idea_id: str
    title: str
    domain: str
    verdict: str
    mcda_base: float
    roi_pct: float
    quipu_knot: str
    markdown: str
    dossier: dict[str, Any]
    kernel_metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_response(cls, payload: dict[str, Any]) -> IdeaDiamondResult:
        raw_dossier = payload.get("dossier")
        dossier = _as_dict(raw_dossier) if isinstance(raw_dossier, dict) else dict(payload)
        p0 = _as_dict(dossier.get("p0_passport"))
        p4_fire = _as_dict(dossier.get("p4_fire_filters"))
        p5_mcda = _as_dict(dossier.get("p5_mcda_sensitivity")) or _as_dict(dossier.get("p12_mcda"))
        p6_roi = _as_dict(dossier.get("p6_roi_effectuation")) or _as_dict(dossier.get("p13_roi"))
        p12_seal = _as_dict(dossier.get("p12_quipu_seal"))
        raw_meta = _as_dict(payload.get("kernel_metadata")) or _as_dict(dossier.get("kernel_meta"))
        idea_id = str(
            payload.get("idea_id")
            or p0.get("id")
            or dossier.get("idea_id")
            or dossier.get("id")
            or "CORTEX-IDEA"
        )
        title = str(payload.get("title") or p0.get("title") or dossier.get("title") or "")
        domain = str(
            payload.get("domain") or p0.get("domain") or dossier.get("domain") or "creativity"
        )
        verdict = str(
            payload.get("verdict")
            or p4_fire.get("verdict")
            or p5_mcda.get("verdict")
            or dossier.get("verdict")
            or "GREEN_LIGHT"
        )
        mcda_base = _coerce_float(
            payload.get("mcda_base"),
            p5_mcda.get("mcda_base"),
            p5_mcda.get("base_score"),
            dossier.get("mcda_base"),
        )
        roi_pct = _coerce_float(
            payload.get("roi_pct"),
            p6_roi.get("roi_pct"),
            p6_roi.get("expected_roi_pct"),
            dossier.get("roi_pct"),
        )
        quipu_knot = str(
            payload.get("quipu_knot")
            or raw_meta.get("quipu_knot")
            or p12_seal.get("quipu_knot")
            or p12_seal.get("knot_hash")
            or p12_seal.get("root_hash")
            or dossier.get("quipu_knot")
            or ""
        )
        markdown = str(payload.get("markdown") or "")
        return cls(
            idea_id=idea_id,
            title=title,
            domain=domain,
            verdict=verdict,
            mcda_base=mcda_base,
            roi_pct=roi_pct,
            quipu_knot=quipu_knot,
            markdown=markdown,
            dossier=dossier,
            kernel_metadata=raw_meta,
        )


@dataclass
class BatchDiamondResult:
    batch_id: str
    count: int
    mean_mcda: float
    portfolio_qd_score: float
    pass_count: int
    portfolio_ranking: list[dict[str, Any]]
    dossiers: list[IdeaDiamondResult]
    markdown: str = ""
    quipu_seal: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_response(cls, payload: dict[str, Any]) -> BatchDiamondResult:
        raw_batch = payload.get("batch")
        batch = _as_dict(raw_batch) if isinstance(raw_batch, dict) else dict(payload)
        raw_dossiers = batch.get("dossiers") or []
        dossiers = [
            item if isinstance(item, IdeaDiamondResult) else IdeaDiamondResult.from_response(item)
            for item in raw_dossiers
            if isinstance(item, (dict, IdeaDiamondResult))
        ]
        ranking_raw = batch.get("portfolio_ranking") or []
        ranking = [dict(r) for r in ranking_raw if isinstance(r, dict)]
        quipu_seal = _as_dict(batch.get("quipu_seal"))
        return cls(
            batch_id=str(batch.get("batch_id") or "CORTEX-BATCH-001"),
            count=int(batch.get("count", len(dossiers))),
            mean_mcda=float(batch.get("mean_mcda", 0.0)),
            portfolio_qd_score=float(batch.get("portfolio_qd_score", 0.0)),
            pass_count=int(batch.get("pass_count", 0)),
            portfolio_ranking=ranking,
            dossiers=dossiers,
            markdown=str(payload.get("markdown") or batch.get("markdown") or ""),
            quipu_seal=quipu_seal,
        )


@dataclass(frozen=True)
class OperadCapsule:
    schema: str
    format: str
    version: str
    capsule_id: str
    domain: str
    max_taint: TaintLevel
    nodes: list[dict[str, Any]]
    wires: list[dict[str, Any]]
    metadata: dict[str, Any]
    attestation: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "format": self.format,
            "version": self.version,
            "capsule_id": self.capsule_id,
            "domain": self.domain,
            "max_taint": self.max_taint.value,
            "nodes": [dict(n) for n in self.nodes],
            "wires": [dict(w) for w in self.wires],
            "metadata": dict(self.metadata),
            "attestation": dict(self.attestation),
        }


@dataclass(frozen=True)
class MveSuiteReport:
    ok: bool
    verdict: str
    probes: dict[str, dict[str, Any]]
    omni_epic: dict[str, Any]
    quipu_seal: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Single-line cat_sort_uniq-safe note codecs
# ---------------------------------------------------------------------------


def _clean_field(value: str) -> str:
    return (
        value.replace("\x00", " ").replace("\r", " ").replace("\n", " ").replace("|", "/").strip()
    )


def _validate_note_input(line: str, prefix: str) -> list[str]:
    if "\n" in line or "\r" in line or "\x00" in line:
        raise ValueError("Note line must not contain embedded newlines or null bytes")
    stripped = line.strip()
    if not stripped.startswith(prefix):
        raise ValueError(f"Expected note prefix '{prefix}', got: {stripped[:16]!r}")
    return stripped.split("|")


def _parse_kv_fields(parts: list[str]) -> dict[str, str]:
    kv: dict[str, str] = {}
    for part in parts:
        if "=" not in part:
            raise ValueError(f"Malformed key=value field: {part!r}")
        k, v = part.split("=", 1)
        kv[k] = v
    return kv


def _require_kv(kv: dict[str, str], key: str, line: str) -> str:
    val = kv.get(key)
    if val is None:
        raise ValueError(f"Missing required field {key!r} in note: {line!r}")
    return val


def _parse_finite_float(raw: str, key: str, line: str) -> float:
    val = float(raw)
    if not math.isfinite(val):
        raise ValueError(f"Non-finite float for {key!r} in note: {line!r}")
    return val


def encode_tunnel_note(edge: TunnelEdge) -> str:
    src = _clean_field(edge.src_sha)
    dst = _clean_field(edge.dst_sha)
    boundary = _clean_field(edge.boundary_object)
    created = _clean_field(edge.created_at)
    direction = _clean_field(edge.direction or "bi")
    return (
        f"T:{src}<->{dst}|{edge.hall.value}|{boundary}"
        f"|w={edge.weight:.6g}|dir={direction}"
        f"|tier={edge.epistemic_tier.value}|pheromone={edge.pheromone:.6g}"
        f"|created={created}"
    )


def decode_tunnel_note(line: str) -> TunnelEdge:
    parts = _validate_note_input(line, "T:")
    if len(parts) < 7 or "<->" not in parts[0]:
        raise ValueError(f"Invalid tunnel note format: {line!r}")
    pair = parts[0][2:]
    src_sha, dst_sha = pair.split("<->", 1)
    hall = HallType(parts[1])
    boundary = parts[2]
    kv = _parse_kv_fields(parts[3:])
    return TunnelEdge(
        src_sha=src_sha,
        dst_sha=dst_sha,
        hall=hall,
        boundary_object=boundary,
        weight=_parse_finite_float(_require_kv(kv, "w", line), "w", line),
        direction=kv.get("dir", "bi"),
        epistemic_tier=EpistemicTier(kv.get("tier", "verified")),
        pheromone=_parse_finite_float(kv.get("pheromone", "1.0"), "pheromone", line),
        created_at=kv.get("created", ""),
    )


def encode_fsrs_note(state: FSRSState) -> str:
    sha = _clean_field(state.sha)
    last = _clean_field(state.last_review)
    return (
        f"F:{sha}|D={state.difficulty:.6g}|S={state.stability:.6g}"
        f"|reps={state.reps}|lapses={state.lapses}|last={last}"
        f"|r_target={state.target_retention:.6g}"
    )


def decode_fsrs_note(line: str) -> FSRSState:
    parts = _validate_note_input(line, "F:")
    if len(parts) < 7:
        raise ValueError(f"Invalid FSRS note format: {line!r}")
    sha = parts[0][2:]
    kv = _parse_kv_fields(parts[1:])
    return FSRSState(
        sha=sha,
        difficulty=_parse_finite_float(_require_kv(kv, "D", line), "D", line),
        stability=_parse_finite_float(_require_kv(kv, "S", line), "S", line),
        reps=int(_require_kv(kv, "reps", line)),
        lapses=int(_require_kv(kv, "lapses", line)),
        last_review=kv.get("last", ""),
        target_retention=_parse_finite_float(kv.get("r_target", "0.9"), "r_target", line),
    )


def encode_bitemporal_note(triple: BitemporalTriple, *, note_sha: str = "") -> str:
    _ = note_sha
    subj = _clean_field(triple.subject)
    pred = _clean_field(triple.predicate)
    obj = _clean_field(triple.obj)
    vf = _clean_field(triple.valid_from)
    vt = _clean_field(triple.valid_to) if triple.valid_to is not None else "null"
    sup = _clean_field(triple.superseded_by) if triple.superseded_by is not None else "null"
    tx_at = _clean_field(triple.tx_at)
    return f"B:{subj}|{pred}|{obj}|valid_from={vf}|valid_to={vt}|superseded_by={sup}|tx_at={tx_at}"


def decode_bitemporal_note(line: str, *, note_sha: str = "") -> BitemporalTriple:
    parts = _validate_note_input(line, "B:")
    if len(parts) < 7:
        raise ValueError(f"Invalid bitemporal note format: {line!r}")
    subj = parts[0][2:]
    pred = parts[1]
    obj = parts[2]
    kv = _parse_kv_fields(parts[3:])
    raw_vt = kv.get("valid_to", "null")
    raw_sup = kv.get("superseded_by", "null")
    return BitemporalTriple(
        subject=subj,
        predicate=pred,
        obj=obj,
        valid_from=_require_kv(kv, "valid_from", line),
        valid_to=None if raw_vt in ("", "null", "None") else raw_vt,
        superseded_by=None if raw_sup in ("", "null", "None") else raw_sup,
        tx_at=kv.get("tx_at", ""),
        note_sha=note_sha,
    )


def encode_epigenetic_note(mark: EpigeneticMark) -> str:
    sha = _clean_field(mark.sha)
    slot = _clean_field(mark.slot_tag)
    ts = _clean_field(mark.updated_at)
    return f"E:{sha}|state={mark.state.value}|slot={slot}|w={mark.weight:.6g}|ts={ts}"


def decode_epigenetic_note(line: str) -> EpigeneticMark:
    parts = _validate_note_input(line, "E:")
    if len(parts) < 5:
        raise ValueError(f"Invalid epigenetic note format: {line!r}")
    sha = parts[0][2:]
    kv = _parse_kv_fields(parts[1:])
    return EpigeneticMark(
        sha=sha,
        state=EpigeneticState(_require_kv(kv, "state", line)),
        slot_tag=kv.get("slot", "global"),
        weight=_parse_finite_float(kv.get("w", "1.0"), "w", line),
        updated_at=kv.get("ts", ""),
    )


def encode_zeigarnik_note(loop: ZeigarnikLoop) -> str:
    sha = _clean_field(loop.sha)
    ts = _clean_field(loop.updated_at)
    return (
        f"Z:{sha}|status={loop.status.value}|tension={loop.tension:.6g}"
        f"|mismatch={loop.schema_mismatch}|ts={ts}"
    )


def decode_zeigarnik_note(line: str) -> ZeigarnikLoop:
    parts = _validate_note_input(line, "Z:")
    if len(parts) < 5:
        raise ValueError(f"Invalid zeigarnik note format: {line!r}")
    sha = parts[0][2:]
    kv = _parse_kv_fields(parts[1:])
    return ZeigarnikLoop(
        sha=sha,
        status=ZeigarnikStatus(_require_kv(kv, "status", line)),
        tension=_parse_finite_float(kv.get("tension", "0.5"), "tension", line),
        schema_mismatch=int(kv.get("mismatch", "0")),
        updated_at=kv.get("ts", ""),
    )


def encode_pheromone_note(src_sha: str, dst_sha: str, tau: float, hits: int, last_hit: str) -> str:
    src = _clean_field(src_sha)
    dst = _clean_field(dst_sha)
    last = _clean_field(last_hit)
    return f"P:{src}<->{dst}|tau={tau:.6g}|hits={hits}|last={last}"


def decode_pheromone_note(line: str) -> tuple[str, str, float, int, str]:
    parts = _validate_note_input(line, "P:")
    if len(parts) < 4 or "<->" not in parts[0]:
        raise ValueError(f"Invalid pheromone note format: {line!r}")
    src_sha, dst_sha = parts[0][2:].split("<->", 1)
    kv = _parse_kv_fields(parts[1:])
    return (
        src_sha,
        dst_sha,
        _parse_finite_float(_require_kv(kv, "tau", line), "tau", line),
        int(_require_kv(kv, "hits", line)),
        kv.get("last", ""),
    )


def encode_wunderkammer_note(anomaly: WunderkammerAnomaly) -> str:
    sha = _clean_field(anomaly.sha)
    paradigm = _clean_field(anomaly.paradigm)
    status = _clean_field(anomaly.status)
    domain = _clean_field(anomaly.domain)
    summary = _clean_field(anomaly.summary)
    ts = _clean_field(anomaly.created_at)
    return (
        f"W:{sha}|paradigm={paradigm}|weight={anomaly.weight:.6g}"
        f"|status={status}|domain={domain}|summary={summary}|ts={ts}"
    )


def decode_wunderkammer_note(line: str) -> WunderkammerAnomaly:
    parts = _validate_note_input(line, "W:")
    if len(parts) < 6:
        raise ValueError(f"Invalid wunderkammer note format: {line!r}")
    sha = parts[0][2:]
    kv = _parse_kv_fields(parts[1:])
    return WunderkammerAnomaly(
        sha=sha,
        paradigm=_require_kv(kv, "paradigm", line),
        weight=_parse_finite_float(_require_kv(kv, "weight", line), "weight", line),
        status=_require_kv(kv, "status", line),
        domain=_require_kv(kv, "domain", line),
        summary=kv.get("summary", ""),
        created_at=kv.get("ts", ""),
    )
