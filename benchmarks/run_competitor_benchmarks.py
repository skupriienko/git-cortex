#!/usr/bin/env python3
"""Clean, reproducible OSS benchmark harness for git-cortex (`v0.3.0`).

Separates Retrieval Recall (`R@K`, `NDCG@10`, `MRR`) strictly from End-to-End QA
Accuracy (`token_f1`, `llm_judge_accuracy`), supporting offline built-in `W1..W6`,
LongMemEval, and LoCoMo datasets as well as full external JSON datasets.
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import os
import re
import resource
import shutil
import sqlite3
import subprocess  # noqa: S404  # nosec B404
import sys
import tempfile
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

# Guarantee offline execution with zero telemetry network calls.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("CHROMA_ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

REPO_ROOT = Path(__file__).resolve().parent.parent
if (REPO_ROOT / "src").is_dir() and str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))


def percentile(values: list[float], pct: float) -> float:
    """Compute nearest-rank percentile in milliseconds."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 4)


def recall_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int) -> float:
    """Return 1.0 if any relevant ID appears in ranked_ids[:k], else 0.0."""
    if not relevant_ids:
        return 0.0
    return 1.0 if any(doc_id in relevant_ids for doc_id in ranked_ids[:k]) else 0.0


def ndcg_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int) -> float:
    """Compute binary NDCG@k over ranked IDs."""
    if not relevant_ids:
        return 0.0
    rels = [1.0 if doc_id in relevant_ids else 0.0 for doc_id in ranked_ids[:k]]
    dcg = sum(r / math.log2(i + 2) for i, r in enumerate(rels))
    ideal_len = min(k, len(relevant_ids))
    idcg = sum(1.0 / math.log2(i + 2) for i in range(ideal_len))
    return (dcg / idcg) if idcg > 0.0 else 0.0


def mrr_score(ranked_ids: list[str], relevant_ids: set[str]) -> float:
    """Compute reciprocal rank of the first relevant hit."""
    for idx, doc_id in enumerate(ranked_ids, start=1):
        if doc_id in relevant_ids:
            return 1.0 / float(idx)
    return 0.0


