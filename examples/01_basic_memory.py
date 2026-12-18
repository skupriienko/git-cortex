"""Basic git-cortex initialization, verbatim drawer commit, and read-only recall."""

from __future__ import annotations

import tempfile
from pathlib import Path

from git_cortex import (
    DrawerRecord,
    GitPlumbing,
    HallType,
    ReadOnlyMemoryClient,
    rebuild_cache,
)


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "memory-vault"
        plumbing = GitPlumbing(repo, use_reftable=True)
        plumbing.init_cortex_repo(preset="coding")
        plumbing.commit_drawer(
            DrawerRecord(
                drawer_id="arch-001",
                wing="architecture",
                hall=HallType.METHODOLOGICAL,
                room="storage",
                content="SQLite ?mode=ro sidecar keeps hot-path recall non-mutating.",
                aaak_cue="STORAGE:READONLY",
            )
        )
        rebuild_cache(plumbing)
        client = ReadOnlyMemoryClient(repo)
        print("Status:", client.status())
        print("Hits:", client.search("read-only sidecar", top_k=3))


if __name__ == "__main__":
    main()
