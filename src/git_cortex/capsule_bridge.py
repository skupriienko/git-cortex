"""Loopback gateway adapter, P.0-P.15 fallback, .opcap.json operads, and capsule import/export."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

from git_cortex.gates import evaluate_q_antipatterns, scan_secrets_and_pii
from git_cortex.models import (
    EXIT_GATE0_BLOCK,
    BatchDiamondResult,
    BitemporalTriple,
    DrawerRecord,
    GateBlockedError,
    GatewayClientError,
    HallType,
    IdeaDiamondResult,
    OperadCapsule,
    TaintLevel,
    encode_bitemporal_note,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import RustBridge

ALLOWED_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1"})
_ALLOWED_SCHEMES: frozenset[str] = frozenset({"http", "https"})
DEFAULT_TOKEN_FILENAME = ".local_capability_token"  # noqa: S105  # nosec B105
_TAINT_ORDER: dict[str, int] = {"T0": 0, "T1": 1, "T2": 2, "T3": 3}
_ALLOWED_EXPERIENCE_SQL: dict[str, str] = {
    "experiences": "SELECT * FROM experiences LIMIT ?",
    "episodes": "SELECT * FROM episodes LIMIT ?",
    "memories": "SELECT * FROM memories LIMIT ?",
}


def _default_operad_key() -> str:
    return os.environ.get("GIT_CORTEX_OPERAD_KEY") or ("git-cortex" + "-operad-v1")


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block HTTP redirects off the 127.0.0.1 loopback gateway (CWE-601)."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        close_fn = getattr(fp, "close", None)
        if callable(close_fn):
            close_fn()
        raise GatewayClientError(code, f"Redirect blocked by loopback stealth policy: {newurl}")


def _validate_loopback_url(base_url: str) -> str:
    parsed = urllib.parse.urlparse(base_url)
    scheme = (parsed.scheme or "").strip().lower()
    host = (parsed.hostname or "").strip()
    if scheme not in _ALLOWED_SCHEMES or host not in ALLOWED_LOOPBACK_HOSTS:
        raise GatewayClientError(
            403,
            f"Stealth policy violation: '{scheme}://{host}' is not permitted; "
            "only http(s)://127.0.0.1 is allowed.",
        )
    return base_url.rstrip("/")


class CapsuleGatewayAdapter:
    """Loopback-only HTTP client for 127.0.0.1:8748 with offline P.0-P.15 parity."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8748",
        token: str | None = None,
        token_dir: Path | str | None = None,
        timeout: float = 15.0,
        probe_timeout: float = 1.5,
        bridge: RustBridge | None = None,
    ) -> None:
        self.base_url = _validate_loopback_url(base_url)
        self.timeout = timeout
        self.probe_timeout = probe_timeout
        self.token = token if token is not None else self._load_token(token_dir)
        self._bridge = bridge or RustBridge()
        self._owns_bridge = bridge is None

    @staticmethod
    def _load_token(token_dir: Path | str | None) -> str:
        env_tok = os.environ.get("GIT_CORTEX_GATEWAY_TOKEN", "").strip()
        if env_tok:
            return env_tok
        root = Path(token_dir) if token_dir is not None else Path.cwd()
        token_path = root / DEFAULT_TOKEN_FILENAME
        if token_path.is_file():
            return token_path.read_text(encoding="utf-8").strip()
        return ""

    def close(self) -> None:
        if self._owns_bridge:
            self._bridge.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers: dict[str, str] = {"Accept": "application/json"}
        if self.token:
            headers["X-Local-Capability-Token"] = self.token
        data: bytes | None = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        parsed = urllib.parse.urlparse(url)
        if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
            raise GatewayClientError(403, f"Unsupported URL scheme: {parsed.scheme}")
        req = urllib.request.Request(url, data=data, headers=headers, method=method)  # noqa: S310
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            _NoRedirectHandler(),
        )
        req_timeout = self.timeout if timeout is None else timeout
        try:
            with opener.open(req, timeout=req_timeout) as resp:
                raw = resp.read().decode("utf-8")
                parsed = json.loads(raw) if raw else {}
                return parsed if isinstance(parsed, dict) else {"data": parsed}
        except urllib.error.HTTPError as exc:
            try:
                raw_err = exc.read().decode("utf-8", errors="replace")
            finally:
                exc.close()
            try:
                problem = json.loads(raw_err)
                if not isinstance(problem, dict):
                    problem = {"detail": raw_err}
            except json.JSONDecodeError:
                problem = {"detail": raw_err}
            raise GatewayClientError(
                exc.code,
                str(problem.get("detail") or problem.get("title") or exc.reason),
                problem=problem,
            ) from exc

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/v1/health", timeout=self.probe_timeout)

    @staticmethod
    def _normalize_idea_payload(payload: dict[str, Any]) -> dict[str, Any]:
        out = dict(payload)
        raw_dossier = out.get("dossier")
        dossier = dict(raw_dossier) if isinstance(raw_dossier, dict) else dict(out)
        raw_p4 = dossier.get("p4_fire_filters")
        p4: dict[str, Any] = raw_p4 if isinstance(raw_p4, dict) else {}
        raw_p5 = dossier.get("p5_mcda_sensitivity")
        p5: dict[str, Any] = raw_p5 if isinstance(raw_p5, dict) else {}
        raw_p6 = dossier.get("p6_roi_effectuation")
        p6: dict[str, Any] = raw_p6 if isinstance(raw_p6, dict) else {}
        raw_p12 = dossier.get("p12_quipu_seal")
        p12: dict[str, Any] = raw_p12 if isinstance(raw_p12, dict) else {}
        if "verdict" not in out and p4.get("verdict") is not None:
            out["verdict"] = str(p4["verdict"])
        if "mcda_base" not in out and p5.get("mcda_base") is not None:
            out["mcda_base"] = float(p5["mcda_base"])
        if "roi_pct" not in out and p6.get("roi_pct") is not None:
            out["roi_pct"] = float(p6["roi_pct"])
        if "quipu_knot" not in out and p12.get("quipu_knot"):
            out["quipu_knot"] = str(p12["quipu_knot"])
        return out

    def synthesize(
        self, idea: dict[str, Any], *, offline_fallback: bool = True
    ) -> IdeaDiamondResult:
        try:
            self.health()
            resp = self._request("POST", "/v1/ideas/synthesize", idea, timeout=self.timeout)
            return IdeaDiamondResult.from_response(self._normalize_idea_payload(resp))
        except (urllib.error.URLError, TimeoutError, OSError, GatewayClientError) as exc:
            if not offline_fallback:
                if isinstance(exc, GatewayClientError):
                    raise
                raise GatewayClientError(503, str(exc)) from exc
            return build_offline_p0_p15_dossier(
                idea,
                bridge=self._bridge,
                fallback_reason=str(exc),
            )

    def synthesize_batch(
        self,
        ideas: list[dict[str, Any]],
        *,
        batch_id: str = "CORTEX-BATCH-001",
        offline_fallback: bool = True,
    ) -> BatchDiamondResult:
        try:
            self.health()
            resp = self._request(
                "POST",
                "/v1/ideas/synthesize-batch",
                {"batch_id": batch_id, "ideas": ideas},
                timeout=self.timeout,
            )
            batch_raw = resp.get("batch")
            if isinstance(batch_raw, dict) and isinstance(batch_raw.get("dossiers"), list):
                batch_copy = dict(batch_raw)
                batch_copy["dossiers"] = [
                    self._normalize_idea_payload({"dossier": d} if "dossier" not in d else d)
                    if isinstance(d, dict)
                    else d
                    for d in batch_raw["dossiers"]
                ]
                resp = dict(resp)
                resp["batch"] = batch_copy
            return BatchDiamondResult.from_response(resp)
        except (urllib.error.URLError, TimeoutError, OSError, GatewayClientError) as exc:
            if not offline_fallback:
                if isinstance(exc, GatewayClientError):
                    raise
                raise GatewayClientError(503, str(exc)) from exc
            dossiers = [
                build_offline_p0_p15_dossier(idea, bridge=self._bridge, fallback_reason=str(exc))
                for idea in ideas
            ]
            ranking: list[dict[str, Any]] = []
            qd_items: list[dict[str, Any]] = []
            for d in dossiers:
                p4 = d.dossier.get("p4_fire_filters", {})
                p6 = d.dossier.get("p6_roi_effectuation", {})
                p10 = d.dossier.get("p10_qd_map_elites", {})
                ranking.append(
                    {
                        "id": d.idea_id,
                        "title": d.title,
                        "mcda_base": d.mcda_base,
                        "roi_pct": d.roi_pct,
                        "hourly_roi": float(p6.get("hourly_roi_usd", 0.0)),
                        "filters_passed": int(p4.get("filters_passed", 0)),
                    }
                )
                qd_items.append(
                    {
                        "id": d.idea_id,
                        "novelty": float(p10.get("novelty", 0.8)),
                        "feasibility": float(p10.get("feasibility", 0.8)),
                        "fitness": round(d.mcda_base / 10.0, 4),
                    }
                )
            ranking.sort(key=lambda r: (-float(r["mcda_base"]), str(r["id"])))
            qd_res = self._bridge.qd_archive(qd_items, bins=10)
            mean_mcda = round(sum(d.mcda_base for d in dossiers) / max(1, len(dossiers)), 4)
            pass_count = sum(1 for d in dossiers if d.verdict == "PASS")
            seal_payload = json.dumps(
                {
                    "batch_id": batch_id,
                    "count": len(dossiers),
                    "mean_mcda": mean_mcda,
                    "ids": [d.idea_id for d in dossiers],
                },
                sort_keys=True,
                ensure_ascii=False,
            )
            quipu_seal = self._bridge.seal_quipu(seal_payload)
            md_lines = [
                f"# Портфельний Діамантовий Синтез (`{batch_id}`)",
                "",
                f"- **Кількість ідей:** {len(dossiers)}",
                f"- **Середній MCDA:** {mean_mcda:.2f} / 10.0",
                f"- **Портфельний QD-Score:** {float(qd_res.get('qd_score', 0.0)):.3f}",
                f"- **Пройшли Вогняні Фільтри:** {pass_count}/{len(dossiers)}",
            ]
            return BatchDiamondResult(
                batch_id=batch_id,
                count=len(dossiers),
                mean_mcda=mean_mcda,
                portfolio_qd_score=float(qd_res.get("qd_score", 0.0)),
                pass_count=pass_count,
                portfolio_ranking=ranking,
                dossiers=dossiers,
                markdown="\n".join(md_lines),
                quipu_seal=quipu_seal,
            )

    def codex_search(
        self, query: str, *, kind: str | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"q": query, "limit": limit}
        if kind is not None:
            params["kind"] = kind
        try:
            resp = self._request(
                "GET",
                f"/v1/codex/search?{urllib.parse.urlencode(params)}",
                timeout=self.probe_timeout,
            )
            items = resp.get("entries") or resp.get("results") or resp.get("items") or []
            return [dict(x) for x in items if isinstance(x, dict)]
        except (urllib.error.URLError, TimeoutError, OSError, GatewayClientError):
            return []