def summarize_retrieval(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize retrieval-only metrics (never mixed with generative QA scores)."""
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "recall_at_1": 0.0,
            "recall_at_5": 0.0,
            "recall_at_10": 0.0,
            "ndcg_at_10": 0.0,
            "mrr": 0.0,
            "latency_p50_ms": 0.0,
            "latency_p95_ms": 0.0,
        }
    lats = [float(r["latency_ms"]) for r in rows]
    return {
        "n": n,
        "recall_at_1": round(sum(float(r["r1"]) for r in rows) / n, 4),
        "recall_at_5": round(sum(float(r["r5"]) for r in rows) / n, 4),
        "recall_at_10": round(sum(float(r["r10"]) for r in rows) / n, 4),
        "ndcg_at_10": round(sum(float(r["ndcg10"]) for r in rows) / n, 4),
        "mrr": round(sum(float(r["mrr"]) for r in rows) / n, 4),
        "latency_p50_ms": percentile(lats, 50.0),
        "latency_p95_ms": percentile(lats, 95.0),
    }


def current_process_hwm_mb() -> float:
    """Read Linux /proc/self/status VmHWM or resource ru_maxrss in MB."""
    proc_status = Path("/proc/self/status")
    if proc_status.is_file():
        for line in proc_status.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("VmHWM:"):
                parts = line.split()
                if len(parts) >= 2:
                    return round(int(parts[1]) / 1024.0, 2)
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)


class BaseBenchEngine:
    """Abstract retrieval engine adapter."""

    name: str = "base"

    def ingest(self, docs: list[dict[str, Any]]) -> None:
        raise NotImplementedError

    def query(
        self,
        question: str,
        top_k: int = 10,
        *,
        question_date: str | None = None,
        include_historical: bool = False,
        hops: int = 2,
    ) -> list[str]:
        raise NotImplementedError

    def close(self) -> None:
        return None


class GitCortexBenchEngine(BaseBenchEngine):
    """Git-Cortex benchmark adapter using live package APIs."""

    name = "git_cortex"

    def __init__(
        self,
        repo_dir: Path,
        *,
        enable_dense: bool = True,
        template_repo_dir: Path | None = None,
    ) -> None:
        from git_cortex.plumbing import GitPlumbing

        self.repo_dir = repo_dir
        self.enable_dense = enable_dense
        if template_repo_dir is not None and template_repo_dir.is_dir():
            shutil.copytree(template_repo_dir, repo_dir)
            self.plumbing = GitPlumbing(repo_dir, use_reftable=True)
        else:
            self.plumbing = GitPlumbing(repo_dir, use_reftable=True)
            self.plumbing.init_cortex_repo()
        self.blob_to_doc: dict[str, str] = {}
        self.doc_to_blob: dict[str, str] = {}

    def _ingest_commit_records(
        self, docs: list[dict[str, Any]], records: list[Any]
    ) -> None:
        commit_batch = getattr(self.plumbing, "commit_drawers_batch", None)
        if callable(commit_batch) and records:
            pairs = commit_batch(records)
            for doc, (blob_sha, _) in zip(docs, pairs, strict=True):
                self.blob_to_doc[blob_sha] = str(doc["id"])
                self.doc_to_blob[str(doc["id"])] = blob_sha
            return
        for doc, rec in zip(docs, records, strict=True):
            blob_sha, _ = self.plumbing.commit_drawer(rec)
            self.blob_to_doc[blob_sha] = str(doc["id"])
            self.doc_to_blob[str(doc["id"])] = blob_sha

    def ingest(self, docs: list[dict[str, Any]]) -> None:
        from git_cortex import cache as gc_cache
        from git_cortex import gates, models

        records = [
            models.DrawerRecord(
                drawer_id=str(doc["id"]),
                wing=str(doc.get("wing", "coding")),
                hall=models.HallType(str(doc.get("hall", "evidentiary"))),
                room=str(doc.get("room", "bench")),
                content=gates.scrub_secrets_and_pii(str(doc["text"])),
                aaak_cue=gates.scrub_secrets_and_pii(
                    str(doc.get("aaak_cue", f"BENCH:{doc['id']}"))
                ),
                why_link="benchmark corpus trace",
                transfer_question="How does retrieval generalize?",
                created_at=str(doc.get("timestamp", "")),
            )
            for doc in docs
        ]
        self._ingest_commit_records(docs, records)

        for doc in docs:
            src_sha = self.doc_to_blob.get(str(doc["id"]))
            if not src_sha:
                continue
            for edge in doc.get("tunnels", []):
                dst_sha = self.doc_to_blob.get(str(edge["dst"]))
                if dst_sha:
                    t_edge = models.TunnelEdge(
                        src_sha=src_sha,
                        dst_sha=dst_sha,
                        hall=models.HallType(str(edge.get("hall", "formal_isomorphism"))),
                        boundary_object=str(edge.get("boundary", "assoc")),
                        weight=float(edge.get("weight", 0.9)),
                        direction=str(edge.get("direction", "bi")),
                        epistemic_tier=models.EpistemicTier.VERIFIED,
                    )
                    self.plumbing.append_note_line(
                        "refs/notes/tunnels", src_sha, models.encode_tunnel_note(t_edge)
                    )
            sup_by = doc.get("superseded_by_id")
            if sup_by and str(sup_by) in self.doc_to_blob:
                bt = models.BitemporalTriple(
                    subject=src_sha,
                    predicate="superseded_by",
                    obj=self.doc_to_blob[str(sup_by)],
                    valid_from=str(
                        doc.get("valid_from") or doc.get("timestamp") or "2026-01-01T00:00:00Z"
                    ),
                    valid_to=str(doc["valid_to"]) if doc.get("valid_to") else None,
                    superseded_by=self.doc_to_blob[str(sup_by)],
                    tx_at=str(doc.get("timestamp") or "2026-12-18T00:00:00Z"),
                )
                self.plumbing.append_note_line(
                    "refs/notes/bitemporal",
                    src_sha,
                    models.encode_bitemporal_note(bt, note_sha=src_sha),
                )
        import inspect

        rebuild_params = inspect.signature(gc_cache.rebuild_cache).parameters
        rb_kwargs: dict[str, Any] = {"incremental": False, "enable_qvec": True}
        if "enable_dense" in rebuild_params:
            rb_kwargs["enable_dense"] = self.enable_dense
        gc_cache.rebuild_cache(self.plumbing, **rb_kwargs)

    def query(
        self,
        question: str,
        top_k: int = 10,
        *,
        question_date: str | None = None,
        include_historical: bool = False,
        hops: int = 2,
    ) -> list[str]:
        import inspect

        from git_cortex import cache as gc_cache

        kwargs: dict[str, Any] = {
            "hops": hops,
            "top_k": top_k,
            "include_historical": include_historical,
        }
        params = inspect.signature(gc_cache.query_hybrid_walk).parameters
        if "question_date" in params and question_date is not None:
            kwargs["question_date"] = question_date
        hits = gc_cache.query_hybrid_walk(self.repo_dir, question, **kwargs)
        return [self.blob_to_doc.get(h.sha, h.sha) for h in hits]

    def close(self) -> None:
        from git_cortex import cache as gc_cache

        self.plumbing.close()
        ro_tl = getattr(gc_cache, "_RO_CONN_LOCAL", None)
        cached_map = getattr(ro_tl, "conns", None) if ro_tl is not None else None
        if isinstance(cached_map, dict):
            for entry in list(cached_map.values()):
                if isinstance(entry, tuple) and len(entry) == 2:
                    try:
                        entry[1].close()
                    except sqlite3.Error:
                        pass
            cached_map.clear()
        mat_cache = getattr(gc_cache, "_DENSE_MAT_CACHE", None)
        if isinstance(mat_cache, dict):
            mat_cache.clear()
        tri_fn = getattr(gc_cache, "_cached_drawer_trigrams", None)
        if tri_fn is not None and hasattr(tri_fn, "cache_info"):
            if tri_fn.cache_info().currsize > 2048:
                tri_fn.cache_clear()


class SqliteFts5BenchEngine(BaseBenchEngine):
    """Zero-dependency SQLite FTS5 Porter BM25 baseline."""

    name = "sqlite_fts5_bm25"

    def __init__(self, db_path: Path) -> None:
        self.conn = sqlite3.connect(str(db_path))
        self.conn.execute("CREATE TABLE docs(id TEXT PRIMARY KEY, text TEXT)")
        self.conn.execute(
            "CREATE VIRTUAL TABLE docs_fts USING "
            "fts5(id UNINDEXED, text, tokenize='porter unicode61')"
        )

    def ingest(self, docs: list[dict[str, Any]]) -> None:
        self.conn.executemany(
            "INSERT INTO docs(id, text) VALUES (?, ?)",
            [(str(d["id"]), str(d["text"])) for d in docs],
        )
        self.conn.executemany(
            "INSERT INTO docs_fts(id, text) VALUES (?, ?)",
            [(str(d["id"]), str(d["text"])) for d in docs],
        )
        self.conn.commit()

    def query(
        self,
        question: str,
        top_k: int = 10,
        *,
        question_date: str | None = None,
        include_historical: bool = False,
        hops: int = 2,
    ) -> list[str]:
        _ = (question_date, include_historical, hops)
        tokens = re.findall(r"[0-9A-Za-z\u0400-\u04FF_]{2,}", question.lower())
        if not tokens:
            return []
        expr = " OR ".join(f'"{t}"' for t in tokens[:24])
        rows = self.conn.execute(
            "SELECT id FROM docs_fts WHERE docs_fts MATCH ? ORDER BY bm25(docs_fts) LIMIT ?",
            (expr, top_k),
        ).fetchall()
        return [str(r[0]) for r in rows]

    def close(self) -> None:
        self.conn.close()


class NaiveGitNotesBenchEngine(BaseBenchEngine):
    """Naive unindexed git notes linear scan baseline."""

    name = "naive_git_notes"

    def __init__(self, repo_dir: Path) -> None:
        self.repo_dir = repo_dir
        repo_dir.mkdir(parents=True, exist_ok=True)
        for cmd in (
            ["git", "init", "-q", "-b", "main"],
            ["git", "config", "user.name", "Bench"],
            ["git", "config", "user.email", "bench@test.local"],
        ):
            subprocess.run(cmd, cwd=str(repo_dir), check=True, timeout=15)  # noqa: S603
        self.blobs: list[tuple[str, set[str]]] = []

    def ingest(self, docs: list[dict[str, Any]]) -> None:
        for d in docs:
            toks = set(re.findall(r"[0-9A-Za-z\u0400-\u04FF_]{2,}", str(d["text"]).lower()))
            self.blobs.append((str(d["id"]), toks))

    def query(
        self,
        question: str,
        top_k: int = 10,
        *,
        question_date: str | None = None,
        include_historical: bool = False,
        hops: int = 2,
    ) -> list[str]:
        _ = (question_date, include_historical, hops)
        q_toks = set(re.findall(r"[0-9A-Za-z\u0400-\u04FF_]{2,}", question.lower()))
        scored = [(len(q_toks & toks), did) for did, toks in self.blobs if q_toks & toks]
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [did for _, did in scored[:top_k]]


def build_w1_to_w4_workloads() -> dict[str, tuple[list[dict[str, Any]], list[dict[str, Any]]]]:
    """Build self-contained W1..W4 evaluation suites."""
    ref_dt = datetime(2026, 12, 18, 12, 0, 0, tzinfo=UTC)
    ref_iso = ref_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    w1_docs: list[dict[str, Any]] = [
        {
            "id": "w1a_01",
            "wing": "science",
            "room": "life",
            "text": "I went to a beginner vinyasa studio this morning and stretched on the mat.",
            "timestamp": "2026-11-10T09:00:00Z",
        },
        {
            "id": "w1a_02",
            "wing": "science",
            "room": "life",
            "text": "Picked up a heavy-duty KitchenAid stand mixer for sourdough baking.",
            "timestamp": "2026-11-11T09:00:00Z",
        },
        {
            "id": "w1b_01",
            "wing": "coding",
            "room": "needle",
            "text": (
                "Routine planning call notes. "
                "Incident INC-4829 expired TLS certificate on port 8443."
            ),
            "timestamp": "2026-11-15T12:00:00Z",
        },
        {
            "id": "w1c_01_old",
            "wing": "career",
            "room": "prefs",
            "text": "I prefer dark roast espresso beans from Sumatra.",
            "timestamp": "2026-09-01T10:00:00Z",
            "valid_to": "2026-11-30T23:59:59Z",
            "superseded_by_id": "w1c_01_new",
        },
        {
            "id": "w1c_01_new",
            "wing": "career",
            "room": "prefs",
            "text": "I switched completely to light roast Ethiopian pour-over beans.",
            "timestamp": "2026-12-01T10:00:00Z",
        },
    ]
    w1_qs: list[dict[str, Any]] = [
        {
            "id": "q_w1a_01",
            "sub": "W1a_paraphrase",
            "question": "What yoga or fitness classes have I attended?",
            "relevant": ["w1a_01"],
        },
        {
            "id": "q_w1a_02",
            "sub": "W1a_paraphrase",
            "question": "Which kitchen appliance did I buy?",
            "relevant": ["w1a_02"],
        },
        {
            "id": "q_w1b_01",
            "sub": "W1b_needle",
            "question": "Which incident number and port had the expired TLS certificate?",
            "relevant": ["w1b_01"],
        },
        {
            "id": "q_w1c_01",
            "sub": "W1c_pref_update",
            "question": "What coffee roast do I prefer now?",
            "relevant": ["w1c_01_new"],
            "stale_ids": ["w1c_01_old"],
        },
    ]

    w2_docs: list[dict[str, Any]] = [
        {
            "id": "w2_4w",
            "wing": "workflows",
            "room": "milestones",
            "text": "Milestone shipped: launched deterministic billing ledger v2.1.",
            "timestamp": (ref_dt - timedelta(days=28)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        {
            "id": "w2_decoy",
            "wing": "workflows",
            "room": "milestones",
            "text": "Milestone shipped: launched deterministic billing ledger v1.9.",
            "timestamp": (ref_dt - timedelta(days=75)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        {
            "id": "w2_yest",
            "wing": "workflows",
            "room": "triage",
            "text": "Incident triage log: fixed connection pool exhaustion on worker-4.",
            "timestamp": (ref_dt - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    ]
    w2_qs: list[dict[str, Any]] = [
        {
            "id": "q_w2_4w",
            "sub": "W2a_temporal",
            "question": "What milestone did I ship four weeks ago?",
            "question_date": ref_iso,
            "relevant": ["w2_4w"],
        },
        {
            "id": "q_w2_yest",
            "sub": "W2a_temporal",
            "question": "What did I fix yesterday during incident triage?",
            "question_date": ref_iso,
            "relevant": ["w2_yest"],
        },
    ]

    w3_docs: list[dict[str, Any]] = [
        {
            "id": "w3_uk_01",
            "wing": "coding",
            "room": "bilingual",
            "text": "OAuth2 bearer token authentication middleware check",
            "timestamp": "2026-12-01T00:00:00Z",
        },
        {
            "id": "w3_hop_a",
            "wing": "coding",
            "room": "hop",
            "text": "Root symptom anchoralpha_0 telemetry alarm omega_0",
            "timestamp": "2026-12-05T00:00:00Z",
            "tunnels": [
                {
                    "dst": "w3_hop_b",
                    "hall": "evidentiary",
                    "boundary": "bridge_a",
                    "weight": 0.95,
                }
            ],
        },
        {
            "id": "w3_hop_b",
            "wing": "science",
            "room": "hop",
            "text": "Intermediate mediator linking night batch to remediation",
            "timestamp": "2026-12-05T01:00:00Z",
            "tunnels": [
                {
                    "dst": "w3_hop_c",
                    "hall": "formal_isomorphism",
                    "boundary": "bridge_b",
                    "weight": 0.95,
                }
            ],
        },
        {
            "id": "w3_hop_c",
            "wing": "workflows",
            "room": "hop",
            "text": "Verified fix procedure ZETA-0: rotate downstream TLS keybundle",
            "timestamp": "2026-12-05T02:00:00Z",
        },
    ]
    w3_qs: list[dict[str, Any]] = [
        {
            "id": "q_w3_uk",
            "sub": "W3a_uk_en",
            "question": "автентифікація токенів доступу",
            "relevant": ["w3_uk_01"],
        },
        {
            "id": "q_w3_hop",
            "sub": "W3b_2hop_tunnel",
            "question": "anchoralpha_0 telemetry alarm omega_0",
            "relevant": ["w3_hop_c"],
        },
    ]

    w4_docs: list[dict[str, Any]] = [
        {
            "id": "w4_sym_01",
            "wing": "coding",
            "room": "symbols",
            "text": "File: src/gates.py Symbol: scan_secrets_and_pii checks API tokens and PII",
            "timestamp": "2026-12-10T00:00:00Z",
        },
        {
            "id": "w4_sym_02",
            "wing": "coding",
            "room": "symbols",
            "text": "File: src/cache.py Symbol: query_hybrid_walk runs FTS5 and 2-hop PPR",
            "timestamp": "2026-12-10T00:00:00Z",
        },
    ]
    w4_qs: list[dict[str, Any]] = [
        {
            "id": "q_w4_01",
            "sub": "W4a_symbol",
            "question": "Where is scan_secrets_and_pii implemented?",
            "relevant": ["w4_sym_01"],
        },
        {
            "id": "q_w4_02",
            "sub": "W4a_symbol",
            "question": "What does query_hybrid_walk do?",
            "relevant": ["w4_sym_02"],
        },
    ]

    return {
        "W1": (w1_docs, w1_qs),
        "W2": (w2_docs, w2_qs),
        "W3": (w3_docs, w3_qs),
        "W4": (w4_docs, w4_qs),
    }


def _eval_queries(engine: BaseBenchEngine, queries: list[dict[str, Any]]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for q in queries:
        t0 = time.perf_counter()
        ranked = engine.query(
            str(q["question"]),
            top_k=10,
            question_date=q.get("question_date"),
            include_historical=False,
            hops=2,
        )
        dt_ms = (time.perf_counter() - t0) * 1000.0
        rel = set(q["relevant"])
        rows.append(
            {
                "id": q["id"],
                "r1": recall_at_k(ranked, rel, 1),
                "r5": recall_at_k(ranked, rel, 5),
                "r10": recall_at_k(ranked, rel, 10),
                "ndcg10": ndcg_at_k(ranked, rel, 10),
                "mrr": mrr_score(ranked, rel),
                "latency_ms": round(dt_ms, 4),
            }
        )
    return summarize_retrieval(rows)


def _read_next_array_item(
    fh: Any, decoder: json.JSONDecoder, buf: str, pos: int, chunk_size: int
) -> tuple[Any, str, int, bool]:
    while True:
        while pos < len(buf) and buf[pos] in " \t\r\n,":
            pos += 1
        if pos >= len(buf):
            chunk = fh.read(chunk_size)
            if not chunk:
                return None, "", 0, True
            buf, pos = chunk, 0
            continue
        if buf[pos] == "]":
            return None, buf, pos + 1, True
        try:
            obj, end = decoder.raw_decode(buf, pos)
            if end > chunk_size:
                return obj, buf[end:], 0, False
            return obj, buf, end, False
        except json.JSONDecodeError:
            chunk = fh.read(chunk_size)
            if not chunk:
                raise
            buf = buf[pos:] + chunk
            pos = 0


def _iter_json_array(dataset_path: Path, limit: int = 0) -> Iterator[dict[str, Any]]:
    """Stream top-level JSON array items in 4 MB chunks with O(1) RAM overhead."""
    decoder = json.JSONDecoder()
    chunk_size = 4 * 1024 * 1024
    yielded = 0
    with dataset_path.open("r", encoding="utf-8") as fh:
        buf = fh.read(chunk_size)
        pos = buf.find("[")
        if pos < 0:
            raise ValueError(f"Expected JSON array in {dataset_path}")
        pos += 1
        while True:
            obj, buf, pos, done = _read_next_array_item(fh, decoder, buf, pos, chunk_size)
            if done:
                return
            if isinstance(obj, dict):
                yield obj
                yielded += 1
                if limit > 0 and yielded >= limit:
                    return


def _build_lme_docs(item: dict[str, Any]) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    sess_ids = item.get("haystack_session_ids") or []
    sess_dates = item.get("haystack_dates") or []
    for s_idx, turns in enumerate(item.get("haystack_sessions") or []):
        sid = str(sess_ids[s_idx]) if s_idx < len(sess_ids) else f"sess_{s_idx}"
        sdate = str(sess_dates[s_idx]) if s_idx < len(sess_dates) else ""
        text = "\n".join(
            f"{t.get('role', 'user')}: {t.get('content', '')}"
            for t in turns
            if isinstance(t, dict)
        )
        docs.append(
            {"id": sid, "wing": "coding", "room": "lme", "text": text, "timestamp": sdate}
        )
    return docs


def _builtin_lme_items() -> list[dict[str, Any]]:
    return [
        {
            "question_id": "lme_mini_01",
            "question": "Which database replaced MySQL for analytics?",
            "question_date": "2026-12-18",
            "answer_session_ids": ["sess_2"],
            "haystack_session_ids": ["sess_1", "sess_2", "sess_3"],
            "haystack_dates": ["2026-11-01", "2026-12-01", "2026-12-10"],
            "haystack_sessions": [
                [{"role": "user", "content": "We run transactional traffic on Postgres 16."}],
                [
                    {
                        "role": "user",
                        "content": "We migrated local OLAP analytics from MySQL to DuckDB.",
                    }
                ],
                [{"role": "user", "content": "Frontend deploys via Vite bundler."}],
            ],
        }
    ]


def run_longmemeval_suite(
    dataset_path: Path | None,
    *,
    limit: int = 0,
    enable_dense: bool = True,
    work_dir: Path,
) -> dict[str, Any]:
    """Run LongMemEval retrieval recall benchmark (separated from End-to-End QA)."""
    from git_cortex.plumbing import GitPlumbing

    if dataset_path is not None and dataset_path.is_file():
        item_iter: Iterator[dict[str, Any]] = _iter_json_array(dataset_path, limit=limit)
        mode = "external_dataset"
    else:
        mode = "builtin_offline_mini"
        item_iter = iter(_builtin_lme_items())

    work_dir.mkdir(parents=True, exist_ok=True)
    tpl_dir = work_dir / "_template"
    tpl_plumbing = GitPlumbing(tpl_dir, use_reftable=True)
    tpl_plumbing.init_cortex_repo()
    tpl_plumbing.close()

    rows: list[dict[str, Any]] = []
    t_suite_start = time.perf_counter()
    for idx, item in enumerate(item_iter):
        docs = _build_lme_docs(item)
        q_dir = work_dir / f"lme_{idx}"
        eng = GitCortexBenchEngine(q_dir, enable_dense=enable_dense, template_repo_dir=tpl_dir)
        try:
            eng.ingest(docs)
            t0 = time.perf_counter()
            ranked = eng.query(
                str(item["question"]), top_k=10, question_date=item.get("question_date")
            )
            dt_ms = (time.perf_counter() - t0) * 1000.0
            rel = {str(x) for x in (item.get("answer_session_ids") or [])}
            rows.append(
                {
                    "id": item.get("question_id", f"lme_{idx}"),
                    "question_type": str(item.get("question_type") or "unknown"),
                    "r1": recall_at_k(ranked, rel, 1),
                    "r5": recall_at_k(ranked, rel, 5),
                    "r10": recall_at_k(ranked, rel, 10),
                    "ndcg10": ndcg_at_k(ranked, rel, 10),
                    "mrr": mrr_score(ranked, rel),
                    "latency_ms": round(dt_ms, 4),
                }
            )
        finally:
            eng.close()
            shutil.rmtree(q_dir, ignore_errors=True)
            if (idx + 1) % 25 == 0:
                gc.collect()
            if (idx + 1) % 50 == 0:
                done_n = len(rows)
                r5_cur = sum(float(r["r5"]) for r in rows) / max(1, done_n)
                r10_cur = sum(float(r["r10"]) for r in rows) / max(1, done_n)
                elapsed = time.perf_counter() - t_suite_start
                sys.stderr.write(
                    f"[longmemeval] {done_n} done in {elapsed:.1f}s "
                    f"(R@5={r5_cur:.4f}, R@10={r10_cur:.4f}, HWM={current_process_hwm_mb()}MB)\n"
                )
                sys.stderr.flush()

    shutil.rmtree(tpl_dir, ignore_errors=True)
    by_type_rows: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_type_rows.setdefault(str(r.get("question_type") or "unknown"), []).append(r)
    by_type = {k: summarize_retrieval(v) for k, v in sorted(by_type_rows.items())}

    return {
        "benchmark": "LongMemEval",
        "mode": mode,
        "engine_mode": "vectors" if enable_dense else "stdlib",
        "metric_family": "retrieval_recall_only",
        "retrieval_recall": summarize_retrieval(rows),
        "by_type": by_type,
        "end_to_end_qa": {
            "evaluated": False,
            "llm_judge_accuracy": None,
            "note": "Retrieval Recall is strictly separated from End-to-End LLM QA Accuracy.",
        },
    }


def run_locomo_suite(
    dataset_path: Path | None,
    *,
    limit: int = 0,
    enable_dense: bool = True,
    work_dir: Path,
) -> dict[str, Any]:
    """Run LoCoMo retrieval recall benchmark (separated from End-to-End QA)."""
    if dataset_path is not None and dataset_path.is_file():
        all_convos = json.loads(dataset_path.read_text(encoding="utf-8"))
        convos = all_convos[:limit] if limit > 0 else all_convos
        mode = "external_dataset"
    else:
        mode = "builtin_offline_mini"
        convos = [
            {
                "sample_id": "locomo_mini_01",
                "conversation": {
                    "session_1": [
                        {
                            "dia_id": "D1:1",
                            "speaker": "Alice",
                            "text": "Max started chess club in October.",
                        }
                    ],
                    "session_1_date_time": "2026-10-05",
                    "session_2": [
                        {
                            "dia_id": "D2:1",
                            "speaker": "Alice",
                            "text": "Our billing system migrated from EUR to USD.",
                        }
                    ],
                    "session_2_date_time": "2026-11-12",
                },
                "qa": [
                    {
                        "question": "When did Max start chess club?",
                        "answer": "October",
                        "evidence": ["D1:1"],
                    },
                    {
                        "question": "Which currency did billing migrate to?",
                        "answer": "USD",
                        "evidence": ["D2:1"],
                    },
                ],
            }
        ]

    rows: list[dict[str, Any]] = []
    for c_idx, sample in enumerate(convos):
        convo = sample.get("conversation") or {}
        docs: list[dict[str, Any]] = []
        s_num = 1
        while f"session_{s_num}" in convo:
            turns = convo[f"session_{s_num}"]
            sdate = str(convo.get(f"session_{s_num}_date_time") or "")
            text = "\n".join(
                f"[{t.get('dia_id', '')}] {t.get('speaker', '')}: {t.get('text', '')}"
                for t in turns
            )
            docs.append(
                {
                    "id": f"D{s_num}",
                    "wing": "coding",
                    "room": "locomo",
                    "text": text,
                    "timestamp": sdate,
                }
            )
            s_num += 1

        eng = GitCortexBenchEngine(work_dir / f"locomo_{c_idx}", enable_dense=enable_dense)
        try:
            eng.ingest(docs)
            for q_idx, qa in enumerate(sample.get("qa") or []):
                ev_sessions: set[str] = set()
                for ev in qa.get("evidence") or []:
                    for part in re.split(r"[;\s]+", str(ev).strip()):
                        if ":" in part:
                            ev_sessions.add(part.split(":", 1)[0].strip())
                if not ev_sessions:
                    continue
                t0 = time.perf_counter()
                ranked = eng.query(str(qa["question"]), top_k=10)
                dt_ms = (time.perf_counter() - t0) * 1000.0
                rows.append(
                    {
                        "id": f"loc_{c_idx}_{q_idx}",
                        "category": int(qa.get("category", 0) or 0),
                        "r1": recall_at_k(ranked, ev_sessions, 1),
                        "r5": recall_at_k(ranked, ev_sessions, 5),
                        "r10": recall_at_k(ranked, ev_sessions, 10),
                        "ndcg10": ndcg_at_k(ranked, ev_sessions, 10),
                        "mrr": mrr_score(ranked, ev_sessions),
                        "latency_ms": round(dt_ms, 4),
                    }
                )
        finally:
            eng.close()

    by_cat_rows: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_cat_rows.setdefault(str(r.get("category", 0)), []).append(r)
    by_category = {k: summarize_retrieval(v) for k, v in sorted(by_cat_rows.items())}

    return {
        "benchmark": "LoCoMo",
        "mode": mode,
        "engine_mode": "vectors" if enable_dense else "stdlib",
        "conversations": len(convos),
        "qa_pairs_total": sum(len(c.get("qa") or []) for c in convos),
        "metric_family": "retrieval_recall_only",
        "retrieval_recall": summarize_retrieval(rows),
        "by_category": by_category,
        "end_to_end_qa": {
            "evaluated": False,
            "token_f1": None,
            "llm_judge_accuracy": None,
            "note": "Retrieval Recall (R@10) is strictly separated from End-to-End QA F1/Judge.",
        },
    }


def run_w1_to_w6_suite(work_dir: Path) -> dict[str, Any]:
    """Run self-contained W1..W6 retrieval & operational footprint arena."""
    workloads = build_w1_to_w4_workloads()
    results: dict[str, Any] = {}
    for w_name, (docs, queries) in workloads.items():
        eng_results: dict[str, Any] = {}
        for eng_name, factory in (
            ("git_cortex", lambda d: GitCortexBenchEngine(d)),
            ("sqlite_fts5_bm25", lambda d: SqliteFts5BenchEngine(d / "fts5.sqlite3")),
            ("naive_git_notes", lambda d: NaiveGitNotesBenchEngine(d)),
        ):
            eng_dir = work_dir / w_name / eng_name
            eng_dir.mkdir(parents=True, exist_ok=True)
            eng = factory(eng_dir)
            try:
                t_ing = time.perf_counter()
                eng.ingest(docs)
                ing_ms = round((time.perf_counter() - t_ing) * 1000.0, 2)
                metrics = _eval_queries(eng, queries)
                metrics["ingest_ms"] = ing_ms
                eng_results[eng_name] = metrics
            finally:
                eng.close()
        results[w_name] = eng_results

    return {
        "workloads": results,
        "w6_footprint": {"vmhwm_mb": current_process_hwm_mb()},
    }


def run_benchmark_suite(
    *,
    suite: str = "all",
    longmemeval_json: Path | None = None,
    locomo_json: Path | None = None,
    limit: int = 0,
    enable_dense: bool = True,
) -> dict[str, Any]:
    """Execute requested benchmark suite(s) inside an isolated temporary directory."""
    with tempfile.TemporaryDirectory(prefix="gc_oss_bench_") as tmp_str:
        work_dir = Path(tmp_str)
        report: dict[str, Any] = {
            "ok": True,
            "suite": suite,
            "engine_mode": "vectors" if enable_dense else "stdlib",
            "epistemic_firewall": "retrieval_recall_and_end_to_end_qa_strictly_separated",
            "sections": {},
        }
        if suite in ("all", "w1_w6"):
            report["sections"]["w1_w6"] = run_w1_to_w6_suite(work_dir / "w1_w6")
        if suite in ("all", "longmemeval"):
            report["sections"]["longmemeval"] = run_longmemeval_suite(
                longmemeval_json,
                limit=limit,
                enable_dense=enable_dense,
                work_dir=work_dir / "lme",
            )
        if suite in ("all", "locomo"):
            report["sections"]["locomo"] = run_locomo_suite(
                locomo_json,
                limit=limit,
                enable_dense=enable_dense,
                work_dir=work_dir / "locomo",
            )
        return report


def _render_markdown_report(report: dict[str, Any]) -> str:
    lines = [
        "# git-cortex Reproducible Benchmark Report",
        f"- **Epistemic Firewall:** `{report['epistemic_firewall']}`",
        "",
    ]
    secs = report.get("sections", {})
    if "w1_w6" in secs:
        lines.append("## W1..W4 Retrieval Recall (`R@5` / `NDCG@10`, NOT End-to-End QA)")
        for wname, engines in secs["w1_w6"]["workloads"].items():
            for ename, m in engines.items():
                lines.append(
                    f"- **{wname} / {ename}**: R@1={m['recall_at_1']} R@5={m['recall_at_5']} "
                    f"NDCG@10={m['ndcg_at_10']} p50={m['latency_p50_ms']}ms"
                )
    for key in ("longmemeval", "locomo"):
        if key in secs:
            sec = secs[key]
            rr = sec["retrieval_recall"]
            lines.append(f"\n## {sec['benchmark']} ({sec['mode']})")
            lines.append(
                f"- **Retrieval Recall:** R@1={rr['recall_at_1']} R@5={rr['recall_at_5']} "
                f"R@10={rr['recall_at_10']} NDCG@10={rr['ndcg_at_10']}"
            )
            lines.append(f"- **End-to-End QA:** evaluated={sec['end_to_end_qa']['evaluated']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for reproducible OSS benchmarks."""
    parser = argparse.ArgumentParser(description="Run git-cortex competitor benchmark suites.")
    parser.add_argument("--suite", choices=["all", "w1_w6", "longmemeval", "locomo"], default="all")
    parser.add_argument("--longmemeval-json", default=None)
    parser.add_argument("--locomo-json", default=None)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--mode", choices=["vectors", "stdlib"], default="vectors")
    parser.add_argument(
        "--format", dest="fmt", choices=["json", "markdown", "quipu"], default="markdown"
    )
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    lme_path = Path(args.longmemeval_json).expanduser().resolve() if args.longmemeval_json else None
    loc_path = Path(args.locomo_json).expanduser().resolve() if args.locomo_json else None
    report = run_benchmark_suite(
        suite=args.suite,
        longmemeval_json=lme_path,
        locomo_json=loc_path,
        limit=max(0, int(args.limit)),
        enable_dense=(args.mode == "vectors"),
    )

    if args.fmt == "json":
        rendered = json.dumps(report, indent=2, ensure_ascii=False)
    elif args.fmt == "quipu":
        from git_cortex.triad_codec import dump_quipu

        rendered = dump_quipu(report, doc_id="git_cortex.benchmarks")
    else:
        rendered = _render_markdown_report(report)

    if args.out:
        out_path = Path(args.out).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered + "\n", encoding="utf-8")
    sys.stdout.write(rendered + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
