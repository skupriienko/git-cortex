"""Modality 4: Deterministic adversarial fuzzing and Hook FSM graph verification."""

from __future__ import annotations

import importlib
import io
import json
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

import pytest

from git_cortex.cache import (
    _parse_drawer_blob,
    _parse_frontmatter_lines,
    _tokenize,
    _trigrams,
    query_hybrid_walk,
    rebuild_cache,
    zpd_review_queue,
)
from git_cortex.capsule_bridge import import_memory_capsule
from git_cortex.gates import (
    evaluate_q_antipatterns,
    scan_secrets_and_pii,
    scrub_secrets_and_pii,
    validate_single_line_note,
)
from git_cortex.mcp_server import _read_bounded_line, bound_json_payload, handle_jsonrpc_request
from git_cortex.models import (
    DrawerRecord,
    EpistemicTier,
    HallType,
    TunnelEdge,
    decode_bitemporal_note,
    decode_epigenetic_note,
    decode_fsrs_note,
    decode_pheromone_note,
    decode_tunnel_note,
    decode_wunderkammer_note,
    decode_zeigarnik_note,
    encode_tunnel_note,
)
from git_cortex.plumbing import GitPlumbing, _normalize_notes_ref
from git_cortex.rust_bridge import RustBridge

_REPO_ROOT = Path(__file__).resolve().parent.parent
_BIDI_CHARS = ("\u202a", "\u202b", "\u202c", "\u202d", "\u202e", "\u2066", "\u2067", "\u2069")
_SQLI_BOMBS = (
    "'; DROP TABLE drawers; --",
    '" OR 1=1 --',
    "UNION SELECT sql FROM sqlite_master",
    'a" * NEAR/0 (OR AND NOT) : ^',
    "\\x00\\x1a'; VACUUM; --",
)


def _gen_adversarial_strings(count: int) -> list[str]:
    fake_tok = "".join(("gh", "p_", "A" * 36))
    fake_sk = "".join(("sk", "-", "T3BlbkFJ", "B" * 32))
    out: list[str] = []
    for i in range(count):
        bidi = _BIDI_CHARS[i % len(_BIDI_CHARS)]
        surrogate = chr(0xD800 + (i % 1024))
        nul = "\x00" if i % 3 == 0 else ""
        sec = fake_tok if i % 4 == 0 else (fake_sk if i % 4 == 1 else "user@example.com")
        out.append(f"case-{i}{bidi}{nul}{surrogate}:{sec}:\nline2")
    return out


def _fuzz_gates_batch(samples: list[str]) -> int:
    for s in samples:
        findings = scan_secrets_and_pii(s)
        assert isinstance(findings, list)
        scrubbed = scrub_secrets_and_pii(s)
        assert scrub_secrets_and_pii(scrubbed) == scrubbed
        assert isinstance(validate_single_line_note(s), list)
        assert isinstance(
            evaluate_q_antipatterns(
                {
                    "wing": "coding",
                    "content": s,
                    "problem": s[:40],
                    "ifr": "TBD" if len(s) % 2 == 0 else s[:40],
                    "source_domain": "a",
                    "target_domain": "a" if len(s) % 3 == 0 else "b",
                    "claims": [s[:20]],
                }
            ),
            list,
        )
    return len(samples)


def _fuzz_models_batch(count: int) -> int:
    decoders = (
        decode_tunnel_note,
        decode_fsrs_note,
        decode_bitemporal_note,
        decode_epigenetic_note,
        decode_zeigarnik_note,
        decode_pheromone_note,
        decode_wunderkammer_note,
    )
    prefixes = (
        "TUNNEL v1",
        "FSRS v1",
        "BITEMPORAL v1",
        "EPIGENETIC v1",
        "ZEIGARNIK v1",
        "PHEROMONE v1",
        "WUNDERKAMMER v1",
    )
    for i in range(count):
        dec = decoders[i % len(decoders)]
        pfx = prefixes[i % len(prefixes)]
        variant = i % 5
        if variant == 0:
            line = f"{pfx}|broken=only|float=NaN\x00{_BIDI_CHARS[i % len(_BIDI_CHARS)]}"
        elif variant == 1:
            line = f"{pfx}|S=inf|D=-inf|cf=nan|score=1e999|priority=nan|surprise=inf|hits=bad"
        elif variant == 2:
            line = f"{pfx}|a=1|b=2\nnewline|ts={chr(0xD800 + (i % 128))}"
        elif variant == 3:
            line = f"UNKNOWN v9|idx={i}|x={'z' * (i % 64)}"
        else:
            line = encode_tunnel_note(
                TunnelEdge(
                    src_sha="a" * 40,
                    dst_sha="b" * 40,
                    hall=HallType.FORMAL_ISOMORPHISM,
                    boundary_object=f"b\x00{i}",
                    epistemic_tier=EpistemicTier.VERIFIED,
                    created_at="2026-12-18T00:00:00Z",
                )
            )
            if i % 10 != 4:
                line = line.replace("tier=", "missing_tier=")
        try:
            dec(line)
        except ValueError:
            pass
    return count


