# Security Policy

## Reporting a Vulnerability

Please do not open public issues for security vulnerabilities.
Report privately via GitHub Security Advisories for this repository.

## Security Guarantees

- Zero mandatory third-party Python runtime dependencies (`dependencies = []`).
- Pure Safe Rust (`#![forbid(unsafe_code)]`) microkernel with explicit argv subprocess boundaries (`shell=False`).
- Gate-0 secret, token, and PII scrubbing prior to Git blob persistence.
- Read-only SQLite sidecar (`?mode=ro`) for hot-path memory queries.