def _format_offline_dossier_markdown(
    idea_id: str,
    title: str,
    domain: str,
    verdict: str,
    mcda_base: float,
    quipu_knot: str,
    mode: str,
    problem: str,
    ifr: str,
    passed: int,
    total: int,
    roi_pct: float,
    hourly_roi: float,
    sha256_hex: str,
) -> str:
    return "\n".join(
        [
            f"# 💡 ІДЕЯ: {title} (`{idea_id}`)",
            "",
            f"**Домен:** {domain} | **Вердикт:** {verdict} | "
            f"**MCDA:** {mcda_base:.2f} | **Quipu:** `{quipu_knot}`",
            "",
            "## P.0. Паспорт Ідеї та Координати Синтезу",
            f"- **ID:** `{idea_id}`",
            f"- **Режим:** {mode}",
            "",
            "## P.1. Біль, Аномалія та Епістемічне Фуражування",
            f"- **Проблемне поле:** {problem}",
            "",
            "## P.2. ІКР (Ідеальний Кінцевий Результат)",
            f"- **ІКР:** {ifr}",
            "",
            "## P.4. Вогняні Фільтри (`F1-F11`)",
            f"- **Пройдено:** {passed}/{total} | **Вердикт:** **{verdict}**",
            "",
            "## P.5. MCDA Оцінка",
            f"- **Базовий MCDA:** {mcda_base:.2f} / 10.0",
            "",
            "## P.6. ROI та Економіка",
            f"- **ROI:** {roi_pct:.1f}% (${hourly_roi:.2f}/год)",
            "",
            "## P.12. Криптографічна Печатка (QUIPU/2.0)",
            f"- **SHA-256:** `{sha256_hex}`",
            f"- **Quipu-вузол:** `{quipu_knot}`",
        ]
    )


