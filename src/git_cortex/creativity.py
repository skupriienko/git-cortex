"""DMN wandering, Llull-Bruno SAE collisions, PO grafts, Octopus, ECN gate, and Wunderkammer."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from git_cortex.cache import open_readonly_cache, query_hybrid_walk, resolve_cache_path
from git_cortex.capsule_bridge import CapsuleGatewayAdapter
from git_cortex.gates import (
    check_barbell_budget,
    evaluate_q_antipatterns,
    scan_secrets_and_pii,
)
from git_cortex.models import (
    BARBELL_MAX_SPECULATIVE_RATIO,
    BARBELL_MAX_WIP_GRAFTS,
    EXIT_FILTER_OR_CAUSAL_BLOCK,
    EXIT_GATE0_BLOCK,
    VSM_WINGS,
    CausalBlockError,
    GateBlockedError,
    IdeaDiamondResult,
    SAEProfile,
    SearchHit,
    WunderkammerAnomaly,
    decode_wunderkammer_note,
    encode_wunderkammer_note,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import RustBridge


def _cosine_distance(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 1.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 1.0
    cos_sim = max(-1.0, min(1.0, dot / (na * nb)))
    return max(0.0, 1.0 - cos_sim)


def _sae_profile_params(profile: SAEProfile) -> tuple[int, float]:
    if profile == SAEProfile.AGUDEZA:
        return 6, 1.25
    if profile == SAEProfile.VIA_NEGATIVA:
        return 5, 1.15
    return 7, 1.35


def run_dmn_wandering(
    repo_path: Path,
    seed_sha: str | None = None,
    *,
    hops: int = 2,
    profile: SAEProfile = SAEProfile.AGUDEZA,
    top_k: int = 8,
    bridge: RustBridge | None = None,
) -> list[SearchHit]:
    """Perform associative DMN wandering via 2-hop SAE-steered hybrid PPR walk."""
    query = "cross-domain synthesis anomaly mechanism"
    conn = open_readonly_cache(resolve_cache_path(repo_path))
    if conn is not None:
        try:
            if seed_sha:
                row = conn.execute(
                    "SELECT aaak_cue, content FROM drawers WHERE sha = ?",
                    (seed_sha,),
                ).fetchone()
                if row:
                    query = f"{row['aaak_cue']} {str(row['content'])[:160]}".strip() or query
            else:
                row = conn.execute(
                    "SELECT aaak_cue, content FROM drawers ORDER BY rowid DESC LIMIT 1"
                ).fetchone()
                if row:
                    query = f"{row['aaak_cue']} {str(row['content'])[:160]}".strip() or query
        finally:
            conn.close()

    return query_hybrid_walk(
        repo_path,
        query,
        seed_sha=seed_sha,
        hops=hops,
        top_k=top_k,
        sae_profile=profile,
        bridge=bridge,
    )


def _collect_wing_snippets_git(
    plumbing: GitPlumbing, wing: str, limit: int
) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    rev = plumbing.run_git(["rev-parse", "--verify", f"refs/wings/{wing}"], check=False)
    if rev.returncode != 0:
        return items
    ls_proc = plumbing.run_git(["ls-tree", "-r", "-z", rev.stdout.strip()], check=False)
    oids: list[str] = []
    for rec in ls_proc.stdout.split("\0"):
        if "\t" not in rec:
            continue
        meta_part, path_part = rec.split("\t", 1)
        fields = meta_part.split()
        if len(fields) >= 3 and fields[1] == "blob" and path_part.startswith("drawers/"):
            oids.append(fields[2])
            if len(oids) >= limit:
                break
    if oids:
        for oid, raw in plumbing.cat_file_batch(oids).items():
            items.append(
                {
                    "sha": oid,
                    "wing": wing,
                    "text": raw.decode("utf-8", errors="replace")[:240],
                }
            )
    return items


def _collect_wing_snippets(
    plumbing: GitPlumbing, wing: str, limit: int = 8
) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    conn = open_readonly_cache(resolve_cache_path(plumbing.repo_path))
    if conn is not None:
        try:
            rows = conn.execute(
                "SELECT sha, room, aaak_cue, content "
                "FROM drawers WHERE wing = ? ORDER BY sha LIMIT ?",
                (wing, limit),
            ).fetchall()
            items.extend(
                {
                    "sha": str(r["sha"]),
                    "wing": wing,
                    "text": f"{r['room']} {r['aaak_cue']} {str(r['content'])[:240]}".strip(),
                }
                for r in rows
            )
        finally:
            conn.close()

    if not items:
        items = _collect_wing_snippets_git(plumbing, wing, limit)
    if not items:
        vsm = VSM_WINGS.get(wing, "S1")
        items.append(
            {"sha": f"virtual:{wing}", "wing": wing, "text": f"{wing} {vsm} domain concept"}
        )
    return items


def _steer_wing_items(
    rb: RustBridge,
    items: list[dict[str, str]],
    profile: SAEProfile,
    sparsity_k: int,
    strength: float,
) -> list[tuple[dict[str, str], list[float]]]:
    steered: list[tuple[dict[str, str], list[float]]] = []
    for item in items:
        res = rb.sae_steer(
            text=item["text"],
            profile=profile.value,
            sparsity_k=sparsity_k,
            strength=strength,
        )
        steered.append((item, [float(x) for x in (res.get("steered_activation") or [])]))
    return steered


def run_llull_collision(
    plumbing: GitPlumbing,
    wings: tuple[str, ...],
    *,
    profile: SAEProfile = SAEProfile.ANTI_CONSENSUS,
    min_cosine_dist: float = 0.45,
    bridge: RustBridge | None = None,
) -> dict[str, Any]:
    """Run Llull-Bruno VSM reference-wheel collisions gated by SAE cosine distance."""
    target_wings = list(wings)
    if len(target_wings) < 2:
        fallback_wing = (
            "creativity" if (not target_wings or target_wings[0] != "creativity") else "science"
        )
        target_wings.append(fallback_wing)

    wing_a, wing_b = target_wings[0], target_wings[1]
    items_a = _collect_wing_snippets(plumbing, wing_a)
    items_b = _collect_wing_snippets(plumbing, wing_b)

    sparsity_k, strength = _sae_profile_params(profile)
    own_bridge = bridge is None
    rb = bridge or RustBridge()
    try:
        steered_a = _steer_wing_items(rb, items_a, profile, sparsity_k, strength)
        steered_b = _steer_wing_items(rb, items_b, profile, sparsity_k, strength)
        collisions: list[dict[str, Any]] = [
            {
                "wing_a": wing_a,
                "sha_a": item_a["sha"],
                "wing_b": wing_b,
                "sha_b": item_b["sha"],
                "cosine_distance": (dist := round(_cosine_distance(vec_a, vec_b), 6)),
                "meets_threshold": dist >= min_cosine_dist,
            }
            for item_a, vec_a in steered_a
            for item_b, vec_b in steered_b
        ]
        collisions.sort(
            key=lambda c: (-float(c["cosine_distance"]), str(c["sha_a"]), str(c["sha_b"]))
        )
        best: dict[str, Any] = (
            collisions[0]
            if collisions
            else {
                "wing_a": wing_a,
                "sha_a": "",
                "wing_b": wing_b,
                "sha_b": "",
                "cosine_distance": 1.0,
                "meets_threshold": True,
            }
        )
        return {
            "ok": True,
            "wings": tuple(target_wings),
            "profile": profile.value,
            "min_cosine_dist": min_cosine_dist,
            "cosine_distance": float(best["cosine_distance"]),
            "meets_threshold": bool(best["meets_threshold"]),
            "best_pair": best,
            "collisions": collisions[:10],
        }
    finally:
        if own_bridge:
            rb.close()


def _count_barbell_state(plumbing: GitPlumbing) -> tuple[int, int]:
    replace_proc = plumbing.run_git(
        ["for-each-ref", "--format=%(refname)", "refs/replace/"], check=False
    )
    graft_count = len([ln for ln in replace_proc.stdout.splitlines() if ln.strip()])

    wings_proc = plumbing.run_git(
        ["for-each-ref", "--format=%(objectname)", "refs/wings/"], check=False
    )
    seen_drawers: set[str] = set()
    for commit_oid in [ln.strip() for ln in wings_proc.stdout.splitlines() if ln.strip()]:
        ls_proc = plumbing.run_git(["ls-tree", "-r", "-z", commit_oid], check=False)
        if ls_proc.returncode != 0:
            continue
        for rec in ls_proc.stdout.split("\0"):
            if "\t" not in rec:
                continue
            meta_part, path_part = rec.split("\t", 1)
            fields = meta_part.split()
            if (
                len(fields) >= 3
                and fields[1] == "blob"
                and path_part.startswith("drawers/")
                and path_part.endswith(".md")
            ):
                seen_drawers.add(fields[2])
    core_count = len(seen_drawers)
    if core_count == 0:
        conn = open_readonly_cache(resolve_cache_path(plumbing.repo_path))
        if conn is not None:
            try:
                row = conn.execute("SELECT COUNT(*) AS c FROM drawers").fetchone()
                core_count = int(row["c"]) if row else 0
            finally:
                conn.close()
    return core_count, graft_count


def count_barbell_state(plumbing: GitPlumbing) -> tuple[int, int]:
    """Return actual `(core_drawer_count, active_replace_graft_count)`."""
    return _count_barbell_state(plumbing)


def run_po_graft(
    plumbing: GitPlumbing,
    target_commit: str,
    provocative_parents: list[str],
    *,
    scm_nodes: list[dict[str, Any]] | None = None,
    bridge: RustBridge | None = None,
) -> dict[str, Any]:
    """Create a non-destructive De Bono PO graft in refs/replace/* subject to Barbell 90/10."""
    core_count, graft_count = _count_barbell_state(plumbing)
    verdict = check_barbell_budget(
        core_count,
        graft_count + 1,
        max_ratio=BARBELL_MAX_SPECULATIVE_RATIO,
        max_wip=BARBELL_MAX_WIP_GRAFTS,
    )
    if not verdict.passed:
        raise CausalBlockError(
            f"Barbell 90/10 budget exceeded: {'; '.join(verdict.reasons)}",
            exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK,
        )

    graft_oid = plumbing.create_replace_graft(target_commit, provocative_parents)
    causal_preview: dict[str, Any] = {}
    if scm_nodes:
        own_bridge = bridge is None
        rb = bridge or RustBridge()
        try:
            intervention, target = _infer_scm_endpoints(scm_nodes)
            causal_preview = rb.causal_do(
                nodes=scm_nodes,
                intervention=intervention,
                target=target,
                baseline_value=0.0,
                harm_threshold=0.25,
            )
        finally:
            if own_bridge:
                rb.close()

    return {
        "ok": True,
        "target_commit": target_commit,
        "provocative_parents": provocative_parents,
        "graft_oid": graft_oid,
        "replace_ref": f"refs/replace/{target_commit}",
        "causal_preview": causal_preview,
    }


def _infer_scm_endpoints(scm_nodes: list[dict[str, Any]]) -> tuple[dict[str, Any], str]:
    if not scm_nodes:
        return {"node": "GraftHyp", "value": 1.0}, "PalaceUtility"
    roots = [n for n in scm_nodes if not n.get("parents")]
    int_node = str((roots[0] if roots else scm_nodes[0]).get("id") or "GraftHyp")
    target_node = str(scm_nodes[-1].get("id") or "PalaceUtility")
    return {"node": int_node, "value": 1.0}, target_node


def promote_graft_to_wing(
    plumbing: GitPlumbing,
    target_commit: str,
    wing: str,
    scm_nodes: list[dict[str, Any]],
    *,
    harm_threshold: float = 0.25,
    bridge: RustBridge | None = None,
) -> str:
    """Promote a PO graft to refs/wings/<wing> ONLY if Pearl Level-3 do(X) shows ACE>0 & no harm."""
    own_bridge = bridge is None
    rb = bridge or RustBridge()
    try:
        intervention, target = _infer_scm_endpoints(scm_nodes)
        res = rb.causal_do(
            nodes=scm_nodes,
            intervention=intervention,
            target=target,
            baseline_value=0.0,
            harm_threshold=harm_threshold,
        )
        if not bool(res.get("ok", True)) or "error" in res:
            raise CausalBlockError(
                f"Pearl do(X) SCM error: {res.get('error', 'invalid causal model')}",
                exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK,
            )
        ace = float(res.get("ace", 0.0))
        harm = bool(res.get("counterfactual_harm", False))
        if harm or ace <= 0.0:
            raise CausalBlockError(
                f"Graft promotion blocked by Pearl do(X): ace={ace:.4f}, "
                f"counterfactual_harm={harm}",
                exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK,
            )

        tree_proc = plumbing.run_git(["rev-parse", f"{target_commit}^{{tree}}"], check=True)
        tree_oid = tree_proc.stdout.strip()
        parents_proc = plumbing.run_git(
            ["rev-list", "--parents", "-n", "1", target_commit], check=False
        )
        parsed_parents = (
            parents_proc.stdout.strip().split()[1:] if parents_proc.returncode == 0 else []
        )
        parent_commits = parsed_parents or [target_commit]
        if target_commit not in parent_commits:
            parent_commits = [target_commit] + parent_commits

        trailers = {
            "Causal-ACE": f"{ace:.4f}",
            "Counterfactual-Harm": "false",
            "Mechanism": f"Pearl Level-3 do({intervention['node']}=1.0)->{target}",
            "Ontogeny": f"Promoted from refs/replace/{target_commit}",
            "Function": f"Cross-wing synthesis in refs/wings/{wing}",
            "Phylogeny": "Git-Cortex De Bono PO -> Koestler Octopus",
        }
        return plumbing.commit_octopus_synthesis(
            wing,
            tree_oid,
            parent_commits,
            f"Promote graft {target_commit[:12]} into {wing}",
            trailers=trailers,
        )
    finally:
        if own_bridge:
            rb.close()


def commit_bisociation_octopus(
    plumbing: GitPlumbing,
    wing: str,
    parent_shas: list[str],
    synthesis_markdown: str,
    *,
    trailers: dict[str, str] | None = None,
    bridge: RustBridge | None = None,
) -> str:
    """Commit a multi-parent Koestler bisociation synthesis to refs/wings/<wing>."""
    findings = scan_secrets_and_pii(synthesis_markdown)
    if findings:
        raise GateBlockedError(
            f"Gate-0 PII/secret blocked octopus synthesis: {', '.join(findings)}",
            exit_code=EXIT_GATE0_BLOCK,
        )

    q_violations = evaluate_q_antipatterns(
        {
            "title": f"Octopus synthesis {wing}",
            "content": synthesis_markdown,
            "problem": synthesis_markdown,
            "domain": wing,
            "why_link": (trailers or {}).get("Why-Link", "Koestler bisociation"),
            "transfer_question": (trailers or {}).get(
                "Transfer-Question", "What transfers across wings?"
            ),
        }
    )
    if q_violations:
        raise CausalBlockError(
            f"Q-guard blocked octopus synthesis: {'; '.join(q_violations)}",
            exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK,
        )

    blob_oid = plumbing.hash_object(synthesis_markdown, write=True)
    own_bridge = bridge is None
    rb = bridge or RustBridge()
    try:
        seal = rb.seal_quipu(synthesis_markdown)
    finally:
        if own_bridge:
            rb.close()

    # Build minimal deterministic tree containing the synthesis artifact
    tree_entry = f"100644 blob {blob_oid}\tsynthesis_{blob_oid[:8]}.md\n"
    mktree_proc = plumbing.run_git(["mktree"], stdin_text=tree_entry, check=True)
    tree_oid = mktree_proc.stdout.strip()

    merged_trailers = dict(trailers or {})
    merged_trailers.setdefault("Quipu-Knot", str(seal.get("quipu_knot", "")))
    return plumbing.commit_octopus_synthesis(
        wing,
        tree_oid,
        parent_shas,
        f"Bisociation octopus synthesis in {wing}",
        trailers=merged_trailers,
    )


def run_ecn_gate(
    idea_payload: dict[str, Any],
    *,
    gateway: CapsuleGatewayAdapter | None = None,
    bridge: RustBridge | None = None,
) -> IdeaDiamondResult:
    """Run Gate-0 + Q.1-Q.20 ECN gate followed by gateway/offline P.0-P.15 Diamond synthesis."""
    text_blob = (
        f"{idea_payload.get('title', '')}\n"
        f"{idea_payload.get('problem', '')}\n"
        f"{idea_payload.get('ifr', '')}"
    )
    pii_findings = scan_secrets_and_pii(text_blob)
    if pii_findings:
        raise GateBlockedError(
            f"Gate-0 PII/secret blocked ECN synthesis: {', '.join(pii_findings)}",
            exit_code=EXIT_GATE0_BLOCK,
        )

    q_violations = evaluate_q_antipatterns(idea_payload)
    if q_violations:
        raise CausalBlockError(
            f"ECN Q.1-Q.20 guard blocked idea: {'; '.join(q_violations)}",
            exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK,
        )

    own_gateway = gateway is None
    adapter = gateway or CapsuleGatewayAdapter(bridge=bridge)
    try:
        result = adapter.synthesize(idea_payload, offline_fallback=True)
        if result.verdict not in {"PASS", "GREEN_LIGHT"}:
            raise CausalBlockError(
                f"ECN 11 Fire Filters failed (verdict={result.verdict}, "
                f"mcda={result.mcda_base:.2f})",
                exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK,
            )
        return result
    finally:
        if own_gateway:
            adapter.close()


def record_wunderkammer_anomaly(
    plumbing: GitPlumbing,
    anomaly: WunderkammerAnomaly,
) -> dict[str, Any]:
    """Commit Kuhn anomaly evidence to refs/wunderkammer/* and append single-line note."""
    domain = anomaly.domain.strip() or "global"
    now_iso = anomaly.created_at or datetime.now(UTC).isoformat()
    payload = (
        f"Paradigm: {anomaly.paradigm}\n"
        f"Domain: {domain}\n"
        f"Weight: {anomaly.weight}\n\n"
        f"{anomaly.summary}\n"
    )
    blob_oid = plumbing.hash_object(payload, write=True)
    tree_oid = plumbing.run_git(
        ["mktree"], stdin_text=f"100644 blob {blob_oid}\tanomaly.md\n", check=True
    ).stdout.strip()

    ref_name = f"refs/wunderkammer/{domain}"
    msg = f"Wunderkammer anomaly {anomaly.paradigm} ({domain})\n"
    with plumbing.ref_tx_lock():
        old_tip = plumbing._resolve_ref(ref_name)  # noqa: SLF001
        cmd = ["commit-tree", tree_oid]
        if old_tip:
            cmd.extend(["-p", old_tip])
        commit_oid = plumbing.run_git(cmd, stdin_text=msg, check=True).stdout.strip()
        plumbing._cas_update_ref(ref_name, commit_oid, old_tip)  # noqa: SLF001
        target_sha = anomaly.sha or commit_oid
        stored = WunderkammerAnomaly(
            sha=target_sha,
            paradigm=anomaly.paradigm,
            weight=anomaly.weight,
            status=anomaly.status or "open",
            domain=domain,
            summary=anomaly.summary,
            created_at=now_iso,
        )
        plumbing.append_note_line(
            "refs/notes/wunderkammer", commit_oid, encode_wunderkammer_note(stored)
        )
    status = get_wunderkammer_status(plumbing)
    status["recorded_sha"] = target_sha
    status["commit_sha"] = commit_oid
    return status


def get_wunderkammer_status(
    plumbing: GitPlumbing,
    *,
    theta_shift: float = 1.50,
    min_open: int = 3,
) -> dict[str, Any]:
    """Compute Kuhn crisis psi_crisis and emit PARADIGM_SHIFT_REQUIRED when threshold met."""
    notes = plumbing.read_notes_lines("refs/notes/wunderkammer")
    anomalies: list[WunderkammerAnomaly] = []
    for _, line in notes:
        try:
            anomalies.append(decode_wunderkammer_note(line))
        except ValueError:
            continue

    open_items = [a for a in anomalies if a.status == "open"]
    psi_crisis = round(sum(a.weight for a in open_items), 4)
    open_count = len(open_items)
    triggered = open_count >= min_open or psi_crisis > theta_shift
    trigger = "PARADIGM_SHIFT_REQUIRED" if triggered else "NORMAL_SCIENCE"

    domains = sorted({a.domain for a in open_items if a.domain})
    wing_a = domains[0] if domains else "science"
    fallback_b = "creativity" if wing_a != "creativity" else "science"
    wing_b = domains[1] if len(domains) > 1 else fallback_b
    paradigm = open_items[0].paradigm if open_items else "P1"

    return {
        "ok": True,
        "paradigm": paradigm,
        "open_anomalies": open_count,
        "psi_crisis": psi_crisis,
        "theta_shift": theta_shift,
        "trigger": trigger,
        "recommended_collision": {
            "wing_a": wing_a,
            "wing_b": wing_b,
            "sae_profile": SAEProfile.ANTI_CONSENSUS.value,
        },
        "anomaly_shas": [a.sha for a in open_items],
    }
