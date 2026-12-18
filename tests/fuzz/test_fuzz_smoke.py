"""Fuzz tier smoke test for git-cortex."""

import git_cortex


def test_fuzz_tier_import() -> None:
    assert git_cortex is not None