def _fuzz_sqli_and_cache_batch(tmp_path: Path, count: int) -> int:
    repo = tmp_path / "sqli_repo"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="seed_drawer",
            wing="coding",
            hall=HallType.METHODOLOGICAL,
            room="fuzz",
            content="Deterministic baseline drawer for SQLi fuzz safety.",
            aaak_cue="FUZZ:BASE",
            created_at="2026-12-18T00:00:00Z",
        )
    )
    bridge = RustBridge(force_fallback=True)
    try:
        rebuild_cache(plumbing, incremental=False, bridge=bridge)
        for i in range(count):
            bomb = _SQLI_BOMBS[i % len(_SQLI_BOMBS)]
            q = f"{bomb} {chr(0xD800 + (i % 64)) if i % 7 == 0 else ''} item_{i}"
            assert isinstance(_tokenize(q), list)
            assert isinstance(_trigrams(q), (set, frozenset))
            assert isinstance(_parse_frontmatter_lines(q.splitlines()), tuple)
            parsed = _parse_drawer_blob(
                q,
                f"drawers/hl_methodological/r/d_{i}.md",
                "a" * 40,
                "b" * 40,
                "coding",
            )
            assert "content" in parsed
            hits = query_hybrid_walk(repo, q, top_k=5, bridge=bridge) if i % 10 == 0 else []
            assert isinstance(hits, list)
            if i % 100 == 0:
                due = zpd_review_queue(repo, limit=5)
                assert isinstance(due, list)
        # Seed drawer table stays intact after 500 adversarial queries
        post_hits = query_hybrid_walk(repo, "Deterministic baseline drawer", top_k=5, bridge=bridge)
        assert len(post_hits) == 1
    finally:
        bridge.close()
        plumbing.close()
    return count


def _fuzz_mcp_frames_batch(tmp_path: Path, count: int) -> int:
    repo = tmp_path / "mcp_fuzz_repo"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    bridge = RustBridge(force_fallback=True)
    try:
        for i in range(count):
            long_s = "X" * (20 + (i % 300)) + "\x00" + _BIDI_CHARS[i % len(_BIDI_CHARS)]
            line, truncated = _read_bounded_line(io.StringIO(long_s + "\n"), max_bytes=64)
            assert isinstance(line, str) and isinstance(truncated, bool)
            bounded = bound_json_payload({"data": long_s, "items": list(range(12))}, max_chars=200)
            assert isinstance(bounded, str) and len(bounded) <= 200
            method = "tools/call" if i % 3 == 0 else (f"bad/{i}" if i % 3 == 1 else "tools/list")
            req: dict[str, Any] = {
                "jsonrpc": "2.0" if i % 4 != 0 else "1.0",
                "id": i,
                "method": method,
                "params": {"name": "unknown_tool", "arguments": {"q": long_s}}
                if i % 5 != 0
                else ["bad-list-params"],
            }
            resp = handle_jsonrpc_request(req, repo_path=repo, bridge=bridge)
            assert resp.get("jsonrpc") == "2.0"
    finally:
        bridge.close()
        plumbing.close()
    return count


def _fuzz_refs_and_yaml_batch(tmp_path: Path, count: int) -> int:
    repo = tmp_path / "ref_fuzz_repo"
    plumbing = GitPlumbing(repo, use_reftable=True)
    plumbing.init_cortex_repo()
    ws_root = tmp_path / "workspace_corrupt"
    tunnels_file = ws_root / "TUNNELS.yaml"
    tunnels_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        for i in range(count):
            wid = f"../bad//w.{i}/" if i % 2 == 0 else f"w\x00_{i}.lock/"
            try:
                norm = _normalize_notes_ref("refs/notes/tunnels", worker_id=wid)
                assert ".." not in norm and "//" not in norm and not norm.endswith("/")
            except ValueError:
                pass
            if i % 20 == 0:
                corrupt_yaml = f":::\n- [unclosed: {i}\n\x00key: {chr(0xD800 + (i % 32))}\n"
                tunnels_file.write_text(corrupt_yaml, encoding="utf-8", errors="replace")
                imported = import_memory_capsule(plumbing, ws_root)
                assert isinstance(imported, dict)
    finally:
        plumbing.close()
    return count


