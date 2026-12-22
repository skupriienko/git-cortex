"""Modality 3b: Hypothesis RuleBasedStateMachine comparing live Git+SQLite against oracle."""

from __future__ import annotations

import atexit
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from git_cortex.cache import (
    compute_cache_checksum,
    open_readonly_cache,
    query_hybrid_walk,
    rebuild_cache,
    resolve_cache_path,
)
from git_cortex.gates import install_hooks
from git_cortex.models import (
    COWAN_MAX_SLOTS,
    CapacityError,
    DrawerRecord,
    EpistemicTier,
    HallType,
    TunnelEdge,
    encode_tunnel_note,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import RustBridge
from git_cortex.sleep import run_sleep_consolidation

_TEMPLATE_DIR: Path | None = None


def _get_template_repo() -> Path:
    global _TEMPLATE_DIR
    if _TEMPLATE_DIR is None or not _TEMPLATE_DIR.exists():
        root = Path(tempfile.mkdtemp(prefix="gc_stateful_tpl_"))
        tpl = root / "repo"
        p = GitPlumbing(tpl, use_reftable=True)
        p.init_cortex_repo()
        p.close()
        _TEMPLATE_DIR = tpl
        atexit.register(shutil.rmtree, root, True)
    return _TEMPLATE_DIR


class HypothesisCortexStateMachine(RuleBasedStateMachine):
    """Stateful model-based oracle verifying GitPlumbing + SQLite cache + sleep invariants."""

    def __init__(self) -> None:
        super().__init__()
        self._tmp_dir = Path(tempfile.mkdtemp(prefix="gc_stateful_"))
        self.repo = self._tmp_dir / "repo"
        shutil.copytree(_get_template_repo(), self.repo)
        install_hooks(self.repo)
        self.plumbing = GitPlumbing(self.repo, use_reftable=True)
        self.bridge = RustBridge(force_fallback=True)
        self._seq = 0

        # In-memory oracle state
        self.wing_drawers: dict[str, dict[str, tuple[str, str]]] = {}
        self.blob_to_drawer: dict[str, str] = {}
        self.canonical_tunnels: set[str] = set()
        self.worker_tunnels: dict[str, set[str]] = {}
        self.slots: dict[int, tuple[str, str]] = {1: ("coding", "general")}
        self.active_slot: int = 1
        self.cache_built: bool = False
        self.last_checksum: str = ""
        self._dirty_slots: bool = True
        self._dirty_tunnels: bool = True
        self._dirty_cache: bool = True
        self._sleep_clean: bool = True
        self._sleep_runs_in_example: int = 0

    def teardown(self) -> None:
        self.plumbing.close()
        self.bridge.close()
        shutil.rmtree(self._tmp_dir, ignore_errors=True)

    @rule(
        wing=st.sampled_from(["science", "coding", "creativity", "quality", "vue"]),
        drawer_num=st.integers(min_value=1, max_value=6),
        token=st.sampled_from(["hippocampal", "reftable", "bisociation", "poka_yoke", "verbatim"]),
    )
    def commit_drawer(self, wing: str, drawer_num: int, token: str) -> None:
        self._seq += 1
        drawer_id = f"st_d_{drawer_num}"
        content = f"Stateful drawer {drawer_id} in {wing} seq={self._seq} token={token}"
        now_iso = datetime.now(UTC).isoformat()
        blob_sha, _ = self.plumbing.commit_drawer(
            DrawerRecord(
                drawer_id=drawer_id,
                wing=wing,
                hall=HallType.METHODOLOGICAL,
                room="stateful",
                content=content,
                aaak_cue=f"ST:{wing}:{drawer_num}",
                created_at=now_iso,
            )
        )
        raw = self.plumbing.cat_file_batch([blob_sha])[blob_sha].decode("utf-8")
        assert content in raw

        wing_map = self.wing_drawers.setdefault(wing, {})
        wing_map[drawer_id] = (blob_sha, content)
        self.blob_to_drawer[blob_sha] = content
        self.cache_built = False
        self._dirty_cache = True
        self._sleep_clean = False

    @precondition(lambda self: bool(self.blob_to_drawer))
    @rule(
        worker_num=st.integers(min_value=0, max_value=3),
        boundary=st.sampled_from(["alpha_bridge", "beta_bridge", "gamma_bridge"]),
    )
    def append_tunnel_note(self, worker_num: int, boundary: str) -> None:
        src_sha = sorted(self.blob_to_drawer.keys())[0]
        dst_sha = sorted(self.blob_to_drawer.keys())[-1]
        line = encode_tunnel_note(
            TunnelEdge(
                src_sha=src_sha,
                dst_sha=dst_sha,
                hall=HallType.FORMAL_ISOMORPHISM,
                boundary_object=boundary,
                epistemic_tier=EpistemicTier.VERIFIED,
                created_at="2026-12-18T00:00:00Z",
            )
        )
        if worker_num == 0:
            self.plumbing.append_note_line("refs/notes/tunnels", src_sha, line)
            self.canonical_tunnels.add(line)
        else:
            wid = f"w{worker_num}"
            self.plumbing.append_note_line("refs/notes/tunnels", src_sha, line, worker_id=wid)
            self.worker_tunnels.setdefault(wid, set()).add(line)
        self._dirty_tunnels = True
        self._sleep_clean = False

    @rule(
        slot=st.integers(min_value=1, max_value=5),
        wing=st.sampled_from(["coding", "science", "creativity", "vue", "quality"]),
        force_evict=st.booleans(),
    )
    def switch_focus_slot(self, slot: int, wing: str, force_evict: bool) -> None:
        if slot > COWAN_MAX_SLOTS:
            with pytest.raises(CapacityError):
                self.plumbing.switch_focus_slot(slot, wing=wing, room="r", force_evict=force_evict)
            return

        all_full = len(self.slots) >= COWAN_MAX_SLOTS
        cur_slot = self.slots.get(slot)
        should_conflict = (
            all_full and (not force_evict) and cur_slot is not None and cur_slot != (wing, "r")
        )
        if should_conflict:
            with pytest.raises(CapacityError):
                self.plumbing.switch_focus_slot(slot, wing=wing, room="r", force_evict=False)
            return

        state = self.plumbing.switch_focus_slot(slot, wing=wing, room="r", force_evict=force_evict)
        assert state.slot == slot and state.wing == wing and state.active is True
        self.slots[slot] = (wing, "r")
        self.active_slot = slot
        self._dirty_slots = True

    @precondition(
        lambda self: (
            (self._sleep_runs_in_example < 1)
            and (
                bool(self.worker_tunnels)
                or (len(self.blob_to_drawer) >= 2 and not self._sleep_clean)
            )
        )
    )
    @rule()
    def run_sleep_and_merge(self) -> None:
        res = run_sleep_consolidation(
            self.plumbing,
            rehearse_due=False,
            rebuild_cache=True,
            bridge=self.bridge,
        )
        assert res["ok"] is True
        for shard_lines in self.worker_tunnels.values():
            self.canonical_tunnels.update(shard_lines)
        self.worker_tunnels.clear()
        self.cache_built = True
        self.last_checksum = str(res["cache_rebuild"].get("checksum", ""))
        self._dirty_tunnels = True
        self._dirty_cache = True
        self._sleep_clean = True
        self._sleep_runs_in_example += 1

    @rule(query_token=st.sampled_from(["hippocampal", "reftable", "bisociation", "poka_yoke"]))
    def rebuild_and_query(self, query_token: str) -> None:
        if not self.cache_built:
            res = rebuild_cache(
                self.plumbing, incremental=True, bridge=self.bridge, enable_qvec=False
            )
            assert res["ok"] is True
            self.cache_built = True
            cpath = resolve_cache_path(self.repo)
            chk = compute_cache_checksum(cpath)
            assert len(chk) == 64
            self.last_checksum = chk
            self._dirty_cache = True

        hits = query_hybrid_walk(self.repo, query_token, top_k=10, bridge=self.bridge)
        active_blobs = {
            blob_sha for wmap in self.wing_drawers.values() for blob_sha, _ in wmap.values()
        }
        for hit in hits:
            assert hit.sha in active_blobs

    @rule()
    def full_oracle_sweep(self) -> None:
        self._dirty_slots = True
        self._dirty_tunnels = True
        self._dirty_cache = True
        self.check_oracle_invariants()

    @invariant()
    def check_oracle_invariants(self) -> None:
        if self._dirty_slots:
            live_slots = self.plumbing.get_focus_slots()
            live_by_id = {s.slot: s for s in live_slots}
            assert set(live_by_id.keys()) == set(self.slots.keys())
            for slot_idx, (exp_wing, exp_room) in self.slots.items():
                assert live_by_id[slot_idx].wing == exp_wing
                assert live_by_id[slot_idx].room == exp_room
                assert live_by_id[slot_idx].active == (slot_idx == self.active_slot)
            self._dirty_slots = False

        if self._dirty_tunnels:
            live_canon = {line for _, line in self.plumbing.read_notes_lines("refs/notes/tunnels")}
            assert self.canonical_tunnels.issubset(live_canon)
            self._dirty_tunnels = False

        if self._dirty_cache:
            cpath = resolve_cache_path(self.repo)
            if not self.cache_built and not cpath.exists():
                assert open_readonly_cache(cpath) is None
                assert not cpath.exists()
            elif self.cache_built:
                conn = open_readonly_cache(cpath)
                assert conn is not None
                try:
                    active_blobs = {
                        blob_sha
                        for wmap in self.wing_drawers.values()
                        for blob_sha, _ in wmap.values()
                    }
                    row = conn.execute("SELECT COUNT(*) FROM drawers").fetchone()
                    assert row is not None and int(row[0]) == len(active_blobs)
                finally:
                    conn.close()
            self._dirty_cache = False


HypothesisCortexStateMachine.TestCase.settings = settings(
    max_examples=100,
    stateful_step_count=30,
    deadline=None,
)
TestCortexStatefulOracle = HypothesisCortexStateMachine.TestCase
