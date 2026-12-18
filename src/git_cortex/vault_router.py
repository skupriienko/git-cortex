"""Generic 3-mode orbital VaultRouter with pluggable quarantine policy."""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from git_cortex.models import DEFAULT_WINGS


class VaultMode(StrEnum):
    """Workspace classification modes preventing memory pollution of user repos."""

    STANDALONE_SCRATCH = "standalone_scratch"
    PROJECT_ORBITAL = "project_orbital"
    NATIVE_IN_REPO = "native_in_repo"


@dataclass(frozen=True, slots=True)
class VaultRoute:
    """Resolved memory vault target and safety permissions for a workspace."""

    mode: VaultMode
    workspace_path: Path
    repo_root: Path | None
    vault_path: Path
    wing: str
    slug: str
    allow_repo_mutation: bool
    allow_raw_ingest: bool
    redacted_only: bool
    cache_path: Path

    def to_dict(self) -> dict[str, str | bool | None]:
        """Return a JSON-serializable summary of this route."""
        return {
            "mode": self.mode.value,
            "workspace_path": str(self.workspace_path),
            "repo_root": str(self.repo_root) if self.repo_root is not None else None,
            "vault_path": str(self.vault_path),
            "wing": self.wing,
            "slug": self.slug,
            "allow_repo_mutation": self.allow_repo_mutation,
            "allow_raw_ingest": self.allow_raw_ingest,
            "redacted_only": self.redacted_only,
            "cache_path": str(self.cache_path),
        }


def resolve_cortex_hub_dir() -> Path:
    """Resolve orbital hub root (``GIT_CORTEX_HUB_DIR`` or ``~/.local/share/git-cortex/hub``)."""
    env_dir = os.environ.get("GIT_CORTEX_HUB_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else (Path.home() / ".local" / "share")
    return (base / "git-cortex" / "hub").resolve()


def _safe_slug(name: str, *, fallback: str = "workspace") -> str:
    cleaned = re.sub(r"[^a-z0-9._-]+", "-", name.strip().lower()).strip(".-")
    return cleaned or fallback


def _find_git_root_and_dir(start: Path) -> tuple[Path | None, Path | None]:
    current = start if start.is_dir() else start.parent
    for candidate in (current, *current.parents):
        dot_git = candidate / ".git"
        if dot_git.is_dir():
            return candidate, dot_git
        if dot_git.is_file():
            try:
                raw = dot_git.read_text(encoding="utf-8", errors="ignore").strip()
            except OSError:
                return candidate, None
            if raw.lower().startswith("gitdir:"):
                raw_dir = raw.split(":", 1)[1].strip()
                git_dir = Path(raw_dir)
                if not git_dir.is_absolute():
                    git_dir = (candidate / git_dir).resolve()
                return candidate, git_dir
            return candidate, None
    return None, None


def _resolve_cache_file(vault_path: Path) -> Path:
    if (vault_path / "HEAD").is_file() and (vault_path / "objects").is_dir():
        return vault_path / "info" / "cortex_cache.sqlite3"
    _, git_dir = _find_git_root_and_dir(vault_path)
    if git_dir is not None:
        return git_dir / "info" / "cortex_cache.sqlite3"
    return vault_path / "info" / "cortex_cache.sqlite3"


QuarantinePolicy = Callable[[Path, str], bool]


class VaultRouter:
    """Classify a working directory into one of 3 safe storage modes."""

    def __init__(
        self,
        *,
        hub_dir: Path | str | None = None,
        quarantine_policy: QuarantinePolicy | None = None,
    ) -> None:
        self._hub_dir = (
            Path(hub_dir).expanduser().resolve()
            if hub_dir is not None
            else resolve_cortex_hub_dir()
        )
        self._quarantine_policy = quarantine_policy

    @property
    def hub_dir(self) -> Path:
        return self._hub_dir

    def classify(self, workspace: Path | str | None = None) -> VaultRoute:
        """Resolve the storage mode, vault path, and safety permissions for ``workspace``."""
        ws = (Path(workspace) if workspace is not None else Path.cwd()).expanduser().resolve()
        repo_root, git_dir = _find_git_root_and_dir(ws)

        if repo_root is None:
            digest = hashlib.sha256(ws.as_posix().encode("utf-8")).hexdigest()[:12]
            slug = _safe_slug(ws.name, fallback="scratch")
            vault = self._hub_dir / "scratch" / f"{slug}-{digest}"
            quarantined = bool(self._quarantine_policy and self._quarantine_policy(ws, slug))
            return VaultRoute(
                mode=VaultMode.STANDALONE_SCRATCH,
                workspace_path=ws,
                repo_root=None,
                vault_path=vault,
                wing=DEFAULT_WINGS[1],
                slug=slug,
                allow_repo_mutation=False,
                allow_raw_ingest=not quarantined,
                redacted_only=quarantined,
                cache_path=_resolve_cache_file(vault),
            )

        slug = _safe_slug(repo_root.name, fallback="repo")
        quarantined = bool(self._quarantine_policy and self._quarantine_policy(repo_root, slug))
        native_opt_in = git_dir is not None and (git_dir / "info" / "cortex_enabled").is_file()
        if native_opt_in and not quarantined:
            return VaultRoute(
                mode=VaultMode.NATIVE_IN_REPO,
                workspace_path=ws,
                repo_root=repo_root,
                vault_path=repo_root,
                wing=DEFAULT_WINGS[1],
                slug=slug,
                allow_repo_mutation=True,
                allow_raw_ingest=True,
                redacted_only=False,
                cache_path=_resolve_cache_file(repo_root),
            )

        digest = hashlib.sha256(repo_root.as_posix().encode("utf-8")).hexdigest()[:12]
        vault = self._hub_dir / "project" / f"{slug}-{digest}"
        return VaultRoute(
            mode=VaultMode.PROJECT_ORBITAL,
            workspace_path=ws,
            repo_root=repo_root,
            vault_path=vault,
            wing=DEFAULT_WINGS[1],
            slug=slug,
            allow_repo_mutation=False,
            allow_raw_ingest=not quarantined,
            redacted_only=quarantined,
            cache_path=_resolve_cache_file(vault),
        )
