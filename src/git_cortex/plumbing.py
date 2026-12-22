"""Git 2.53+ / 2.98 / 3.0+ plumbing engine for git-cortex.

Supports SHA-1 & SHA-256 object formats, reftable ref storage, explicit bare-repo
``--git-dir`` isolation (Git 3.0 ``safe.bareRepository=explicit``), notes, focus slots,
replace-grafts, and attractors.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess  # nosec B404
import tempfile
import threading
import time
import weakref
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn

from git_cortex.gates import install_hooks
from git_cortex.models import (
    COWAN_MAX_SLOTS,
    EXIT_FILTER_OR_CAUSAL_BLOCK,
    EXIT_GATE0_BLOCK,
    EXIT_INVALID_ARGS,
    EXIT_MISSING_SHA,
    EXIT_WIP_LIMIT,
    VSM_WINGS,
    AttractorSpec,
    CapacityError,
    CaptainLogEntry,
    DrawerRecord,
    FocusSlotState,
    GitCortexError,
)

_MAX_ATTRACTORS = 12
_GIT_BIN = shutil.which("git") or "/usr/bin/git"
_REF_TX_THREAD_LOCKS: dict[Path, threading.RLock] = {}
_REF_TX_DICT_LOCK = threading.Lock()
_REF_TX_LOCAL = threading.local()
_EXCLUDE_PATTERNS: tuple[str, ...] = (
    "cortex_cache.sqlite3*",
    "focus_index_*",
    "wing_index_*",
    "*.lock",
    "focus_slots.json",
    "empty_root_commit",
)


def _utc_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_notes_ref(notes_ref: str, *, worker_id: str | None = None) -> str:
    clean = notes_ref.strip()
    if worker_id:
        raw_suffix = clean.removeprefix("refs/notes/").strip("/")
        suffix = re.sub(r"/+", "/", raw_suffix) or "tunnels"
        safe_wid = re.sub(r"[^A-Za-z0-9._-]+", "_", worker_id.strip()).strip("./_")
        safe_wid = re.sub(r"\.{2,}", "_", safe_wid).strip("./_") or "worker"
        if safe_wid.endswith(".lock"):
            safe_wid = f"{safe_wid}_shard"
        return f"refs/notes/workers/{safe_wid}/{suffix}"
    if clean.startswith("refs/notes/"):
        return re.sub(r"/+", "/", clean).rstrip("/") or "refs/notes/tunnels"
    stripped = re.sub(r"/+", "/", clean.strip("/")) or "tunnels"
    return f"refs/notes/{stripped}"


def _terminate_symref_box(proc_box: list[subprocess.Popen[str] | None]) -> None:
    proc = proc_box[0]
    if proc is None:
        return
    try:
        if proc.stdin is not None:
            with contextlib.suppress(OSError):
                proc.stdin.close()
        if proc.stdout is not None:
            with contextlib.suppress(OSError):
                proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=1.0)
    except OSError:
        pass
    finally:
        proc_box[0] = None


class GitPlumbing:
    """Low-level Git plumbing interface using shell=False subprocesses and flock."""

    def __init__(
        self,
        repo_path: Path | str,
        *,
        use_reftable: bool = True,
        object_format: str | None = None,
    ) -> None:
        self._repo_path = Path(repo_path).resolve()
        self._use_reftable = use_reftable
        self._requested_object_format = (object_format or "").strip().lower() or None
        self._git_dir_cache: Path | None = None
        self._object_format_cache: str | None = None
        self._ref_storage_cache: str | None = None
        self._slot_meta_cache: dict[str, dict[str, str]] | None = None
        self._slot_meta_sig: tuple[int, int] | None = None
        self._symref_box: list[subprocess.Popen[str] | None] = [None]
        self._symref_finalizer = weakref.finalize(self, _terminate_symref_box, self._symref_box)
        base_env = os.environ.copy()
        base_env.setdefault("GIT_AUTHOR_NAME", "GitCortex")
        base_env.setdefault("GIT_AUTHOR_EMAIL", "cortex@test.local")
        base_env.setdefault("GIT_COMMITTER_NAME", "GitCortex")
        base_env.setdefault("GIT_COMMITTER_EMAIL", "cortex@test.local")
        self._base_env = base_env

    @property
    def repo_path(self) -> Path:
        return self._repo_path

    @property
    def git_dir(self) -> Path:
        if self._git_dir_cache is not None and self._git_dir_cache.exists():
            return self._git_dir_cache
        dot_git = self._repo_path / ".git"
        if dot_git.is_dir():
            self._git_dir_cache = dot_git
            return dot_git
        if dot_git.is_file():
            content = dot_git.read_text(encoding="utf-8").strip()
            if content.startswith("gitdir:"):
                raw = Path(content.split(":", 1)[1].strip())
                resolved = raw if raw.is_absolute() else (self._repo_path / raw).resolve()
                self._git_dir_cache = resolved
                return resolved
        if (self._repo_path / "HEAD").is_file():
            self._git_dir_cache = self._repo_path
            return self._repo_path
        return dot_git

    def _is_bare_repo_root(self) -> bool:
        return not (self._repo_path / ".git").exists() and (self._repo_path / "HEAD").is_file()

    def _build_git_cmd(self, args: list[str]) -> list[str]:
        # Spec §1.2 & §1.6: immune to global SSH/GPG signing hangs and Git 3.0
        # safe.bareRepository=explicit on bare cortex vaults.
        cmd: list[str] = [_GIT_BIN, "-c", "commit.gpgsign=false", "-c", "tag.gpgSign=false"]
        is_init = bool(args) and args[0] == "init"
        if not is_init and "--git-dir" not in args and self._is_bare_repo_root():
            cmd.extend(["--git-dir", str(self.git_dir)])
        cmd.extend(args)
        return cmd

    def _read_config_value_fast(self, section_name: str, key_name: str) -> str:
        cfg_path = self.git_dir / "config"
        if not cfg_path.is_file():
            return ""
        target_sec = section_name.strip().lower()
        target_key = key_name.strip().lower()
        cur_sec = ""
        try:
            text = cfg_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith(("#", ";")):
                continue
            if line.startswith("[") and line.endswith("]"):
                cur_sec = line[1:-1].strip().lower()
                continue
            if cur_sec == target_sec and "=" in line:
                k, v = line.split("=", 1)
                if k.strip().lower() == target_key:
                    return v.strip().strip('"').strip("'").lower()
        return ""

    @property
    def object_format(self) -> str:
        """Return active repository hash algorithm ('sha1' or 'sha256') (# Spec §1.1)."""
        if self._object_format_cache is not None:
            return self._object_format_cache
        fast_val = self._read_config_value_fast("extensions", "objectformat")
        if fast_val in ("sha1", "sha256"):
            self._object_format_cache = fast_val
            return fast_val
        res = self.run_git(["rev-parse", "--show-object-format"], check=False)
        detected = res.stdout.strip().lower() if res.returncode == 0 else ""
        fmt = detected if detected in ("sha1", "sha256") else "sha1"
        self._object_format_cache = fmt
        return fmt

    def run_git(
        self,
        args: list[str],
        *,
        stdin_text: str | None = None,
        env_overrides: dict[str, str] | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        env = self._base_env
        if env_overrides:
            env = {**self._base_env, **env_overrides}
        proc = subprocess.run(  # noqa: S603  # nosec B603
            self._build_git_cmd(args),
            cwd=str(self._repo_path),
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=30,
            check=False,
        )
        if check and proc.returncode != 0:
            raise GitCortexError(
                f"git {' '.join(args)} failed (rc={proc.returncode}): {proc.stderr.strip()}",
                exit_code=EXIT_INVALID_ARGS,
            )
        return proc

    def _run_git_bytes(
        self,
        args: list[str],
        *,
        stdin_bytes: bytes | None = None,
        env_overrides: dict[str, str] | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[bytes]:
        env = self._base_env
        if env_overrides:
            env = {**self._base_env, **env_overrides}
        proc = subprocess.run(  # noqa: S603  # nosec B603
            self._build_git_cmd(args),
            cwd=str(self._repo_path),
            input=stdin_bytes,
            capture_output=True,
            env=env,
            timeout=30,
            check=False,
        )
        if check and proc.returncode != 0:
            raise GitCortexError(
                f"git {' '.join(args)} failed (rc={proc.returncode}): "
                f"{proc.stderr.decode(errors='replace').strip()}",
                exit_code=EXIT_INVALID_ARGS,
            )
        return proc

    def _configure_exclude(self, info_dir: Path) -> None:
        exclude_path = info_dir / "exclude"
        existing = (
            exclude_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if exclude_path.is_file()
            else []
        )
        missing = [pat for pat in _EXCLUDE_PATTERNS if pat not in existing]
        if missing or not exclude_path.is_file():
            combined = existing + missing
            exclude_path.write_text("\n".join(combined) + "\n", encoding="utf-8")

    def _seed_vsm_wings(self, wings: tuple[str, ...] | None = None) -> int:
        target_wings = wings if wings is not None else tuple(VSM_WINGS)
        with self._ref_tx_lock():
            res = self.run_git(["for-each-ref", "--format=%(refname)", "refs/wings/"], check=False)
            existing = {ln.strip() for ln in res.stdout.splitlines() if ln.strip()}
            missing = [f"refs/wings/{w}" for w in target_wings if f"refs/wings/{w}" not in existing]
            if not missing:
                return 0
            root_oid = self._ensure_empty_commit()
            tx = (
                "start\n"
                + "".join(f"create {ref} {root_oid}\n" for ref in missing)
                + "prepare\ncommit\n"
            )
            self.run_git(
                ["-c", "core.filesRefLockTimeout=5000", "update-ref", "--stdin"],
                stdin_text=tx,
            )
            return len(missing)

    def _detect_ref_storage(self) -> str:
        if self._ref_storage_cache is not None:
            ref_storage = self._ref_storage_cache
        else:
            fast_cfg = self._read_config_value_fast("extensions", "refstorage")
            if fast_cfg:
                ref_storage = fast_cfg
            elif (self.git_dir / "reftable").is_dir():
                ref_storage = "reftable"
            else:
                cfg_storage = self.run_git(
                    ["config", "--get", "extensions.refStorage"], check=False
                ).stdout.strip()
                ref_storage = cfg_storage or "files"
            self._ref_storage_cache = ref_storage
        if self._use_reftable and ref_storage != "reftable":
            raise GitCortexError(
                f"Expected reftable backend, got '{ref_storage}'",
                exit_code=EXIT_INVALID_ARGS,
            )
        return ref_storage

    def probe_remote_object_format(self, remote: str = "origin") -> str | None:
        """Probe remote SHA-1/SHA-256 format via Git 2.98 ls-remote --show-object-format."""
        res = self.run_git(["ls-remote", "--show-object-format", remote], check=False)
        if res.returncode != 0:
            return None
        for line in res.stdout.splitlines():
            low = line.strip().lower()
            if "sha256" in low:
                return "sha256"
            if "sha1" in low:
                return "sha1"
        return None

    def _write_cortex_config(
        self, info_dir: Path, *, preset: str, wing_mode: str, explicit: bool
    ) -> tuple[str, str]:
        cfg_path = info_dir / "cortex_config.json"
        payload: dict[str, Any] = {}
        if cfg_path.is_file():
            with contextlib.suppress(OSError, json.JSONDecodeError):
                loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    payload = loaded
        if explicit or "preset" not in payload:
            payload["preset"] = preset
        if explicit or "wing_mode" not in payload:
            payload["wing_mode"] = wing_mode
        cfg_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return str(payload["preset"]), str(payload["wing_mode"])

    def _resolve_requested_object_format(self, object_format: str | None) -> str:
        raw = (
            object_format
            or self._requested_object_format
            or os.environ.get("GIT_CORTEX_OBJECT_FORMAT")
            or "auto"
        ).strip().lower()
        if raw not in ("auto", "sha1", "sha256"):
            raise GitCortexError(
                f"Unsupported object_format {raw!r}; expected 'auto', 'sha1', or 'sha256'",
                exit_code=EXIT_INVALID_ARGS,
            )
        return raw

    def _bootstrap_git_repo_and_config(self, *, bare: bool, eff_obj_fmt: str) -> None:
        self._repo_path.mkdir(parents=True, exist_ok=True)
        already_init = (self._repo_path / ".git").exists() or (self._repo_path / "HEAD").is_file()
        if not already_init:
            init_args = ["init", "-b", "main"]
            if bare:
                init_args.append("--bare")
            if self._use_reftable:
                init_args.append("--ref-format=reftable")
            if eff_obj_fmt in ("sha1", "sha256"):
                init_args.append(f"--object-format={eff_obj_fmt}")
            self.run_git(init_args)
            self._git_dir_cache = None
            self._object_format_cache = None
            self._ref_storage_cache = None

        for cfg_key, cfg_val in (
            ("user.name", "GitCortex"),
            ("user.email", "cortex@test.local"),
            ("index.sparse", "true"),
            ("core.splitIndex", "false"),
            ("transfer.connectivityCheck", "auto"),
            ("fetch.writeCommitGraph", "true"),
        ):
            self.run_git(["config", cfg_key, cfg_val])

    def init_cortex_repo(
        self,
        *,
        bare: bool = False,
        seed_workspace_path: Path | None = None,
        preset: str | None = None,
        wing_mode: str | None = None,
        object_format: str | None = None,
    ) -> dict[str, Any]:
        eff_preset = (preset or "strict").strip().lower()
        if eff_preset not in ("general", "coding", "strict", "research"):
            raise GitCortexError(
                f"Unsupported preset {preset!r}; "
                "expected 'general', 'coding', 'research', or 'strict'",
                exit_code=EXIT_INVALID_ARGS,
            )
        eff_wing_mode = wing_mode or ("strict_vsm" if eff_preset == "strict" else "dynamic")
        eff_obj_fmt = self._resolve_requested_object_format(object_format)
        self._bootstrap_git_repo_and_config(bare=bare, eff_obj_fmt=eff_obj_fmt)

        info_dir = self.git_dir / "info"
        info_dir.mkdir(parents=True, exist_ok=True)
        for lock_name in ("cortex_maint.lock", "cortex_ref_tx.lock"):
            lock_file = info_dir / lock_name
            lock_file.touch(mode=0o600, exist_ok=True)
        self._configure_exclude(info_dir)
        final_preset, final_wing_mode = self._write_cortex_config(
            info_dir,
            preset=eff_preset,
            wing_mode=eff_wing_mode,
            explicit=(preset is not None or wing_mode is not None),
        )
        hooks = install_hooks(self._repo_path)
        ref_storage = self._detect_ref_storage()
        active_obj_fmt = self.object_format

        seed_wings: tuple[str, ...] | None = None
        if final_preset == "general":
            seed_wings = ("general",)
        elif final_preset == "coding":
            seed_wings = ("coding", "general")
        seeded_wings = self._seed_vsm_wings(seed_wings)
        slots = self.get_focus_slots()
        if not slots:
            default_wing = "general" if final_preset == "general" else "coding"
            self.switch_focus_slot(1, wing=default_wing, room="general")

        seed_import: dict[str, Any] | None = None
        if seed_workspace_path is not None:
            from git_cortex.capsule_bridge import import_memory_capsule  # noqa: PLC0415

            seed_import = import_memory_capsule(self, Path(seed_workspace_path))

        return {
            "ok": True,
            "repo_path": str(self._repo_path),
            "git_dir": str(self.git_dir),
            "bare": bare,
            "ref_storage": ref_storage,
            "object_format": active_obj_fmt,
            "preset": final_preset,
            "wing_mode": final_wing_mode,
            "seeded_wings": seeded_wings,
            "hooks": {k: str(v) for k, v in hooks.items()},
            "seed_workspace_path": str(seed_workspace_path) if seed_workspace_path else None,
            "seed_import": seed_import,
        }

    @contextlib.contextmanager
    def maintenance_flock(self) -> Iterator[None]:
        info_dir = self.git_dir / "info"
        info_dir.mkdir(parents=True, exist_ok=True)
        lock_path = info_dir / "cortex_maint.lock"
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    @contextlib.contextmanager
    def _ref_tx_lock(self) -> Iterator[None]:
        gdir = self.git_dir
        with _REF_TX_DICT_LOCK:
            tlock = _REF_TX_THREAD_LOCKS.get(gdir)
            if tlock is None:
                tlock = threading.RLock()
                _REF_TX_THREAD_LOCKS[gdir] = tlock
        depths: dict[Path, int] | None = getattr(_REF_TX_LOCAL, "depths", None)
        if depths is None:
            depths = {}
            _REF_TX_LOCAL.depths = depths
        with tlock:
            depth = depths.get(gdir, 0)
            fd: int | None = None
            if depth == 0:
                info_dir = gdir / "info"
                info_dir.mkdir(parents=True, exist_ok=True)
                lock_path = info_dir / "cortex_ref_tx.lock"
                fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
                fcntl.flock(fd, fcntl.LOCK_EX)
            depths[gdir] = depth + 1
            try:
                yield
            finally:
                depths[gdir] = depth
                if fd is not None:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                    finally:
                        os.close(fd)

    @contextlib.contextmanager
    def ref_tx_lock(self) -> Iterator[None]:
        """Public reentrant process + thread lock guarding ref/index transactions."""
        with self._ref_tx_lock():
            yield

    def _run_git_lock_retry(
        self, args: list[str], *, stdin_text: str | None = None, attempts: int = 3
    ) -> subprocess.CompletedProcess[str]:
        last_err: GitCortexError | None = None
        for idx in range(attempts):
            try:
                return self.run_git(args, stdin_text=stdin_text)
            except GitCortexError as exc:
                low = str(exc).lower()
                transient = any(
                    tok in low for tok in ("cannot lock ref", "transaction prepare", "locked")
                )
                last_err = exc
                if not transient or idx + 1 >= attempts:
                    raise
                time.sleep(0.025 * (idx + 1))
        if last_err is not None:
            raise last_err
        raise GitCortexError(
            f"git {' '.join(args)} failed after retries",
            exit_code=EXIT_INVALID_ARGS,
        )

    def _cas_update_ref(self, ref_name: str, new_oid: str, old_oid: str | None) -> None:
        if old_oid is None:
            tx = f"start\ncreate {ref_name} {new_oid}\nprepare\ncommit\n"
        else:
            tx = f"start\nupdate {ref_name} {new_oid} {old_oid}\nprepare\ncommit\n"
        self._run_git_lock_retry(
            ["-c", "core.filesRefLockTimeout=5000", "update-ref", "--stdin"],
            stdin_text=tx,
        )

    def _cas_delete_ref(self, ref_name: str, old_oid: str) -> None:
        tx = f"start\ndelete {ref_name} {old_oid}\nprepare\ncommit\n"
        self.run_git(
            ["-c", "core.filesRefLockTimeout=5000", "update-ref", "--stdin"],
            stdin_text=tx,
        )

    def hash_object(self, content: str | bytes, *, write: bool = True) -> str:
        raw = content.encode("utf-8") if isinstance(content, str) else content
        args = ["hash-object", "--stdin"]
        if write:
            args.insert(1, "-w")
        res = self._run_git_bytes(args, stdin_bytes=raw)
        return res.stdout.decode("utf-8").strip()

    def cat_file_batch(self, oids: list[str]) -> dict[str, bytes]:
        if not oids:
            return {}
        unique_oids = list(dict.fromkeys(o.strip() for o in oids if o.strip()))
        if not unique_oids:
            return {}
        stdin_bytes = ("\n".join(unique_oids) + "\n").encode("utf-8")
        proc = self._run_git_bytes(["cat-file", "--batch"], stdin_bytes=stdin_bytes)
        raw = proc.stdout
        out: dict[str, bytes] = {}
        pos = 0
        total = len(raw)
        while pos < total:
            nl = raw.find(b"\n", pos)
            if nl == -1:
                break
            header = raw[pos:nl].decode("utf-8", errors="replace")
            pos = nl + 1
            parts = header.split()
            if len(parts) >= 2 and parts[1] == "missing":
                continue
            if len(parts) < 3:
                continue
            oid = parts[0]
            try:
                size = int(parts[2])
            except ValueError:
                break
            out[oid] = raw[pos : pos + size]
            pos += size
            if pos < total and raw[pos : pos + 1] == b"\n":
                pos += 1
        return out

    def _resolve_ref(self, ref_name: str) -> str | None:
        res = self.run_git(["rev-parse", "--verify", "--quiet", ref_name], check=False)
        if res.returncode != 0:
            return None
        return res.stdout.strip() or None

    def _ensure_empty_commit(self) -> str:
        empty_tree = self.run_git(["mktree"], stdin_text="").stdout.strip()
        return self.run_git(
            ["commit-tree", empty_tree], stdin_text="cortex: root anchor\n"
        ).stdout.strip()

    @staticmethod
    def _render_drawer_blob_content(drawer: DrawerRecord, src_path: str, src_blob: str) -> str:
        fields: list[tuple[str, str]] = []
        if drawer.created_at:
            fields.append(("created_at", drawer.created_at.replace("\n", " ").strip()))
        if src_path:
            fields.append(("source_path", src_path))
        if src_blob:
            fields.append(("source_blob_sha", src_blob))
        if not fields:
            return drawer.content
        lines = drawer.content.splitlines()
        if lines and lines[0].strip() == "---":
            end_idx = next(
                (i for i in range(1, min(len(lines), 40)) if lines[i].strip() == "---"),
                -1,
            )
            if end_idx > 0:
                existing_keys = {
                    ln.split(":", 1)[0].strip().lower() for ln in lines[1:end_idx] if ":" in ln
                }
                extra = [f"{k}: {v}" for k, v in fields if k not in existing_keys]
                if not extra:
                    return drawer.content
                return "\n".join(lines[:end_idx] + extra + lines[end_idx:])
        fm_lines = ["---", *(f"{k}: {v}" for k, v in fields), "---"]
        return "\n".join(fm_lines) + ("\n" + drawer.content if drawer.content else "\n")

    @staticmethod
    def _git_blob_sha(raw: bytes, *, sha256: bool = False) -> str:
        header = f"blob {len(raw)}\0".encode("ascii")
        if sha256:
            return hashlib.sha256(header + raw).hexdigest()
        return hashlib.sha1(header + raw, usedforsecurity=False).hexdigest()

    @staticmethod
    def _raise_fast_import_error(rc: int, stderr_bytes: bytes) -> NoReturn:
        stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()
        if any(
            tok in stderr_text
            for tok in ("GATE0_BLOCK", "PROTECTED_REF_BLOCKED", "private_key", "email_pii")
        ):
            raise GitCortexError(stderr_text or "Gate-0 blocked", exit_code=EXIT_GATE0_BLOCK)
        if "COWAN_" in stderr_text:
            raise GitCortexError(stderr_text, exit_code=EXIT_WIP_LIMIT)
        if "SMT_UNSAT" in stderr_text:
            raise GitCortexError(stderr_text, exit_code=EXIT_FILTER_OR_CAUSAL_BLOCK)
        raise GitCortexError(
            f"git fast-import failed (rc={rc}): {stderr_text}",
            exit_code=EXIT_INVALID_ARGS,
        )

    @staticmethod
    def _build_drawer_commit_msg(
        drawer: DrawerRecord,
        blob_sha: str,
        cue_clean: str,
        src_path: str,
        src_blob: str,
    ) -> str:
        msg_lines = [
            f"engram({drawer.wing}/{drawer.room}): {drawer.drawer_id}",
            "",
            f"Wing: {drawer.wing}",
            f"Hall: {drawer.hall.value}",
            f"Room: {drawer.room}",
            f"Drawer-ID: {drawer.drawer_id}",
            f"Blob-SHA: {blob_sha}",
        ]
        if cue_clean:
            msg_lines.append(f"AAAK-Cue: {cue_clean}")
        if src_path and "Source-Path" not in drawer.trailers:
            msg_lines.append(f"Source-Path: {src_path}")
        if src_blob and "Source-Blob-SHA" not in drawer.trailers:
            msg_lines.append(f"Source-Blob-SHA: {src_blob}")
        for k, v in sorted(drawer.trailers.items()):
            clean_v = str(v).replace("\n", " ").replace("\r", " ").strip()
            if k == "Source-Blob-SHA" and not clean_v and src_blob:
                clean_v = src_blob
            msg_lines.append(f"{k}: {clean_v}")
        return "\n".join(msg_lines) + "\n"

    @staticmethod
    def _append_fast_import_commit(
        chunks: list[bytes],
        target_ref: str,
        mark_id: int | None,
        parent_spec: str | None,
        commit_msg: str,
        drawer_rel_path: str,
        blob_bytes: bytes,
        index_aaak_bytes: bytes,
    ) -> None:
        msg_bytes = commit_msg.encode()
        chunks.append(f"commit {target_ref}\n".encode())
        if mark_id is not None:
            chunks.append(f"mark :{mark_id}\n".encode("ascii"))
        chunks.append(b"author GitCortex <cortex@test.local> now\n")
        chunks.append(b"committer GitCortex <cortex@test.local> now\n")
        chunks.append(f"data {len(msg_bytes)}\n".encode("ascii") + msg_bytes + b"\n")
        if parent_spec:
            chunks.append(f"from {parent_spec}\n".encode())
        chunks.append(f"M 100644 inline {drawer_rel_path}\n".encode())
        chunks.append(f"data {len(blob_bytes)}\n".encode("ascii") + blob_bytes + b"\n")
        chunks.append(b"M 100644 inline INDEX.aaak\n")
        chunks.append(f"data {len(index_aaak_bytes)}\n".encode("ascii") + index_aaak_bytes + b"\n")

    def _prepare_drawer_payload(
        self, drawer: DrawerRecord
    ) -> tuple[str, str, bytes, str, str, str]:
        src_path = (
            (drawer.source_path or drawer.trailers.get("Source-Path", ""))
            .replace("\n", " ")
            .replace("\r", " ")
            .strip()
        )
        src_blob = (
            (drawer.source_blob_sha or drawer.trailers.get("Source-Blob-SHA", ""))
            .replace("\n", " ")
            .replace("\r", " ")
            .strip()
        )
        if src_path and not src_blob:
            rev_proc = self.run_git(["rev-parse", "--verify", f"HEAD:{src_path}"], check=False)
            if rev_proc.returncode == 0:
                src_blob = rev_proc.stdout.strip()
        blob_content = self._render_drawer_blob_content(drawer, src_path, src_blob)
        blob_bytes = blob_content.encode("utf-8")
        blob_sha = self._git_blob_sha(blob_bytes, sha256=(self.object_format == "sha256"))
        cue_clean = drawer.aaak_cue.replace("\n", " ").replace("\r", " ").replace("|", "/").strip()
        commit_msg = self._build_drawer_commit_msg(drawer, blob_sha, cue_clean, src_path, src_blob)
        drawer_rel_path = f"drawers/{drawer.hall.value}/{drawer.room}/{drawer.drawer_id}.md"
        return blob_sha, cue_clean, blob_bytes, commit_msg, drawer_rel_path, src_blob

    def _load_wing_aaak_entries(
        self,
        old_tip: str | None,
        idx_tip_file: Path,
        idx_aaak_file: Path,
    ) -> dict[str, str]:
        if (
            old_tip is not None
            and idx_tip_file.is_file()
            and idx_aaak_file.is_file()
            and idx_tip_file.read_text(encoding="utf-8", errors="replace").strip() == old_tip
        ):
            return {
                line.split("|", 1)[0]: line
                for line in idx_aaak_file.read_text(encoding="utf-8", errors="replace").splitlines()
                if "|" in line
            }
        return self._read_wing_index_entries(old_tip, None)

    def _read_tip_fast(self, target_ref: str) -> str:
        if self._ref_storage_cache != "reftable":
            loose_ref = self.git_dir / target_ref
            if loose_ref.is_file():
                val = loose_ref.read_text(encoding="utf-8", errors="replace").strip()
                if val and not val.startswith("ref:"):
                    return val
        return self._resolve_ref(target_ref) or ""

    def commit_drawer(
        self, drawer: DrawerRecord, *, ref_name: str | None = None
    ) -> tuple[str, str]:
        target_ref = ref_name or f"refs/wings/{drawer.wing}"
        blob_sha, cue_clean, blob_bytes, commit_msg, drawer_rel_path, _ = (
            self._prepare_drawer_payload(drawer)
        )
        info_dir = self.git_dir / "info"
        info_dir.mkdir(parents=True, exist_ok=True)
        safe_wing = drawer.wing.replace("/", "_")
        idx_tip_file = info_dir / f"wing_index_{safe_wing}.tip"
        idx_aaak_file = info_dir / f"wing_index_{safe_wing}.aaak"

        marks_path = info_dir / f"single_marks_{os.getpid()}_{threading.get_ident()}.txt"

        with self._ref_tx_lock():
            old_tip = self._read_tip_fast(target_ref) or None
            existing_index_entries = self._load_wing_aaak_entries(
                old_tip, idx_tip_file, idx_aaak_file
            )
            existing_index_entries[drawer.drawer_id] = (
                f"{drawer.drawer_id}|{drawer.hall.value}|{drawer.room}|{blob_sha}|{cue_clean}"
            )
            index_aaak_text = (
                "\n".join(existing_index_entries[k] for k in sorted(existing_index_entries)) + "\n"
            )
            chunks: list[bytes] = []
            self._append_fast_import_commit(
                chunks,
                target_ref,
                1,
                old_tip,
                commit_msg,
                drawer_rel_path,
                blob_bytes,
                index_aaak_text.encode("utf-8"),
            )
            chunks.append(b"done\n")
            try:
                proc = self._run_git_bytes(
                    [
                        "-c",
                        "core.fsync=none",
                        "fast-import",
                        "--quiet",
                        "--date-format=now",
                        f"--export-marks={marks_path}",
                    ],
                    stdin_bytes=b"".join(chunks),
                    check=False,
                )
                if proc.returncode != 0:
                    self._raise_fast_import_error(proc.returncode, proc.stderr)
                mark_map = self._parse_fast_import_marks(marks_path)
            finally:
                marks_path.unlink(missing_ok=True)
            commit_sha = mark_map.get(1) or self._read_tip_fast(target_ref)
            idx_tip_file.write_text(commit_sha, encoding="utf-8")
            idx_aaak_file.write_text(index_aaak_text, encoding="utf-8")
        return blob_sha, commit_sha

    @staticmethod
    def _parse_fast_import_marks(marks_path: Path) -> dict[int, str]:
        mark_map: dict[int, str] = {}
        if not marks_path.is_file():
            return mark_map
        for line in marks_path.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[0].startswith(":"):
                mark_map[int(parts[0][1:])] = parts[1]
        return mark_map

    def _build_batch_stream(
        self,
        drawers: list[DrawerRecord],
        prepared: list[tuple[str, str, bytes, str, str, str]],
        info_dir: Path,
        ref_name: str | None,
    ) -> tuple[bytes, list[str], list[str], dict[str, list[Any]]]:
        wing_state: dict[str, list[Any]] = {}
        chunks: list[bytes] = []
        blob_shas: list[str] = []
        ref_by_idx: list[str] = []
        for idx, (d, (blob_sha, cue_clean, blob_bytes, commit_msg, rel_path, _)) in enumerate(
            zip(drawers, prepared, strict=True), start=1
        ):
            t_ref = ref_name or f"refs/wings/{d.wing}"
            ref_by_idx.append(t_ref)
            blob_shas.append(blob_sha)
            if t_ref not in wing_state:
                old_tip = self._resolve_ref(t_ref)
                safe_wing = d.wing.replace("/", "_")
                tip_f = info_dir / f"wing_index_{safe_wing}.tip"
                aaak_f = info_dir / f"wing_index_{safe_wing}.aaak"
                entries = self._load_wing_aaak_entries(old_tip, tip_f, aaak_f)
                wing_state[t_ref] = [old_tip, entries, tip_f, aaak_f, ""]
            st = wing_state[t_ref]
            st[1][d.drawer_id] = f"{d.drawer_id}|{d.hall.value}|{d.room}|{blob_sha}|{cue_clean}"
            aaak_text = "\n".join(st[1][k] for k in sorted(st[1])) + "\n"
            st[4] = aaak_text
            self._append_fast_import_commit(
                chunks, t_ref, idx, st[0], commit_msg, rel_path, blob_bytes, aaak_text.encode()
            )
            st[0] = f":{idx}"
        chunks.append(b"done\n")
        return b"".join(chunks), blob_shas, ref_by_idx, wing_state

    def commit_drawers_batch(
        self, drawers: list[DrawerRecord], *, ref_name: str | None = None
    ) -> list[tuple[str, str]]:
        """Commit a batch of drawers in a single git fast-import stream."""
        if not drawers:
            return []
        if len(drawers) == 1:
            return [self.commit_drawer(drawers[0], ref_name=ref_name)]

        prepared = [self._prepare_drawer_payload(d) for d in drawers]
        info_dir = self.git_dir / "info"
        info_dir.mkdir(parents=True, exist_ok=True)
        marks_path = info_dir / f"batch_marks_{os.getpid()}_{threading.get_ident()}.txt"

        with self._ref_tx_lock():
            stream_bytes, blob_shas, ref_by_idx, wing_state = self._build_batch_stream(
                drawers, prepared, info_dir, ref_name
            )
            try:
                proc = self._run_git_bytes(
                    [
                        "-c",
                        "core.fsync=none",
                        "fast-import",
                        "--quiet",
                        "--date-format=now",
                        f"--export-marks={marks_path}",
                    ],
                    stdin_bytes=stream_bytes,
                    check=False,
                )
                if proc.returncode != 0:
                    self._raise_fast_import_error(proc.returncode, proc.stderr)
                mark_map = self._parse_fast_import_marks(marks_path)
            finally:
                marks_path.unlink(missing_ok=True)

            results: list[tuple[str, str]] = []
            last_tip: dict[str, str] = {}
            for idx, (b_sha, t_ref) in enumerate(zip(blob_shas, ref_by_idx, strict=True), start=1):
                c_sha = mark_map.get(idx) or self._read_tip_fast(t_ref)
                last_tip[t_ref] = c_sha
                results.append((b_sha, c_sha))

            for t_ref, st in wing_state.items():
                tip_sha = last_tip.get(t_ref) or self._read_tip_fast(t_ref)
                st[2].write_text(tip_sha, encoding="utf-8")
                st[3].write_text(st[4], encoding="utf-8")
            return results

    def _read_wing_index_entries(
        self, old_tip: str | None, env_idx: dict[str, str] | None
    ) -> dict[str, str]:
        existing: dict[str, str] = {}
        if old_tip is None:
            if env_idx is not None:
                self.run_git(["read-tree", "--empty"], env_overrides=env_idx)
            return existing
        if env_idx is not None:
            self.run_git(["read-tree", old_tip], env_overrides=env_idx)
        aaak_res = self.run_git(["show", f"{old_tip}:INDEX.aaak"], check=False)
        if aaak_res.returncode == 0:
            for line in aaak_res.stdout.splitlines():
                if "|" in line:
                    existing[line.split("|", 1)[0]] = line
        return existing

    def append_note_line(
        self,
        notes_ref: str,
        target_oid: str,
        line: str,
        *,
        worker_id: str | None = None,
    ) -> str:
        if not line or "\n" in line or "\r" in line or "\x00" in line:
            raise GitCortexError(
                "Note line must be a single non-empty line", exit_code=EXIT_INVALID_ARGS
            )
        eff_ref = _normalize_notes_ref(notes_ref, worker_id=worker_id)
        with self._ref_tx_lock():
            existing_res = self.run_git(
                ["notes", f"--ref={eff_ref}", "show", target_oid], check=False
            )
            lines: list[str] = []
            if existing_res.returncode == 0 and existing_res.stdout:
                lines = [ln for ln in existing_res.stdout.splitlines() if ln.strip()]
            clean_line = line.strip()
            if clean_line not in lines:
                lines.append(clean_line)
            merged_text = "\n".join(sorted(set(lines))) + "\n"
            self._run_git_lock_retry(
                [
                    "-c",
                    "core.filesRefLockTimeout=5000",
                    "notes",
                    f"--ref={eff_ref}",
                    "add",
                    "-f",
                    "-F",
                    "-",
                    target_oid,
                ],
                stdin_text=merged_text,
            )
            return self._resolve_ref(eff_ref) or target_oid

    def merge_worker_notes(self, notes_ref: str, worker_ref: str) -> bool:
        target_ref = _normalize_notes_ref(notes_ref)
        src_ref = _normalize_notes_ref(worker_ref)
        with self._ref_tx_lock():
            if not self._resolve_ref(src_ref):
                return False
            res = self.run_git(
                [
                    "-c",
                    "core.filesRefLockTimeout=5000",
                    "notes",
                    f"--ref={target_ref}",
                    "merge",
                    "-s",
                    "cat_sort_uniq",
                    src_ref,
                ],
                check=False,
            )
            return res.returncode == 0

    def merge_and_prune_worker_notes(self, notes_ref: str, worker_ref: str) -> bool:
        target_ref = _normalize_notes_ref(notes_ref)
        src_ref = _normalize_notes_ref(worker_ref)
        with self._ref_tx_lock():
            src_oid = self._resolve_ref(src_ref)
            if not src_oid:
                return False
            res = self.run_git(
                [
                    "-c",
                    "core.filesRefLockTimeout=5000",
                    "notes",
                    f"--ref={target_ref}",
                    "merge",
                    "-s",
                    "cat_sort_uniq",
                    src_ref,
                ],
                check=False,
            )
            if res.returncode != 0:
                return False
            self._cas_delete_ref(src_ref, src_oid)
            return True

    def read_notes_lines(self, notes_ref: str) -> list[tuple[str, str]]:
        eff_ref = _normalize_notes_ref(notes_ref)
        list_res = self.run_git(["notes", f"--ref={eff_ref}", "list"], check=False)
        if list_res.returncode != 0 or not list_res.stdout.strip():
            return []
        pairs: list[tuple[str, str]] = []
        blob_oids: list[str] = []
        for raw in list_res.stdout.splitlines():
            parts = raw.strip().split()
            if len(parts) >= 2:
                blob_oid, target_oid = parts[0], parts[1]
                pairs.append((blob_oid, target_oid))
                blob_oids.append(blob_oid)
        blobs = self.cat_file_batch(blob_oids)
        out: list[tuple[str, str]] = []
        for blob_oid, target_oid in pairs:
            raw_bytes = blobs.get(blob_oid)
            if raw_bytes is None:
                continue
            for line in raw_bytes.decode("utf-8", errors="replace").splitlines():
                stripped = line.strip()
                if stripped:
                    out.append((target_oid, stripped))
        return out

    def _load_slot_meta(self) -> dict[str, dict[str, str]]:
        meta_path = self.git_dir / "info" / "focus_slots.json"
        if meta_path.is_file():
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return {str(k): dict(v) for k, v in data.items() if isinstance(v, dict)}
            except (OSError, json.JSONDecodeError):
                pass
        return {}

    def _slot_meta_stat(self) -> tuple[int, int] | None:
        meta_path = self.git_dir / "info" / "focus_slots.json"
        try:
            st = meta_path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def _save_slot_meta(self, meta: dict[str, dict[str, str]]) -> None:
        info_dir = self.git_dir / "info"
        info_dir.mkdir(parents=True, exist_ok=True)
        meta_path = info_dir / "focus_slots.json"
        fd, tmp_name = tempfile.mkstemp(prefix=".focus_slots_", suffix=".tmp", dir=str(info_dir))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(meta, sort_keys=True))
            tmp_path.replace(meta_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        self._slot_meta_cache = meta
        self._slot_meta_sig = self._slot_meta_stat()

    def close(self) -> None:
        """Close any persistent background git update-ref worker cleanly."""
        _terminate_symref_box(self._symref_box)

    def _ensure_symref_worker(self) -> subprocess.Popen[str] | None:
        proc = self._symref_box[0]
        if proc is not None and proc.poll() is None:
            return proc
        _terminate_symref_box(self._symref_box)
        proc = subprocess.Popen(  # noqa: S603  # nosec B603
            [
                _GIT_BIN,
                "-c",
                "core.hooksPath=/dev/null",
                "--git-dir",
                str(self.git_dir),
                "update-ref",
                "--stdin",
                "--no-deref",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            shell=False,
        )
        self._symref_box[0] = proc
        return proc

    def _symref_update_fast(self, ref_name: str) -> bool:
        for _ in range(2):
            proc = self._ensure_symref_worker()
            if proc is None or proc.stdin is None or proc.stdout is None:
                continue
            try:
                proc.stdin.write(f"start\nsymref-update refs/focus/active {ref_name}\ncommit\n")
                proc.stdin.flush()
                l1 = proc.stdout.readline()
                l2 = proc.stdout.readline()
                if l1 == "start: ok\n" and l2 == "commit: ok\n":
                    return True
            except OSError:
                pass
            _terminate_symref_box(self._symref_box)
        return False

    def _warm_switch_if_valid(self, slot: int) -> FocusSlotState | None:
        if self._slot_meta_cache is None or self._slot_meta_stat() != self._slot_meta_sig:
            return None
        cur_fast = self._slot_meta_cache.get(str(slot))
        if cur_fast is None or not cur_fast.get("wing"):
            return None
        idx_fast = cur_fast.get("index_file", "")
        if not idx_fast or not Path(idx_fast).exists():
            return None
        ref_name = f"refs/focus/slot_{slot}"
        with self._ref_tx_lock():
            if not self._symref_update_fast(ref_name):
                proc = subprocess.run(  # noqa: S603  # nosec B603
                    [
                        _GIT_BIN,
                        "-c",
                        "core.hooksPath=/dev/null",
                        "--git-dir",
                        str(self.git_dir),
                        "symbolic-ref",
                        "refs/focus/active",
                        ref_name,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    timeout=30,
                    check=False,
                )
                if proc.returncode != 0:
                    err = proc.stderr.decode(errors="replace").strip()
                    raise GitCortexError(
                        f"git symbolic-ref failed (rc={proc.returncode}): {err}",
                        exit_code=EXIT_INVALID_ARGS,
                    )
        return FocusSlotState(
            slot=slot,
            ref_name=ref_name,
            wing=cur_fast["wing"],
            room=cur_fast.get("room", "general"),
            index_file=idx_fast,
            active=True,
            updated_at=cur_fast.get("updated_at", ""),
        )

    def _resolve_slot_target(self, eff_wing: str, wing_tip: str | None) -> str:
        target_oid = (
            wing_tip if wing_tip is not None else self._resolve_ref(f"refs/wings/{eff_wing}")
        )
        if target_oid is not None:
            return target_oid
        root_cache = self.git_dir / "info" / "empty_root_commit"
        cached_oid = root_cache.read_text(encoding="utf-8").strip() if root_cache.is_file() else ""
        if cached_oid:
            return cached_oid
        new_oid = self._ensure_empty_commit()
        root_cache.write_text(new_oid, encoding="utf-8")
        return new_oid

    def switch_focus_slot(
        self,
        slot: int,
        *,
        wing: str | None = None,
        room: str | None = None,
        force_evict: bool = False,
    ) -> FocusSlotState:
        if slot < 1 or slot > COWAN_MAX_SLOTS:
            raise CapacityError(
                f"Focus slot {slot} exceeds Cowan limit 1..{COWAN_MAX_SLOTS}",
                exit_code=EXIT_WIP_LIMIT,
            )

        if wing is None and room is None:
            warm = self._warm_switch_if_valid(slot)
            if warm is not None:
                return warm

        slot_key = str(slot)
        ref_name = f"refs/focus/slot_{slot}"
        index_path = self.git_dir / "info" / f"focus_index_{slot}"
        with self._ref_tx_lock():
            meta = self._load_slot_meta()
            existing_slots = {
                k: v for k, v in meta.items() if k in {"1", "2", "3", "4"} and v.get("wing")
            }
            cur = existing_slots.get(slot_key)
            conflict = (
                wing is not None
                and len(existing_slots) >= COWAN_MAX_SLOTS
                and not force_evict
                and cur is not None
                and (cur.get("wing") != wing or (room is not None and cur.get("room") != room))
            )
            if conflict:
                raise CapacityError(
                    f"All {COWAN_MAX_SLOTS} focus slots occupied; "
                    f"pass force_evict=True to overwrite slot {slot}",
                    exit_code=EXIT_WIP_LIMIT,
                )

            default_wing = cur.get("wing") or "coding" if cur else "coding"
            default_room = cur.get("room") or "general" if cur else "general"
            eff_wing = wing if wing is not None else default_wing
            eff_room = room if room is not None else default_room
            wing_tip = self._resolve_ref(f"refs/wings/{eff_wing}") if wing is not None else None
            needs_refresh = (
                cur is None
                or not index_path.exists()
                or cur.get("wing") != eff_wing
                or (wing is not None and (wing_tip or "") != cur.get("wing_tip", ""))
            )
            if needs_refresh:
                target_oid = self._resolve_slot_target(eff_wing, wing_tip)
                self.run_git(
                    ["read-tree", "--sparse-checkout", target_oid],
                    env_overrides={"GIT_INDEX_FILE": str(index_path)},
                )
                self._cas_update_ref(ref_name, target_oid, self._resolve_ref(ref_name))
                stored_tip = wing_tip or ""
            else:
                stored_tip = cur.get("wing_tip", "") if cur else ""
            self.run_git(
                [
                    "-c",
                    "core.filesRefLockTimeout=5000",
                    "symbolic-ref",
                    "refs/focus/active",
                    ref_name,
                ]
            )
            now_iso = _utc_iso()
            meta[slot_key] = {
                "wing": eff_wing,
                "room": eff_room,
                "index_file": str(index_path),
                "wing_tip": stored_tip,
                "updated_at": now_iso,
            }
            self._save_slot_meta(meta)

        return FocusSlotState(
            slot=slot,
            ref_name=ref_name,
            wing=eff_wing,
            room=eff_room,
            index_file=str(index_path),
            active=True,
            updated_at=now_iso,
        )

    def get_focus_slots(self) -> list[FocusSlotState]:
        meta = self._load_slot_meta()
        active_res = self.run_git(["symbolic-ref", "--quiet", "refs/focus/active"], check=False)
        active_ref = active_res.stdout.strip() if active_res.returncode == 0 else ""

        refs_res = self.run_git(["for-each-ref", "--format=%(refname)", "refs/focus/"], check=False)
        present_refs = set(refs_res.stdout.splitlines()) if refs_res.returncode == 0 else set()

        slots: list[FocusSlotState] = []
        for idx in range(1, COWAN_MAX_SLOTS + 1):
            ref_name = f"refs/focus/slot_{idx}"
            slot_meta = meta.get(str(idx))
            if ref_name not in present_refs and slot_meta is None:
                continue
            info = slot_meta or {}
            default_idx = str(self.git_dir / "info" / f"focus_index_{idx}")
            slots.append(
                FocusSlotState(
                    slot=idx,
                    ref_name=ref_name,
                    wing=info.get("wing", ""),
                    room=info.get("room", ""),
                    index_file=info.get("index_file", default_idx),
                    active=(active_ref == ref_name),
                    updated_at=info.get("updated_at", ""),
                )
            )
        return slots

    def create_replace_graft(self, target_commit: str, parent_commits: list[str]) -> str:
        resolved = self._resolve_ref(f"{target_commit}^{{commit}}")
        if not resolved:
            raise GitCortexError(f"Missing commit OID: {target_commit}", exit_code=EXIT_MISSING_SHA)
        with self._ref_tx_lock():
            self.run_git(
                [
                    "-c",
                    "core.filesRefLockTimeout=5000",
                    "replace",
                    "--graft",
                    resolved,
                    *parent_commits,
                ]
            )
            return self._resolve_ref(f"refs/replace/{resolved}") or resolved

    def commit_octopus_synthesis(
        self,
        wing: str,
        tree_oid: str,
        parent_commits: list[str],
        message: str,
        trailers: dict[str, str] | None = None,
    ) -> str:
        target_ref = f"refs/wings/{wing}"
        cmd = ["commit-tree", tree_oid]
        for p in parent_commits:
            cmd.extend(["-p", p])
        msg_lines = [message.rstrip()]
        if trailers:
            msg_lines.append("")
            for k, v in sorted(trailers.items()):
                msg_lines.append(f"{k}: {str(v).replace(chr(10), ' ').strip()}")
        commit_msg = "\n".join(msg_lines) + "\n"
        with self._ref_tx_lock():
            old_tip = self._read_tip_fast(target_ref) or None
            commit_oid = self.run_git(cmd, stdin_text=commit_msg).stdout.strip()
            self._cas_update_ref(target_ref, commit_oid, old_tip)
            return commit_oid

    def log_no_replace(self, ref_name: str, *, limit: int = 20) -> list[str]:
        res = self.run_git(
            ["--no-replace-objects", "log", "--format=%H", "-n", str(max(1, limit)), ref_name],
            check=False,
        )
        if res.returncode != 0:
            return []
        return [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]

    def append_captains_log(self, entry: CaptainLogEntry) -> str:
        target_ref = f"refs/autobiography/{entry.epoch_id}"
        payload = json.dumps(
            {
                "epoch_id": entry.epoch_id,
                "locus_index": entry.locus_index,
                "drift_hops": entry.drift_hops,
                "token_reserve_pct": entry.token_reserve_pct,
                "summary": entry.summary,
                "wing_tip_sha": entry.wing_tip_sha,
                "quintus_verified": entry.quintus_verified,
                "created_at": entry.created_at or _utc_iso(),
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        blob_sha = self.hash_object(payload, write=True)
        tree_sha = self.run_git(
            ["mktree"], stdin_text=f"100644 blob {blob_sha}\tlog_{entry.locus_index:05d}.json\n"
        ).stdout.strip()
        msg = (
            f"logbook({entry.epoch_id}): locus #{entry.locus_index}\n\n"
            f"Quintus-Locus: {entry.locus_index}\n"
            f"Drift-Hops: {entry.drift_hops}\n"
            f"Quintus-Verified: {str(entry.quintus_verified).lower()}\n"
        )
        with self._ref_tx_lock():
            old_tip = self._read_tip_fast(target_ref) or None
            cmd = ["commit-tree", tree_sha]
            if old_tip:
                cmd.extend(["-p", old_tip])
            commit_sha = self.run_git(cmd, stdin_text=msg).stdout.strip()
            self._cas_update_ref(target_ref, commit_sha, old_tip)
            return commit_sha

    def pin_attractor(self, spec: AttractorSpec) -> str:
        payload = json.dumps(
            {
                "attractor_id": spec.attractor_id,
                "title": spec.title,
                "query_text": spec.query_text,
                "wing_hint": spec.wing_hint,
                "priority": spec.priority,
                "updated_at": str(time.time()),
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        blob_sha = self.hash_object(payload, write=True)
        tree_sha = self.run_git(
            ["mktree"], stdin_text=f"100644 blob {blob_sha}\tattractor.json\n"
        ).stdout.strip()
        ref_name = f"refs/attractors/{spec.attractor_id}"
        with self._ref_tx_lock():
            existing = self.list_attractors()
            existing_ids = {a.attractor_id for a in existing}
            if spec.attractor_id not in existing_ids and len(existing_ids) >= _MAX_ATTRACTORS:
                raise CapacityError(
                    f"Maximum {_MAX_ATTRACTORS} standing attractors already pinned",
                    exit_code=EXIT_WIP_LIMIT,
                )
            old_tip = self._resolve_ref(ref_name)
            cmd = ["commit-tree", tree_sha]
            if old_tip:
                cmd.extend(["-p", old_tip])
            commit_sha = self.run_git(
                cmd, stdin_text=f"attractor({spec.attractor_id}): {spec.title}\n"
            ).stdout.strip()
            self._cas_update_ref(ref_name, commit_sha, old_tip)
            return commit_sha

    def list_attractors(self) -> list[AttractorSpec]:
        res = self.run_git(["for-each-ref", "--format=%(refname)", "refs/attractors/"], check=False)
        if res.returncode != 0 or not res.stdout.strip():
            return []
        refs = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        blob_oids: list[str] = []
        for ref in refs:
            ls = self.run_git(["ls-tree", ref, "attractor.json"], check=False)
            if ls.returncode == 0 and ls.stdout.strip():
                parts = ls.stdout.strip().split()
                if len(parts) >= 3:
                    blob_oids.append(parts[2])
        blobs = self.cat_file_batch(blob_oids)
        specs: list[AttractorSpec] = []
        for oid in blob_oids:
            raw = blobs.get(oid)
            if not raw:
                continue
            try:
                data = json.loads(raw.decode("utf-8"))
                specs.append(
                    AttractorSpec(
                        attractor_id=str(data["attractor_id"]),
                        title=str(data["title"]),
                        query_text=str(data["query_text"]),
                        wing_hint=str(data.get("wing_hint", "")),
                        priority=int(data.get("priority", 1)),
                    )
                )
            except (KeyError, ValueError, json.JSONDecodeError):
                continue
        specs.sort(key=lambda s: (s.priority, s.attractor_id))
        return specs

    def count_objects(self) -> dict[str, int]:
        res = self.run_git(["count-objects", "-v"])
        stats: dict[str, int] = {}
        for line in res.stdout.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                try:
                    stats[k.strip()] = int(v.strip())
                except ValueError:
                    continue
        return stats
