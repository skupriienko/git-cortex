"""Generic 6-stage lifecycle HookGovernor for Git-Cortex."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from git_cortex.cache import open_readonly_cache, query_hybrid_walk
from git_cortex.gates import scan_secrets_and_pii
from git_cortex.models import MAX_OUTPUT_CHARS
from git_cortex.vault_router import VaultRoute, VaultRouter

VALID_HOOK_EVENTS: tuple[str, ...] = (
    "SessionStart",
    "PreInvocation",
    "PreToolUse",
    "PostToolUse",
    "PostInvocation",
    "Stop",
)

_TRIVIAL_PROMPTS: frozenset[str] = frozenset(
    {
        "ok",
        "okay",
        "yes",
        "no",
        "y",
        "n",
        "thanks",
        "thx",
        "done",
        "ready",
        "continue",
        "go",
        "pwd",
        "ls",
    }
)
_SLASH_FAST_SKIP_RE = re.compile(r"^/(?:clear|compact|model|effort|usage|exit|help|status)\b", re.I)


@dataclass
class HookDecision:
    """Structured response returned by ``HookGovernor.handle_event``."""

    event: str
    allowed: bool = True
    state: str = "SESSION_BOOT"
    context: str = ""
    findings: list[str] = field(default_factory=list)
    route: dict[str, str | bool | None] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize decision into a bounded JSON-compatible dict."""
        return {
            "event": self.event,
            "allowed": self.allowed,
            "state": self.state,
            "context": self.context[:MAX_OUTPUT_CHARS],
            "findings": list(self.findings),
            "route": dict(self.route),
        }


class HookGovernor:
    """Generic 6-stage lifecycle governor with Gate-0 screening and ``?mode=ro`` recall."""

    def __init__(self, *, router: VaultRouter | None = None) -> None:
        self._router = router or VaultRouter()
        self._state = "SESSION_BOOT"
        self._verified = False
        self._strikes = 0

    @property
    def state(self) -> str:
        return self._state

    @staticmethod
    def _env_disabled() -> bool:
        val = os.environ.get("GIT_CORTEX_HOOKS_DISABLED", "").strip().lower()
        return val in {"1", "true", "yes"}

    def _handle_pre_invocation(self, data: dict[str, Any], route: VaultRoute) -> HookDecision:
        prompt = str(data.get("prompt") or "").strip()
        if not prompt or prompt.lower() in _TRIVIAL_PROMPTS or _SLASH_FAST_SKIP_RE.match(prompt):
            self._state = "TRIVIAL_FAST_SKIP"
            return HookDecision(event="PreInvocation", state=self._state, route=route.to_dict())
        findings = scan_secrets_and_pii(prompt)
        if findings:
            self._state = "TERM_BLOCK_OR_ESCALATE"
            return HookDecision(
                event="PreInvocation",
                allowed=False,
                state=self._state,
                findings=findings,
                route=route.to_dict(),
            )
        self._state = "HYBRID_RECALL"
        ctx = ""
        if route.cache_path.is_file() and route.cache_path.stat().st_size > 0:
            conn = open_readonly_cache(route.cache_path)
            try:
                hits = query_hybrid_walk(route.vault_path, prompt, top_k=3)
                ctx = "\n".join(f"[{h.wing}/{h.room}] {h.snippet}" for h in hits)
            finally:
                conn.close()
        return HookDecision(
            event="PreInvocation", state=self._state, context=ctx, route=route.to_dict()
        )

    def _handle_pre_tool_use(self, data: dict[str, Any], route: VaultRoute) -> HookDecision:
        self._state = "PRETOOL_POLICY_GUARD"
        findings = scan_secrets_and_pii(str(data.get("command") or ""))
        if findings:
            self._state = "TERM_BLOCK_OR_ESCALATE"
            return HookDecision(
                event="PreToolUse",
                allowed=False,
                state=self._state,
                findings=findings,
                route=route.to_dict(),
            )
        return HookDecision(event="PreToolUse", state=self._state, route=route.to_dict())

    def _handle_post_tool_use(self, data: dict[str, Any], route: VaultRoute) -> HookDecision:
        if bool(data.get("ok", True)):
            verified = bool(data.get("verified"))
            self._state = "POSTTOOL_VERIFY_LATCH" if verified else "POSTTOOL_STAGE_CAPTURE"
            if verified:
                self._verified = True
        else:
            self._strikes += 1
            self._state = "POSTTOOL_RECOVERY_STAGE"
        return HookDecision(event="PostToolUse", state=self._state, route=route.to_dict())

    def handle_event(
        self,
        event: str,
        payload: dict[str, Any] | None = None,
        *,
        workspace: Path | str | None = None,
    ) -> HookDecision:
        """Process one of the 6 canonical lifecycle hook events."""
        if self._env_disabled():
            return HookDecision(event=event, allowed=True, state="TERM_SILENT_PASS")
        if event not in VALID_HOOK_EVENTS:
            return HookDecision(event=event, allowed=True, state=self._state)

        data = payload or {}
        route: VaultRoute = self._router.classify(workspace)
        if event == "SessionStart":
            self._state = "FOCUS_RESTORED"
            return HookDecision(event=event, state=self._state, route=route.to_dict())
        if event == "PreInvocation":
            return self._handle_pre_invocation(data, route)
        if event == "PreToolUse":
            return self._handle_pre_tool_use(data, route)
        if event == "PostToolUse":
            return self._handle_post_tool_use(data, route)
        if event == "PostInvocation":
            self._state = "POSTINVOCATION_IDLE"
            return HookDecision(event=event, state=self._state, route=route.to_dict())
        self._state = "TERM_MEMORY_COMMITTED" if self._verified else "TERM_SILENT_PASS"
        return HookDecision(event=event, state=self._state, route=route.to_dict())