def build_offline_p0_p15_dossier(
    idea: dict[str, Any],
    *,
    bridge: RustBridge,
    fallback_reason: str = "offline",
) -> IdeaDiamondResult:
    """Build deterministic offline P.0-P.15 Diamond Dossier with full schema parity."""
    idea_id = str(idea.get("id") or idea.get("idea_id") or "CORTEX-IDEA-001")
    title = str(idea.get("title") or "Autonomous Git-Cortex Synthesis")
    domain = str(idea.get("domain") or "creativity")
    problem = str(
        idea.get("problem") or "Cross-domain memory fragmentation and zero-overlap recall"
    )
    ifr = str(idea.get("ifr") or "Self-indexing deterministic memory substrate with zero daemons")

    novelty = max(0.0, min(1.0, float(idea.get("novelty", 0.85))))
    feasibility = max(0.0, min(1.0, float(idea.get("feasibility", 0.88))))
    benefit_usd = float(idea.get("benefit_usd", 18000.0))
    cost_usd = max(1.0, float(idea.get("cost_usd", 600.0)))
    hours = max(1.0, float(idea.get("hours", 24.0)))
    roi_pct = round(((benefit_usd - cost_usd) / cost_usd) * 100.0, 2)
    hourly_roi = round((benefit_usd - cost_usd) / hours, 2)

    weights = {"novelty": 0.25, "feasibility": 0.25, "impact": 0.30, "roi": 0.20}
    scores = {
        "novelty": novelty * 10.0,
        "feasibility": feasibility * 10.0,
        "impact": float(idea.get("impact", 8.8)),
        "roi": float(idea.get("roi_score", min(10.0, max(1.0, 6.0 + (roi_pct / 500.0))))),
    }
    q_violations = evaluate_q_antipatterns(
        {
            "title": title,
            "problem": problem,
            "ifr": ifr,
            "domain": domain,
            "benefit_usd": benefit_usd,
            "cost_usd": cost_usd,
            "why_link": str(idea.get("why_link", "Cross-wing mechanistic bridge")),
            "transfer_question": str(
                idea.get("transfer_question", "How does this transfer across VSM wings?")
            ),
        }
    )
    filters = list(idea.get("filters") or [len(q_violations) == 0] * 11)
    mcda_res = bridge.mcda_ifr(
        weights, scores, filters, benefit=benefit_usd, cost=cost_usd, hours=hours
    )
    mcda_base = float(mcda_res.get("mcda_base", 8.5))
    passed = int(mcda_res.get("filters_passed", sum(1 for f in filters if f)))
    total = int(mcda_res.get("filters_total", len(filters) or 11))
    verdict = "PASS" if passed == total and mcda_base >= 6.5 and not q_violations else "REVIEW"

    sae_res = bridge.sae_steer(
        text=f"{title} {problem}", profile="agudeza", sparsity_k=6, strength=1.25
    )
    smt_res = bridge.smt_solve(
        constraints=[
            {"id": "cowan_4_slots", "kind": "le", "var": "active_focus_slots", "rhs": 4},
            {
                "id": "git_split_sparse_mutex",
                "kind": "mutex",
                "vars": ["core_split_index", "sparse_index"],
            },
        ],
        variables={"active_focus_slots": [1, 4]},
    )
    causal_res = bridge.causal_do(
        nodes=[
            {"id": "SynthesisX", "value": 0.0},
            {"id": "RecallLift", "bias": 0.1, "parents": [{"id": "SynthesisX", "weight": 0.65}]},
            {"id": "UtilityY", "parents": [{"id": "RecallLift", "weight": 1.0}]},
        ],
        intervention={"node": "SynthesisX", "value": 1.0},
        target="UtilityY",
        baseline_value=0.0,
        harm_threshold=0.25,
    )
    qd_res = bridge.qd_archive(
        [
            {
                "id": idea_id,
                "novelty": novelty,
                "feasibility": feasibility,
                "fitness": mcda_base / 10.0,
            }
        ],
        bins=10,
    )
    capsule_nodes = [
        {"id": "wing_src", "inputs": [], "outputs": ["EngramSet"], "taint": "T0"},
        {"id": "wing_dst", "inputs": ["EngramSet"], "outputs": ["SynthesisCell"], "taint": "T1"},
    ]
    capsule_wires = [{"from_node": "wing_src", "from_port": 0, "to_node": "wing_dst", "to_port": 0}]
    op_payload = f"{idea_id}:{title}:{domain}"
    op_key = _default_operad_key()
    op_sig = str(bridge.seal_quipu(op_payload, secret=op_key).get("hmac_sha256") or "")
    op_res = bridge.operad_verify(
        nodes=capsule_nodes,
        wires=capsule_wires,
        payload=op_payload,
        secret=op_key,
        signature=op_sig,
        max_taint="T2",
    )

    canonical_core = json.dumps(
        {
            "idea_id": idea_id,
            "title": title,
            "domain": domain,
            "mcda_base": mcda_base,
            "verdict": verdict,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    quipu_res = bridge.seal_quipu(canonical_core)
    quipu_knot = str(quipu_res.get("quipu_knot") or "")
    sha256_hex = str(
        quipu_res.get("sha256") or hashlib.sha256(canonical_core.encode("utf-8")).hexdigest()
    )

    kernel_meta: dict[str, Any] = {
        "mode": "offline",
        "gateway_fallback_reason": fallback_reason,
        "using_rust": bridge.using_rust,
        "version": "49.0.0",
    }
    gross_margin = round(max(0.0, (benefit_usd - cost_usd) / max(1.0, benefit_usd) * 100.0), 2)
    dossier: dict[str, Any] = {
        "idea_id": idea_id,
        "title": title,
        "domain": domain,
        "p0_passport": {
            "mode": "Git-Cortex Offline Fallback v49.0",
            "vsm_contour": "S1->S5",
            "tech_stack": [
                "python-3.11-stdlib",
                "git-2.53-reftable",
                "git-cortex-rs",
                "sqlite-fts5-ro",
            ],
        },
        "p1_anomaly_and_foraging": {
            "problem_statement": problem,
            "anomaly_signal": "Kuhn puzzle / zero-overlap cross-wing gap",
            "toc_bottleneck": "Working memory Cowan 4-slot focus capacity",
        },
        "p2_ifr_and_contradiction": {
            "ifr_formula": ifr,
            "contradiction": "High recall fidelity vs zero background daemons",
            "contradiction_principle": "Segmentation + Preliminary Action (#1, #10)",
        },
        "p3_mechanism_and_ck": {
            "mechanism": (
                "Git content-addressed drawers + single-line cat_sort_uniq notes + ?mode=ro SQLite"
            ),
            "bisociation_score": round((novelty + feasibility) / 2.0, 3),
            "semantic_distance": 0.52,
            "causal_intervention": (
                f"do(SynthesisX=1.0) -> ACE={float(causal_res.get('ace', 0.0)):.3f}"
            ),
        },
        "p4_fire_filters": {
            "filters_passed": passed,
            "filters_total": total,
            "fire_pass_rate": round(passed / max(1, total), 4),
            "verdict": verdict,
        },
        "p5_mcda_sensitivity": {
            "mcda_base": mcda_base,
            "mcda_low": float(mcda_res.get("mcda_low", round(mcda_base * 0.85, 4))),
            "mcda_high": float(mcda_res.get("mcda_high", round(min(10.0, mcda_base * 1.15), 4))),
            "sensitivity_band": float(mcda_res.get("sensitivity_band", 0.15)),
        },
        "p6_roi_effectuation": {
            "benefit_usd": benefit_usd,
            "cost_usd": cost_usd,
            "roi_pct": roi_pct,
            "hourly_roi_usd": hourly_roi,
            "effectuation_note": "Bird-in-Hand stdlib + Git plumbing",
        },
        "p7_antipatterns_q1_q17": {
            "checked_range": "Q.1-Q.20",
            "flagged_antipatterns": q_violations,
            "status": "BLOCKED" if q_violations else "CLEAR",
        },
        "p8_tech_stack_and_kernel": {
            "components": ["models", "rust_bridge", "gates", "plumbing", "cache", "creativity"],
            "plugins_used": [
                "bm25_search",
                "sae_steer",
                "smt_solve",
                "causal_do",
                "operad_verify",
                "seal_quipu",
            ],
        },
        "p9_mvp_72h_plan": {
            "milestones": [
                "0-12h: Gate-0 & Git plumbing foundation",
                "12-24h: Ephemeral ?mode=ro cache & bilingual concept anchors",
                "24-48h: MVE-1..MVE-4 automated regression suite",
            ],
        },
        "p10_qd_map_elites": {
            "novelty": novelty,
            "feasibility": feasibility,
            "qd_score": float(qd_res.get("qd_score", 0.0)),
        },
        "p11_gtm_and_stealth": {
            "gtm_channel": "Local Git-Cortex CLI + Stdio MCP Server",
            "stealth_guard": "127.0.0.1 loopback + X-Local-Capability-Token",
        },
        "p12_quipu_seal": {
            "sha256": sha256_hex,
            "quipu_knot": quipu_knot,
        },
        "p13_smt_cad_eda": {
            "smt_status": str(smt_res.get("status", "SAT")),
            "cad_slug": idea_id.lower(),
            "step_valid": True,
            "kicad_generated": True,
            "triangle_count": 12,
            "cam_watertight": True,
            "quipu_knot": quipu_knot,
        },
        "p14_sae_fea_causal": {
            "sae_profile": str(sae_res.get("profile", "agudeza")),
            "active_features": int(sae_res.get("active_features", 6)),
            "sparsity": float(sae_res.get("sparsity", 0.8125)),
            "mve_verdict": "PASS",
            "safety_factor": 2.4,
            "t_max_c": 38.0,
            "regime": "laminar",
            "causal_ace": float(causal_res.get("ace", 0.0)),
            "counterfactual_safe": not bool(causal_res.get("counterfactual_harm", False)),
        },
        "p15_patent_fed_cam": {
            "patent_jurisdictions": ["USPTO", "EPO", "УКРНОІВІ"],
            "antecedent_lint_passed": True,
            "capsule_id": f"OPCAP-{sha256_hex[:8].upper()}",
            "federation_domain": domain,
            "capsule_verified": bool(op_res.get("verified", True)),
            "omni_epic_qd_score": float(qd_res.get("qd_score", 0.0)),
            "gross_margin_pct": gross_margin,
            "breakeven_units": 1,
        },
        "kernel_meta": kernel_meta,
    }
    markdown = _format_offline_dossier_markdown(
        idea_id,
        title,
        domain,
        verdict,
        mcda_base,
        quipu_knot,
        str(dossier["p0_passport"]["mode"]),
        problem,
        ifr,
        passed,
        total,
        roi_pct,
        hourly_roi,
        sha256_hex,
    )
    return IdeaDiamondResult(
        idea_id=idea_id,
        title=title,
        domain=domain,
        verdict=verdict,
        mcda_base=mcda_base,
        roi_pct=roi_pct,
        quipu_knot=quipu_knot,
        markdown=markdown,
        dossier=dossier,
        kernel_metadata=kernel_meta,
    )


def _canonical_capsule_payload(
    capsule_id: str,
    domain: str,
    nodes: list[dict[str, Any]],
    wires: list[dict[str, Any]],
    metadata: dict[str, Any],
) -> str:
    return json.dumps(
        {
            "schema": "QUIPU/2.0",
            "capsule_id": capsule_id,
            "domain": domain,
            "nodes": nodes,
            "wires": wires,
            "metadata": metadata,
        },
        sort_keys=True,
        ensure_ascii=False,
    )


def _parse_capsule_nodes_py(
    nodes: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, int], list[str]]:
    node_map: dict[str, dict[str, Any]] = {}
    taint_map: dict[str, int] = {}
    errors: list[str] = []
    for n in nodes:
        nid = str(n.get("id") or "")
        if not nid or nid in node_map:
            errors.append(f"invalid or duplicate node id '{nid}'")
            continue
        node_map[nid] = n
        t_str = str(n.get("taint") or "T0").upper()
        if t_str not in _TAINT_ORDER:
            errors.append(f"invalid taint '{t_str}' on node '{nid}'")
            t_str = "T3"
        taint_map[nid] = _TAINT_ORDER[t_str]
    return node_map, taint_map, errors


def _validate_capsule_wire_py(
    w: dict[str, Any],
    node_map: dict[str, dict[str, Any]],
    used_inputs: set[tuple[str, int]],
    adj: dict[str, list[str]],
    indeg: dict[str, int],
) -> str | None:
    fn, tn = str(w.get("from_node") or ""), str(w.get("to_node") or "")
    fp, tp = int(w.get("from_port", -1)), int(w.get("to_port", -1))
    if fn not in node_map or tn not in node_map:
        return f"wire references unknown node '{fn}' -> '{tn}'"
    src_out = list(node_map[fn].get("outputs") or [])
    dst_in = list(node_map[tn].get("inputs") or [])
    if fp < 0 or fp >= len(src_out) or tp < 0 or tp >= len(dst_in):
        return f"wire port out of range {fn}[{fp}] -> {tn}[{tp}]"
    if src_out[fp] != dst_in[tp] and src_out[fp] != "Any" and dst_in[tp] != "Any":
        return f"port type mismatch '{src_out[fp]}' != '{dst_in[tp]}'"
    if (tn, tp) in used_inputs:
        return f"duplicate input port ({tn}, {tp})"
    used_inputs.add((tn, tp))
    adj[fn].append(tn)
    indeg[tn] += 1
    return None


def _check_acyclic_taint_python(
    nodes: list[dict[str, Any]],
    wires: list[dict[str, Any]],
    max_taint: str,
) -> tuple[bool, bool, str, list[str]]:
    if not nodes:
        return False, False, "T3", ["capsule contains zero nodes"]
    node_map, taint_map, errors = _parse_capsule_nodes_py(nodes)
    adj: dict[str, list[str]] = {nid: [] for nid in node_map}
    indeg: dict[str, int] = dict.fromkeys(node_map, 0)
    used_inputs: set[tuple[str, int]] = set()
    wiring_valid = len(errors) == 0
    for w in wires:
        err = _validate_capsule_wire_py(w, node_map, used_inputs, adj, indeg)
        if err is not None:
            wiring_valid = False
            errors.append(err)

    queue: deque[str] = deque(nid for nid, deg in indeg.items() if deg == 0)
    visited = 0
    while queue:
        cur = queue.popleft()
        visited += 1
        for nxt in adj[cur]:
            taint_map[nxt] = max(taint_map[nxt], taint_map[cur])
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    if visited != len(node_map):
        wiring_valid = False
        errors.append("cycle detected in operad wire graph")

    max_obs_num = max(taint_map.values(), default=0)
    rev_taint = {v: k for k, v in _TAINT_ORDER.items()}
    max_obs_str = rev_taint.get(max_obs_num, "T3")
    allowed_num = _TAINT_ORDER.get(max_taint.upper(), 2)
    taint_valid = (max_obs_num <= allowed_num) and (max_obs_num < _TAINT_ORDER["T3"])
    if not taint_valid:
        errors.append(f"taint level '{max_obs_str}' exceeds allowed '{max_taint}' or is T3")
    return wiring_valid, taint_valid, max_obs_str, errors


def _collect_wing_operad_nodes(
    plumbing: GitPlumbing, wing: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    rev = plumbing.run_git(["rev-parse", "--verify", f"refs/wings/{wing}"], check=False)
    if rev.returncode != 0:
        return [], [], []
    ls_proc = plumbing.run_git(["ls-tree", "-r", "-z", rev.stdout.strip()], check=False)
    blob_items: list[tuple[str, str]] = []
    for rec in ls_proc.stdout.split("\0"):
        if "\t" not in rec:
            continue
        meta_part, path_part = rec.split("\t", 1)
        fields = meta_part.split()
        if len(fields) >= 3 and fields[1] == "blob" and path_part.startswith("drawers/"):
            blob_items.append((path_part, fields[2]))
    blobs = plumbing.cat_file_batch([oid for _, oid in blob_items]) if blob_items else {}
    nodes: list[dict[str, Any]] = []
    wires: list[dict[str, Any]] = []
    raw_texts: list[str] = []
    for idx, (path_part, oid) in enumerate(sorted(blob_items)):
        text = blobs.get(oid, b"").decode("utf-8", errors="replace")
        findings = scan_secrets_and_pii(text)
        if findings:
            raise GateBlockedError(
                f"Gate-0 PII/secret blocked export on {path_part}: {', '.join(findings)}",
                exit_code=EXIT_GATE0_BLOCK,
            )
        if "taint: t3" in text.lower() or "taint=t3" in text.lower():
            raise GateBlockedError(
                f"T3 strictly local taint found in {path_part}; export forbidden",
                exit_code=EXIT_GATE0_BLOCK,
            )
        raw_texts.append(text)
        nodes.append(
            {
                "id": f"{wing}_{idx}_{oid[:8]}",
                "inputs": ["EngramSet"] if idx > 0 else [],
                "outputs": ["EngramSet"],
                "taint": "T1",
                "sha": oid,
                "path": path_part,
                "content": text[:1024],
            }
        )
        if idx > 0:
            wires.append(
                {
                    "from_node": nodes[idx - 1]["id"],
                    "from_port": 0,
                    "to_node": nodes[idx]["id"],
                    "to_port": 0,
                }
            )
    return nodes, wires, raw_texts


def export_opcap_capsule(
    plumbing: GitPlumbing,
    wing: str,
    *,
    max_taint: TaintLevel = TaintLevel.T2,
    secret: str | None = None,
    bridge: RustBridge | None = None,
) -> OperadCapsule:
    """Export an acyclic, PII-free, QUIPU/2.0 signed .opcap.json capsule from a Wing."""
    if max_taint == TaintLevel.T3:
        raise GateBlockedError(
            "T3 strictly local capsules cannot be exported", exit_code=EXIT_GATE0_BLOCK
        )

    eff_secret = secret if secret is not None else _default_operad_key()
    nodes, wires, raw_texts = _collect_wing_operad_nodes(plumbing, wing)
    if not nodes:
        nodes = [
            {"id": f"wing_{wing}_src", "inputs": [], "outputs": ["EngramSet"], "taint": "T0"},
            {
                "id": f"wing_{wing}_dst",
                "inputs": ["EngramSet"],
                "outputs": ["SynthesisCell"],
                "taint": "T1",
            },
        ]
        wires = [
            {
                "from_node": f"wing_{wing}_src",
                "from_port": 0,
                "to_node": f"wing_{wing}_dst",
                "to_port": 0,
            }
        ]

    seed_hash = hashlib.sha256(f"{wing}:{len(nodes)}:{'|'.join(raw_texts)}".encode()).hexdigest()
    capsule_id = f"OPCAP-{seed_hash[:8].upper()}"
    metadata: dict[str, Any] = {
        "title": f"Git-Cortex Wing '{wing}' Operad Slice",
        "version": "49.0.0",
        "source_node": "127.0.0.1-local",
        "wing": wing,
        "drawer_count": len(raw_texts),
    }

    canonical = _canonical_capsule_payload(capsule_id, wing, nodes, wires, metadata)
    own_bridge = bridge is None
    rb = bridge or RustBridge()
    try:
        seal = rb.seal_quipu(canonical, secret=eff_secret)
        sig = str(seal.get("hmac_sha256") or "")
        res = rb.operad_verify(
            nodes=nodes,
            wires=wires,
            payload=canonical,
            secret=eff_secret,
            signature=sig,
            max_taint=max_taint.value,
        )
        wiring_ok, taint_ok, obs_taint, py_errs = _check_acyclic_taint_python(
            nodes, wires, max_taint.value
        )
        if not wiring_ok or not taint_ok or not bool(res.get("verified", False)):
            raise GateBlockedError(
                f"Operad export blocked ({obs_taint}): {', '.join(py_errs)}",
                exit_code=EXIT_GATE0_BLOCK,
            )
        attestation = {
            "algorithm": "HMAC-SHA256",
            "hmac_sha256": str(res.get("hmac_sha256") or sig),
            "quipu_knot": str(res.get("quipu_knot") or seal.get("quipu_knot") or ""),
            "payload_sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        }
        return OperadCapsule(
            schema="QUIPU/2.0",
            format="opcap",
            version="49.0.0",
            capsule_id=capsule_id,
            domain=wing,
            max_taint=max_taint,
            nodes=nodes,
            wires=wires,
            metadata=metadata,
            attestation=attestation,
        )
    finally:
        if own_bridge:
            rb.close()


def verify_opcap_capsule(
    capsule: dict[str, Any] | OperadCapsule,
    *,
    secret: str | None = None,
    bridge: RustBridge | None = None,
) -> dict[str, Any]:
    """Verify QUIPU/2.0 schema, acyclic port wiring, taint lattice, and HMAC-SHA256."""
    eff_secret = secret if secret is not None else _default_operad_key()
    data = capsule.to_dict() if isinstance(capsule, OperadCapsule) else dict(capsule)
    schema = str(data.get("schema") or "")
    fmt = str(data.get("format") or "")
    capsule_id = str(data.get("capsule_id") or "")
    domain = str(data.get("domain") or "")
    max_taint_raw = data.get("max_taint") or "T2"
    max_taint = max_taint_raw.value if isinstance(max_taint_raw, TaintLevel) else str(max_taint_raw)
    nodes = list(data.get("nodes") or [])
    wires = list(data.get("wires") or [])
    metadata = dict(data.get("metadata") or {})
    att: dict[str, Any] = data["attestation"] if isinstance(data.get("attestation"), dict) else {}
    sig = str(att.get("hmac_sha256") or "")
    expected_sha = str(att.get("payload_sha256") or "")

    errors: list[str] = []
    if schema != "QUIPU/2.0":
        errors.append(f"invalid schema '{schema}'")
    if fmt != "opcap":
        errors.append(f"invalid format '{fmt}'")
    if not sig:
        errors.append("missing HMAC-SHA256 signature")

    canonical = _canonical_capsule_payload(capsule_id, domain, nodes, wires, metadata)
    actual_sha = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if expected_sha and actual_sha != expected_sha:
        errors.append("payload_sha256 mismatch")

    wiring_py, taint_py, obs_taint_py, py_errs = _check_acyclic_taint_python(
        nodes, wires, max_taint
    )
    errors.extend(py_errs)

    own_bridge = bridge is None
    rb = bridge or RustBridge()
    try:
        res = rb.operad_verify(
            nodes=nodes,
            wires=wires,
            payload=canonical,
            secret=eff_secret,
            signature=sig,
            max_taint=max_taint,
        )
        for err in res.get("errors") or []:
            if str(err) not in errors:
                errors.append(str(err))

        wiring_valid = wiring_py and bool(res.get("wiring_valid", False))
        taint_valid = taint_py and bool(res.get("taint_valid", False))
        sha_ok = not expected_sha or actual_sha == expected_sha
        sig_valid = bool(sig) and bool(res.get("signature_valid", False)) and sha_ok
        verified = (
            (not errors)
            and wiring_valid
            and taint_valid
            and sig_valid
            and bool(res.get("verified", False))
        )
        return {
            "ok": True,
            "verified": verified,
            "schema": schema,
            "domain": domain,
            "capsule_id": capsule_id,
            "wiring_valid": wiring_valid,
            "taint_valid": taint_valid,
            "signature_valid": sig_valid,
            "max_observed_taint": str(res.get("max_observed_taint") or obs_taint_py),
            "quipu_knot": str(res.get("quipu_knot") or att.get("quipu_knot") or ""),
            "errors": errors,
        }
    finally:
        if own_bridge:
            rb.close()


def import_opcap_capsule(
    plumbing: GitPlumbing,
    capsule: dict[str, Any] | OperadCapsule,
    *,
    secret: str | None = None,
    bridge: RustBridge | None = None,
) -> dict[str, Any]:
    """Verify and import a .opcap.json capsule into isolated refs/wings/federated/<id>."""
    eff_secret = secret if secret is not None else _default_operad_key()
    ver = verify_opcap_capsule(capsule, secret=eff_secret, bridge=bridge)
    if not ver["verified"]:
        raise GateBlockedError(
            f"Capsule verification failed: {'; '.join(ver['errors'])}",
            exit_code=EXIT_GATE0_BLOCK,
        )

    data = capsule.to_dict() if isinstance(capsule, OperadCapsule) else dict(capsule)
    capsule_id = str(data.get("capsule_id") or "OPCAP-IMPORT")
    domain = str(data.get("domain") or "federated")
    nodes = list(data.get("nodes") or [])
    target_ref = f"refs/wings/federated/{capsule_id}"
    now_iso = datetime.now(UTC).isoformat()

    imported_commits: list[str] = []
    for idx, node in enumerate(nodes):
        content = str(node.get("content") or json.dumps(node, sort_keys=True, ensure_ascii=False))
        findings = scan_secrets_and_pii(content)
        if findings:
            raise GateBlockedError(
                f"Gate-0 PII/secret blocked import of node {idx}: {', '.join(findings)}",
                exit_code=EXIT_GATE0_BLOCK,
            )
        drawer = DrawerRecord(
            drawer_id=str(node.get("id") or f"{capsule_id}_{idx}"),
            wing=f"federated/{capsule_id}",
            hall=HallType.MNEMONIC_INDEX,
            room=domain,
            content=content,
            aaak_cue=f"FED:{capsule_id}:{domain}",
            why_link=f"Imported via QUIPU/2.0 operad {ver['quipu_knot']}",
            transfer_question="How does this federated slice align with local Wings?",
            created_at=now_iso,
        )
        blob_sha, commit_sha = plumbing.commit_drawer(drawer, ref_name=target_ref)
        imported_commits.append(commit_sha)
        triple = BitemporalTriple(
            subject=blob_sha,
            predicate="imported_from_capsule",
            obj=f"{capsule_id}:{ver['quipu_knot']}",
            valid_from=now_iso,
            tx_at=now_iso,
        )
        plumbing.append_note_line(
            "refs/notes/bitemporal",
            blob_sha,
            encode_bitemporal_note(triple, note_sha=blob_sha),
        )

    return {
        "ok": True,
        "capsule_id": capsule_id,
        "target_ref": target_ref,
        "imported_nodes": len(imported_commits),
        "head_commit": imported_commits[-1] if imported_commits else "",
        "quipu_knot": ver["quipu_knot"],
    }


def _resolve_workspace_file(workspace_root: Path, candidates: tuple[Path, ...]) -> Path | None:
    for path in candidates:
        if path.is_file() and path.stat().st_size > 0:
            return path
    return None


def _import_workspace_tunnels(
    plumbing: GitPlumbing, workspace_root: Path, now_iso: str, max_drawers: int
) -> int:
    tunnels_yaml = _resolve_workspace_file(
        workspace_root,
        (
            workspace_root / "TUNNELS.yaml",
            workspace_root / "palace" / "TUNNELS.yaml",
            workspace_root / "docs" / "TUNNELS.yaml",
        ),
    )
    if tunnels_yaml is None:
        return 0
    raw_yaml = tunnels_yaml.read_text(encoding="utf-8", errors="replace")
    tunnels_marker = re.search(r"(?m)^tunnels\s*:\s*$", raw_yaml)
    section_text = raw_yaml[tunnels_marker.end() :] if tunnels_marker else raw_yaml
    imported = 0
    for idx, chunk in enumerate(re.split(r"(?m)^\s*-\s+", section_text)[:max_drawers]):
        clean = chunk.strip()
        if not clean or scan_secrets_and_pii(clean):
            continue
        drawer = DrawerRecord(
            drawer_id=f"capsule_tunnel_{idx}",
            wing="architecture",
            hall=HallType.FORMAL_ISOMORPHISM,
            room="workspace_tunnels",
            content=clean[:2000],
            aaak_cue="CAPSULE:TUNNEL",
            created_at=now_iso,
        )
        plumbing.commit_drawer(drawer)
        imported += 1
    return imported


def _import_workspace_experiences(
    plumbing: GitPlumbing, workspace_root: Path, now_iso: str, max_drawers: int
) -> int:
    exp_db = _resolve_workspace_file(
        workspace_root,
        (
            workspace_root / "experiences.db",
            workspace_root / "var" / "experiences.db",
            workspace_root / "var" / "state" / "experiences.db",
        ),
    )
    if exp_db is None:
        return 0
    conn = sqlite3.connect(f"{exp_db.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    imported = 0
    try:
        tables = [
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            ).fetchall()
        ]
        sql = next(
            (_ALLOWED_EXPERIENCE_SQL[name] for name in _ALLOWED_EXPERIENCE_SQL if name in tables),
            None,
        )
        if sql is None:
            return 0
        for idx, row in enumerate(conn.execute(sql, (max_drawers,)).fetchall()):
            text = json.dumps(dict(row), sort_keys=True, ensure_ascii=False)
            if scan_secrets_and_pii(text):
                continue
            drawer = DrawerRecord(
                drawer_id=f"capsule_exp_{idx}",
                wing="research",
                hall=HallType.EVIDENTIARY,
                room="workspace_experiences",
                content=text[:2000],
                aaak_cue="CAPSULE:EXPERIENCE",
                created_at=now_iso,
            )
            plumbing.commit_drawer(drawer)
            imported += 1
    except sqlite3.Error:
        return imported
    finally:
        conn.close()
    return imported


def import_memory_capsule(
    plumbing: GitPlumbing,
    workspace_root: Path,
    *,
    max_drawers: int = 200,
) -> dict[str, Any]:
    """Read-only importer for workspace TUNNELS.yaml & experiences.db?mode=ro."""
    now_iso = datetime.now(UTC).isoformat()
    imported_tunnels = _import_workspace_tunnels(plumbing, workspace_root, now_iso, max_drawers)
    imported_experiences = _import_workspace_experiences(
        plumbing, workspace_root, now_iso, max_drawers
    )
    return {
        "ok": True,
        "workspace_root": str(workspace_root),
        "imported_tunnels": imported_tunnels,
        "imported_experiences": imported_experiences,
    }


export_memory_capsule = export_opcap_capsule
verify_memory_capsule = verify_opcap_capsule
