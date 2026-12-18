"""Integration tests for git-cortex CLI and Stdio JSON-RPC 2.0 MCP server."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest

from git_cortex import cli, mcp_server
from git_cortex.models import (
    EXIT_FILTER_OR_CAUSAL_BLOCK,
    EXIT_GATE0_BLOCK,
    EXIT_GHOSTING_COOLDOWN,
    EXIT_INVALID_ARGS,
    EXIT_MISSING_SHA,
    EXIT_OK,
    EXIT_WIP_LIMIT,
    MAX_OUTPUT_CHARS,
    DrawerRecord,
    HallType,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import RustBridge

EXPECTED_MCP_TOOLS = {
    "cortex_init",
    "cortex_remember",
    "cortex_switch",
    "cortex_tunnel",
    "cortex_brainstorm",
    "cortex_attractor",
    "cortex_logbook",
    "cortex_wunderkammer",
    "cortex_capsule_synthesize",
    "cortex_operad",
    "cortex_sleep",
    "cortex_status",
    "cortex_mve",
    "cortex_kg",
    "cortex_diary",
    "cortex_drawer",
    "cortex_wake_up",
    "cortex_migrate",
    "cortex_mine",
}


def _run_cli(
    argv: list[str],
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, dict[str, Any], str]:
    code = cli.main(argv)
    captured = capsys.readouterr()
    assert len(captured.out) <= MAX_OUTPUT_CHARS
    payload: dict[str, Any] = {}
    if captured.out.strip().startswith("{"):
        payload = json.loads(captured.out)
    return code, payload, captured.out


def test_format_output_enforces_8000_char_ceiling() -> None:
    huge = {"ok": True, "blob": "x" * 20000, "items": [f"item-{i}" for i in range(200)]}

    json_out = cli.format_output(huge, as_json=True)
    assert len(json_out) <= MAX_OUTPUT_CHARS
    parsed = json.loads(json_out)
    assert parsed["ok"] is True
    assert parsed["_truncated"] is True

    text_out = cli.format_output(huge, as_json=False)
    assert len(text_out) <= MAX_OUTPUT_CHARS
    assert "[TRUNCATED]" in text_out


def test_cli_parser_has_all_14_subcommands() -> None:
    parser = cli.build_parser()
    help_text = parser.format_help()
    for cmd in (
        "init",
        "remember",
        "switch",
        "tunnel",
        "brainstorm",
        "attractor",
        "logbook",
        "wunderkammer",
        "capsule",
        "operad",
        "sleep",
        "status",
        "mve",
        "mcp",
        "kg",
        "diary",
        "drawer",
        "wake-up",
        "migrate",
        "mine",
    ):
        assert cmd in help_text


def _assert_cli_core_flows(repo: Path, capsys: pytest.CaptureFixture[str]) -> str:
    code, res, _ = _run_cli(["init", "--path", str(repo), "--json"], capsys)
    assert code == EXIT_OK and res["ok"] is True
    assert (repo / ".git" / "hooks" / "reference-transaction").is_file()

    code, res1, _ = _run_cli(
        [
            "remember",
            "--repo",
            str(repo),
            "--wing",
            "research",
            "--room",
            "neurobiology",
            "--hall",
            "evidentiary",
            "--id",
            "drw-001",
            "--aaak",
            "HIPP-SWR-01",
            "--why",
            "Sharp-wave ripples select episodic memory traces during consolidation.",
            "--transfer",
            "How can Git notes store plastic weights without mutating blob SHAs?",
            "--content",
            "Hippocampal barcoding assigns orthogonal sparse indices to episodic traces.",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_OK and res1["ok"] is True
    sha1 = str(res1["commit_sha"])

    code, res2, _ = _run_cli(
        [
            "remember",
            "--repo",
            str(repo),
            "--wing",
            "architecture",
            "--room",
            "bisociation",
            "--hall",
            "formal_isomorphism",
            "--id",
            "drw-002",
            "--aaak",
            "KOESTLER-BI-02",
            "--why",
            "Multi-parent commit-tree joins orthogonal domain wings losslessly.",
            "--transfer",
            "Can Pearl do-calculus gate counterfactual graft promotions?",
            "--content",
            "Koestler bisociation merges two independent matrices via multi-parent synthesis.",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_OK
    sha2 = str(res2["commit_sha"])

    leaked = "".join(("ghp_", "1234567890abcdefghijklmnopqrstuvwxyzABCD"))
    code, blocked, _ = _run_cli(
        [
            "remember",
            "--repo",
            str(repo),
            "--wing",
            "codebase",
            "--room",
            "secrets",
            "--hall",
            "verification_gate",
            "--content",
            f"Leaked token {leaked} must be blocked.",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_GATE0_BLOCK and blocked["ok"] is False

    plumbing = GitPlumbing(repo)
    plumbing.commit_drawer(
        DrawerRecord(
            drawer_id="ghost-seed",
            wing="research",
            hall=HallType.EVIDENTIARY,
            room="temp",
            content="Hippocampal barcoding episodic trace cooldown verification route.",
        ),
        ref_name="refs/palaces/temp/route-alpha",
    )
    code, ghost_res, _ = _run_cli(
        [
            "remember",
            "--repo",
            str(repo),
            "--wing",
            "research",
            "--room",
            "temp",
            "--hall",
            "evidentiary",
            "--route-id",
            "route-alpha",
            "--content",
            "Hippocampal barcoding episodic trace cooldown verification route.",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_GHOSTING_COOLDOWN and ghost_res["ok"] is False

    for slot_idx, wing_name in (
        (1, "research"),
        (2, "architecture"),
        (3, "codebase"),
        (4, "security"),
    ):
        code, sw_res, _ = _run_cli(
            [
                "switch",
                "--repo",
                str(repo),
                "--slot",
                str(slot_idx),
                "--wing",
                wing_name,
                "--room",
                "active",
                "--json",
            ],
            capsys,
        )
        assert code == EXIT_OK and sw_res["focus_slot"]["slot"] == slot_idx

    code, cap_res, _ = _run_cli(
        ["switch", "--repo", str(repo), "--slot", "5", "--wing", "vue", "--json"],
        capsys,
    )
    assert code == EXIT_WIP_LIMIT and cap_res["ok"] is False

    code, link_res, _ = _run_cli(
        [
            "tunnel",
            "link",
            "--repo",
            str(repo),
            sha1,
            sha2,
            "--hall",
            "formal_isomorphism",
            "--boundary",
            "orthogonal-trace-synthesis",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_OK and link_res["action"] == "link"

    code, miss_res, _ = _run_cli(
        [
            "tunnel",
            "link",
            "--repo",
            str(repo),
            "0" * 40,
            sha2,
            "--hall",
            "evidentiary",
            "--boundary",
            "missing",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_MISSING_SHA and miss_res["ok"] is False

    code, walk_res, _ = _run_cli(
        ["tunnel", "walk", "--repo", str(repo), "hippocampal barcoding", "--json"],
        capsys,
    )
    assert code == EXIT_OK and walk_res["count"] >= 1
    return sha1


def _assert_cli_cognition_and_operad(
    repo: Path,
    tmp_path: Path,
    sha1: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, pin_res, _ = _run_cli(
        [
            "attractor",
            "pin",
            "--repo",
            str(repo),
            "--id",
            "p_01",
            "--title",
            "Zero-Daemon Bilingual Recall",
            "--query",
            "hippocampal barcoding episodic trace",
            "--wing-hint",
            "research",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_OK and pin_res["attractor"]["attractor_id"] == "p_01"

    code, list_res, _ = _run_cli(["attractor", "list", "--repo", str(repo), "--json"], capsys)
    assert code == EXIT_OK and list_res["count"] >= 1

    code, score_res, _ = _run_cli(
        [
            "attractor",
            "score",
            "--repo",
            str(repo),
            "--text",
            "hippocampal barcoding episodic memory",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_OK and "hits" in score_res

    code, log_res, _ = _run_cli(
        [
            "logbook",
            "append",
            "--repo",
            str(repo),
            "--epoch",
            "ep-01",
            "--locus",
            "5",
            "--drift-hops",
            "2",
            "--summary",
            "Checkpoint 5 verification",
            "--wing-tip",
            sha1,
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_OK and log_res["quintus_triggered"] is True

    for idx in range(3):
        code, _w_add, _ = _run_cli(
            [
                "wunderkammer",
                "add",
                "--repo",
                str(repo),
                "--wing",
                "science",
                "--weight",
                "0.6",
                "--summary",
                f"Recall anomaly #{idx}",
                "--json",
            ],
            capsys,
        )
        assert code == EXIT_OK

    code, w_stat, _ = _run_cli(["wunderkammer", "status", "--repo", str(repo), "--json"], capsys)
    assert code == EXIT_OK and w_stat["open_anomalies"] >= 3
    assert w_stat["trigger"] == "PARADIGM_SHIFT_REQUIRED"

    code, dmn_res, _ = _run_cli(
        ["brainstorm", "--repo", str(repo), "--mode", "dmn", "--seed", sha1, "--json"],
        capsys,
    )
    assert code == EXIT_OK and dmn_res["mode"] == "dmn"

    code, llull_res, _ = _run_cli(
        [
            "brainstorm",
            "--repo",
            str(repo),
            "--mode",
            "llull",
            "--wings",
            "research,architecture",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_OK and llull_res["mode"] == "llull"

    code, ecn_res, _ = _run_cli(
        [
            "brainstorm",
            "--repo",
            str(repo),
            "--mode",
            "ecn",
            "--title",
            "Offline Diamond Gate",
            "--problem",
            "Verify deterministic synthesis without external server.",
            "--ifr",
            "Zero-dependency P.0-P.15 dossier with QUIPU seal.",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_OK and ecn_res["result"]["quipu_knot"].startswith("QKP-")

    code, cap_res, _ = _run_cli(
        [
            "capsule",
            "synthesize",
            "--repo",
            str(repo),
            "--title",
            "Offline Synthesis Test",
            "--problem",
            "Validate offline P.0-P.15 parity",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_OK and cap_res["result"]["idea_id"] == "CORTEX-IDEA-001"

    # P0-3: operad export path escape blocked
    code, esc_res, _ = _run_cli(
        [
            "operad",
            "export",
            "--repo",
            str(repo),
            "--wing",
            "research",
            "--out",
            "/etc/outside_cortex.bwiop.json",
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_GATE0_BLOCK and esc_res["ok"] is False

    cap_file = tmp_path / "research.bwiop.json"
    code, _exp_res, _ = _run_cli(
        [
            "operad",
            "export",
            "--repo",
            str(repo),
            "--wing",
            "research",
            "--out",
            str(cap_file),
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_OK and cap_file.is_file()

    code, ver_res, _ = _run_cli(
        ["operad", "verify", "--repo", str(repo), "--file", str(cap_file), "--json"],
        capsys,
    )
    assert code == EXIT_OK and ver_res["verified"] is True

    tampered = json.loads(cap_file.read_text(encoding="utf-8"))
    tampered["domain"] = "tampered"
    tampered_file = tmp_path / "tampered.bwiop.json"
    tampered_file.write_text(json.dumps(tampered), encoding="utf-8")
    code, bad_ver, _ = _run_cli(
        ["operad", "verify", "--repo", str(repo), "--file", str(tampered_file), "--json"],
        capsys,
    )
    assert code == EXIT_FILTER_OR_CAUSAL_BLOCK and bad_ver["verified"] is False

    code, imp_res, _ = _run_cli(
        ["operad", "import", "--repo", str(repo), "--file", str(cap_file), "--json"],
        capsys,
    )
    assert code == EXIT_OK and imp_res["ok"] is True

    code, sleep_res, _ = _run_cli(["sleep", "--repo", str(repo), "--json"], capsys)
    assert code == EXIT_OK and sleep_res["ok"] is True

    code, status_res, _ = _run_cli(["--repo", str(repo), "--json", "status"], capsys)
    assert code == EXIT_OK and status_res["initialized"] is True
    assert status_res["cache"]["exists"] is True

    code, mve_res, _ = _run_cli(
        ["mve", "--repo", str(repo), "--suite", "all", "--json"],
        capsys,
    )
    assert code == EXIT_OK and mve_res["verdict"] == "MVE_PASS"


def test_cli_end_to_end_core_and_cognition_flows(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = tmp_path / "cortex_repo"
    sha1 = _assert_cli_core_flows(repo, capsys)
    _assert_cli_cognition_and_operad(repo, tmp_path, sha1, capsys)


def test_cli_missing_subcommand_returns_invalid_args(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main([])
    captured = capsys.readouterr()
    assert code == EXIT_INVALID_ARGS
    assert "git-cortex" in captured.out


def test_mcp_server_protocol_and_all_13_tools(tmp_path: Path) -> None:
    repo = tmp_path / "mcp_repo"
    with RustBridge(force_fallback=True) as bridge:
        init_resp = mcp_server.handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26"},
            },
            repo_path=repo,
            bridge=bridge,
        )
        assert init_resp["result"]["protocolVersion"] == "2025-03-26"

        list_resp = mcp_server.handle_jsonrpc_request(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            repo_path=repo,
            bridge=bridge,
        )
        tool_names = {t["name"] for t in list_resp["result"]["tools"]}
        assert tool_names == EXPECTED_MCP_TOOLS

        unknown_tool = mcp_server.handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "missing_tool", "arguments": {}},
            },
            repo_path=repo,
            bridge=bridge,
        )
        assert unknown_tool["error"]["code"] == -32602

        unknown_method = mcp_server.handle_jsonrpc_request(
            {"jsonrpc": "2.0", "id": 4, "method": "unknown/method"},
            repo_path=repo,
            bridge=bridge,
        )
        assert unknown_method["error"]["code"] == -32601

        def _call(req_id: int, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            resp = mcp_server.handle_jsonrpc_request(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                },
                repo_path=repo,
                bridge=bridge,
            )
            assert len(json.dumps(resp)) <= MAX_OUTPUT_CHARS
            text = resp["result"]["content"][0]["text"]
            assert len(text) <= MAX_OUTPUT_CHARS
            parsed = json.loads(text)
            assert isinstance(parsed, dict)
            return parsed

        assert _call(10, "cortex_init", {})["ok"] is True
        r1 = _call(
            11,
            "cortex_remember",
            {
                "wing": "research",
                "room": "memory",
                "hall": "evidentiary",
                "content": (
                    "FSRS spaced repetition targets Zone of Proximal Development R in [0.70, 0.90]."
                ),
                "why_link": "ZPD optimizes retention gain per review.",
            },
        )
        r2 = _call(
            12,
            "cortex_remember",
            {
                "wing": "codebase",
                "room": "plumbing",
                "hall": "methodological",
                "content": (
                    "Git reftable provides snapshot isolation for concurrent multi-ref writes."
                ),
                "why_link": "Prevents torn reads during parallel swarm runs.",
            },
        )
        assert (
            _call(13, "cortex_switch", {"slot": 1, "wing": "research", "room": "memory"})["ok"]
            is True
        )
        evict_err = mcp_server.handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 130,
                "method": "tools/call",
                "params": {
                    "name": "cortex_switch",
                    "arguments": {"slot": 5, "wing": "codebase", "force_evict": True},
                },
            },
            repo_path=repo,
            bridge=bridge,
        )
        assert evict_err["result"]["isError"] is True
        evict_body = json.loads(evict_err["result"]["content"][0]["text"])
        assert evict_body["exit_code"] == EXIT_WIP_LIMIT

        assert (
            _call(
                14,
                "cortex_tunnel",
                {
                    "action": "link",
                    "src_sha": r1["commit_sha"],
                    "dst_sha": r2["commit_sha"],
                    "hall": "formal_isomorphism",
                    "boundary_object": "zpd-isolation",
                },
            )["ok"]
            is True
        )
        assert (
            _call(
                15,
                "cortex_tunnel",
                {"action": "walk", "query": "FSRS Zone of Proximal Development"},
            )["ok"]
            is True
        )
        assert (
            _call(16, "cortex_brainstorm", {"mode": "dmn", "seed_sha": r1["commit_sha"]})["ok"]
            is True
        )
        assert (
            _call(
                17,
                "cortex_attractor",
                {
                    "action": "pin",
                    "attractor_id": "p_02",
                    "title": "ZPD",
                    "query_text": "spaced repetition",
                },
            )["ok"]
            is True
        )
        assert (
            _call(
                18,
                "cortex_logbook",
                {
                    "action": "append",
                    "epoch_id": "ep-mcp",
                    "locus_index": 1,
                    "summary": "MCP start",
                },
            )["ok"]
            is True
        )
        assert (
            _call(
                19,
                "cortex_wunderkammer",
                {"action": "add", "domain": "research", "summary": "Observed drift anomaly"},
            )["ok"]
            is True
        )
        assert (
            _call(
                20,
                "cortex_capsule_synthesize",
                {
                    "action": "synthesize",
                    "idea": {"id": "MCP-1", "title": "Test", "problem": "Test offline"},
                },
            )["ok"]
            is True
        )
        exported = _call(21, "cortex_operad", {"action": "export", "wing": "research"})
        assert exported["ok"] is True
        assert _call(22, "cortex_sleep", {})["ok"] is True
        assert _call(23, "cortex_status", {})["ok"] is True
        assert _call(24, "cortex_mve", {"suite": "all"})["verdict"] == "MVE_PASS"


def test_mcp_serve_stdio_stream(tmp_path: Path) -> None:
    repo = tmp_path / "stdio_repo"
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        "{not-json",
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
    ]
    in_stream = io.StringIO("\n".join(lines) + "\n")
    out_stream = io.StringIO()
    exit_code = mcp_server.serve_stdio(repo, stdin=in_stream, stdout=out_stream)
    assert exit_code == 0

    responses = [json.loads(line) for line in out_stream.getvalue().splitlines() if line.strip()]
    assert len(responses) == 3
    assert responses[0]["id"] == 1
    assert responses[1]["error"]["code"] == -32700
    assert responses[2]["id"] == 2
    assert len(responses[2]["result"]["tools"]) == len(EXPECTED_MCP_TOOLS)


def test_cli_blocks_git_export_target_and_enforces_stdout_cap(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = tmp_path / "cli_cap_repo"
    _run_cli(["init", "--repo", str(repo), "--json"], capsys)
    out_path = str(repo / ".git" / "evil.json")
    code, payload, _ = _run_cli(
        [
            "operad",
            "export",
            "--repo",
            str(repo),
            "--wing",
            "codebase",
            "--out",
            out_path,
            "--json",
        ],
        capsys,
    )
    assert code == EXIT_GATE0_BLOCK
    assert ".git" in str(payload.get("error", ""))

    long_err = "z" * (MAX_OUTPUT_CHARS + 500)
    code_err, _, raw_err = _run_cli(
        ["switch", "1", "--repo", str(repo), "--wing", long_err, "--json"], capsys
    )
    assert code_err == EXIT_INVALID_ARGS
    assert len(raw_err) <= MAX_OUTPUT_CHARS


def test_mcp_attractor_pin_refreshes_existing_cache(tmp_path: Path) -> None:
    repo = tmp_path / "attr_cache_repo"
    with RustBridge(force_fallback=True) as bridge:
        mcp_server.handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "cortex_init", "arguments": {}},
            },
            repo_path=repo,
            bridge=bridge,
        )
        mcp_server.handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "cortex_sleep", "arguments": {}},
            },
            repo_path=repo,
            bridge=bridge,
        )
        mcp_server.handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "cortex_attractor",
                    "arguments": {
                        "action": "pin",
                        "attractor_id": "qa_01",
                        "title": "Quantum Annealing",
                        "query_text": "adiabatic quantum annealing optimization",
                    },
                },
            },
            repo_path=repo,
            bridge=bridge,
        )
        scored = mcp_server.handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "cortex_attractor",
                    "arguments": {
                        "action": "score",
                        "drawer_text": "adiabatic quantum annealing optimization",
                    },
                },
            },
            repo_path=repo,
            bridge=bridge,
        )
    scored_body = json.loads(scored["result"]["content"][0]["text"])
    hits = scored_body["hits"]
    assert any(h["attractor_id"] == "qa_01" for h in hits)