def _fuzz_rust_ipc_batch(count: int) -> int:
    bridge = RustBridge(force_fallback=False)
    default_bin = _REPO_ROOT / "rust" / "target" / "release" / "git-cortex-rs"
    try:
        rust_bin = bridge.binary_path or default_bin
    finally:
        bridge.close()
    assert rust_bin.exists(), f"Missing Rust binary: {rust_bin}"

    deep_json = "[" * 290 + "1" + "]" * 290
    frames: list[str] = []
    for i in range(count):
        mod = i % 6
        if mod == 0:
            frames.append(deep_json)
        elif mod == 1:
            frames.append("{malformed json: " + str(i))
        elif mod == 2:
            frames.append(json.dumps({"op": f"nonexistent_{i}", "payload": "\u202ebidi"}))
        elif mod == 3:
            frames.append(
                json.dumps(
                    {
                        "op": "operad_verify",
                        "nodes": [{"id": "a", "inputs": ["X"], "outputs": ["X"], "taint": "T0"}],
                        "wires": [{"from_node": "a", "from_port": 0, "to_node": "a", "to_port": 0}],
                        "signature": "bad_sig",
                    }
                )
            )
        elif mod == 4:
            frames.append(json.dumps({"op": "seal_quipu", "text": f"hi\x00{i}", "worker": i}))
        else:
            frames.append(json.dumps({"op": "ping", "noise": _BIDI_CHARS[i % len(_BIDI_CHARS)]}))

    proc = subprocess.run(  # noqa: S603  # nosec B603
        [str(rust_bin), "--worker"],
        input="\n".join(frames) + "\n",
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, f"Rust worker crashed rc={proc.returncode}: {proc.stderr}"
    resp_lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(resp_lines) == count
    for ln in resp_lines:
        parsed = json.loads(ln)
        assert isinstance(parsed, dict)
    return count


def test_deterministic_adversarial_corpus_2500_plus(tmp_path: Path) -> None:
    """Execute >= 2,500 deterministic adversarial inputs across all core boundaries."""
    total = 0
    total += _fuzz_gates_batch(_gen_adversarial_strings(500))
    total += _fuzz_models_batch(500)
    total += _fuzz_sqli_and_cache_batch(tmp_path, 500)
    total += _fuzz_mcp_frames_batch(tmp_path, 500)
    total += _fuzz_refs_and_yaml_batch(tmp_path, 500)
    total += _fuzz_rust_ipc_batch(300)
    assert total >= 2500


def test_statefuzz_hook_fsm_10k_walks_and_oracle() -> None:
    """Verify bundled hook_fsm.yaml integrity and optional statefuzz 10,000 random walks."""
    fsm_path = _REPO_ROOT / "src" / "git_cortex" / "hook_fsm.yaml"
    assert fsm_path.is_file(), f"Missing bundled hook FSM specification: {fsm_path}"
    fsm_text = fsm_path.read_text(encoding="utf-8")
    assert "SESSION_BOOT" in fsm_text and "TERM_MEMORY_COMMITTED" in fsm_text
    assert "STOP_CRITIQUE_GATE" in fsm_text and "NREM_SLEEP_CONSOLIDATE" in fsm_text

    try:
        statefuzz: Any = importlib.import_module("statefuzz")
    except ImportError:
        return

    validator = statefuzz.PlanFuzzValidator(fsm_path)
    inv_ok, issues = validator.validate_invariants()
    assert inv_ok, f"FSM invariant violations: {issues}"
    fuzz_ok, walked, msg = validator.fuzz_paths(trials=10000, seed=20261218)
    assert fuzz_ok and walked == 10000, f"10k walk fuzz failed ({walked}): {msg}"

    ts = statefuzz.TaskState
    valid_mutation_trace = [
        ts.IDLE,
        ts.REASONING,
        ts.DOC_RESOLUTION,
        ts.SANDBOX_COMPUTE,
        ts.CRITIQUE_GATE,
        ts.MUTATION_PREPARE,
        ts.MEMORY_PERSIST,
        ts.SYNTHESIS,
    ]
    oracle_ok, oracle_msg = statefuzz.FSMOracle.validate_sequence(
        valid_mutation_trace, is_mutation_task=True
    )
    assert oracle_ok, oracle_msg

    bad_skip_trace = [ts.IDLE, ts.REASONING, ts.SYNTHESIS]
    bad_ok, _ = statefuzz.FSMOracle.validate_sequence(bad_skip_trace, is_mutation_task=True)
    assert not bad_ok


@pytest.mark.fuzz_long
def test_deterministic_long_fuzz_3000_runs() -> None:
    """Run deterministic 3,000-iteration fuzz campaign over parsers and Gate-0 scrubbers."""
    crashes = 0
    for idx in range(3000):
        sample = f"T:{'a' * 40}<->{'b' * 40}|evidentiary|k_{idx}|w={idx % 7}.5\x00\n"
        try:
            _ = validate_single_line_note(sample)
            _ = scrub_secrets_and_pii(sample)
            _ = _parse_drawer_blob(
                sample,
                f"drawers/hl_evidentiary/r/d_{idx}.md",
                "a" * 40,
                "b" * 40,
                "coding",
            )
            _ = _tokenize(sample)
        except ValueError:
            continue
        except Exception:  # pragma: no cover
            crashes += 1
    assert crashes == 0
