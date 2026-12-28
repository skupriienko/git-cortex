# Architecture — git-cortex

## Overview

`git-cortex` is structured as a modular, locally verifiable oss repository following strict separation between data ingestion/parsing, deterministic core logic, and output serialization/reporting.

## System Pipeline

```text
+--------------------+     +-----------------------+     +----------------------+
|   Inputs / Specs   | --> |   Core Logic / Parse  | --> |  Verified Outputs    |
| (files, args, API) |     | (deterministic rules) |     | (JSON, CSV, CLI/MCP) |
+--------------------+     +-----------------------+     +----------------------+
                                       |
                                       v
                           +-----------------------+
                           |  Validation & Guards  |
                           | (bounds, schema, SHA) |
                           +-----------------------+
```

## Module Responsibilities

| Layer | Responsibility | Failure Boundary |
| :--- | :--- | :--- |
| Input / Parser | Reads local files, CLI flags, or structured payloads | Fails closed on malformed input or missing paths |
| Core Engine | Applies deterministic domain logic and invariants | Pure functions; no silent exception swallowing |
| Output / Export | Formats UTF-8 CSV, Markdown, JSON, or MCP responses | Atomic writes and deterministic ordering |
| Verification | Automated tests and offline quickstart fixtures | CI-reproducible with zero external credentials |

## Data Flow & Design Principles

- **Offline-First:** Core functionality executes locally without requiring live third-party services.
- **Clean Boundaries:** Parsing, computation, and I/O remain decoupled for straightforward unit testing.
- **Explicit Errors:** Invalid inputs raise descriptive exceptions rather than silently producing corrupted output.
- **Minimal Dependencies:** Relies on standard library primitives and well-maintained ecosystem packages.
- **Documentation Sync:** Architecture diagrams and CLI/API tables stay aligned with repository entry points.

## Runtime Guarantees & Verification

- **Determinism:** All core algorithms avoid hidden mutable global state and produce reproducible outputs given identical inputs and seeds.
- **Safety Boundaries:** Input parsing enforces explicit bounds and sanitizes untrusted strings before rendering or persistence.
- **Rust–Python Parity:** Where a `rust/` crate is present (`#![forbid(unsafe_code)]`), Python fallback modules preserve 1:1 behavioral parity.
- **Zero Lock-In:** Local CLI execution requires no hosted SaaS backend, telemetry callback, or external API key.
- **Testing:** Run `pytest -q` (and `cargo test --manifest-path rust/Cargo.toml` when Rust is present) before releasing changes.

## Operational Runbook

1. Install dependencies in an isolated virtual environment (`uv venv && uv pip install -e .`).
2. Run the smoke test / quickstart example to confirm local environment integrity.
3. Execute automated checks and inspect exit codes (`0` = pass, non-zero = actionable failure).
4. Review diffs before tagging a release or updating documentation cross-links.

## Failure Modes & Effects Analysis (AIAG-VDA FMEA)

| ID | Failure Mode | Effect | S | O | D | Action Priority | Mitigation |
| :--- | :--- | :--- | :-: | :-: | :-: | :-: | :--- |
| F-01 | Malformed or unexpected input format | Parse error or incorrect output | 7 | 4 | 2 | Medium | Validate schema/inputs up front; fail closed |
| F-02 | Missing optional runtime dependency | Feature unavailable at runtime | 5 | 4 | 2 | Low | Guard optional imports and provide clear install hint |
| F-03 | Upstream markup or spec drift | Selector or contract mismatch | 6 | 4 | 3 | Medium | Pin offline test fixtures and surface explicit errors |
| F-04 | Unbounded resource usage on large input | High latency or memory spike | 6 | 3 | 2 | Low | Enforce explicit timeouts and input size caps |
| F-05 | Silent exception or partial write | Corrupted output artifact | 8 | 2 | 2 | Low | Propagate errors and avoid partial overwrite |

## Extension Points

- Add new fixture-backed tests under `tests/` whenever introducing parser or engine rules.
- Keep examples under `examples/` runnable offline so users can verify behavior in under 30 seconds.
- Document breaking interface changes in `CHANGELOG.md` and update `README.md` Quickstart snippets.

## See Also

- [README](../README.md)
- [Competitive Research](COMPETITIVE_RESEARCH.md)

## Security & Reliability Checklist

- Validate all external inputs (paths, CLI flags, XML/HTML payloads, JSON frames) before processing.
- Reject untrusted path traversal segments and avoid dynamic code evaluation (`eval`/`exec`).
- Pin explicit timeouts on any optional network operations (`<= 15` seconds by default).
- Enforce deterministic sorting when emitting CSV, JSON, or Markdown artifacts to prevent noisy diffs.
- Never embed credentials, tokens, or personal data in fixtures, logs, or committed configuration files.

## Troubleshooting Matrix

| Symptom | Likely Cause | Resolution |
| :--- | :--- | :--- |
| ImportError on optional dependency | Extra not installed in active venv | Install optional extra or run pure-stdlib fallback |
| Unexpected empty output | Input file empty or format mismatch | Run bundled quickstart fixture to verify parser |
| Test failure after local edit | Behavior drift or broken contract | Inspect `pytest -q` traceback and restore invariant |
| Slow execution on large file | Unbounded input or missing Rust build | Build optional Rust core or split large batch |

## Changelog & Versioning Guidance

- Follow Semantic Versioning (`MAJOR.MINOR.PATCH`) for CLI flags, public Python APIs, and output schemas.
- Document every breaking change in `CHANGELOG.md` before tagging a release.
