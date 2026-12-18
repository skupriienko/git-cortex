"""Orbital VaultRouter and 6-stage HookGovernor lifecycle demonstration."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from git_cortex import MAX_OUTPUT_CHARS, HookGovernor, VaultRouter


def _emit(label: str, payload: dict[str, object]) -> None:
    limit = min(MAX_OUTPUT_CHARS, 8000)
    text = f"{label}: {json.dumps(payload, sort_keys=True)}"
    print(text[:limit])


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        hub = Path(tmp) / "hub"
        router = VaultRouter(hub_dir=hub)
        gov = HookGovernor(router=router)
        _emit("SessionStart", gov.handle_event("SessionStart", workspace=tmp).to_dict())
        _emit(
            "PreInvocation",
            gov.handle_event(
                "PreInvocation",
                {"prompt": "Design a zero-dependency Git memory layer"},
                workspace=tmp,
            ).to_dict(),
        )
        post = gov.handle_event("PostToolUse", {"ok": True, "verified": True}).to_dict()
        _emit("PostToolUse", post)
        _emit("Stop", gov.handle_event("Stop").to_dict())


if __name__ == "__main__":
    main()
