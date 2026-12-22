"""Ephemeral read-only SQLite cache, bilingual concept-anchor search, 2-hop PPR, and FSRS/ZPD."""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import math
import os
import re
import sqlite3
import tempfile
import threading
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from git_cortex.models import (
    AttractorSpec,
    HallType,
    SAEProfile,
    SearchHit,
    decode_bitemporal_note,
    decode_epigenetic_note,
    decode_fsrs_note,
    decode_pheromone_note,
    decode_tunnel_note,
    decode_wunderkammer_note,
    decode_zeigarnik_note,
)
from git_cortex.plumbing import GitPlumbing
from git_cortex.rust_bridge import (
    RustBridge,
    compute_simhash64,
    extract_concept_anchors,
    transliterate_kmu2010,
)

CACHE_REL_PATH: Path = Path(".git/info/cortex_cache.sqlite3")
_CACHE_SCHEMA_VERSION = "3"
_RRF_K = 60.0
_ONNX_MODEL_DIR = Path.home() / ".cache" / "chroma" / "onnx_models" / "all-MiniLM-L6-v2" / "onnx"

_TOKEN_RE = re.compile(r"[0-9A-Za-z\u0400-\u04FF_]+")
_FRONTMATTER_KV_RE = re.compile(r"^([A-Za-z0-9_]+)\s*:\s*(.*)$")
_STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "have",
        "has",
        "had",
        "do",
        "does",
        "did",
        "will",
        "would",
        "could",
        "should",
        "may",
        "might",
        "can",
        "what",
        "which",
        "who",
        "whom",
        "when",
        "where",
        "why",
        "how",
        "i",
        "me",
        "my",
        "we",
        "our",
        "you",
        "your",
        "he",
        "she",
        "it",
        "they",
        "them",
        "their",
        "this",
        "that",
        "these",
        "those",
        "in",
        "on",
        "at",
        "to",
        "for",
        "of",
        "with",
        "by",
        "from",
        "about",
        "as",
        "into",
        "through",
        "and",
        "or",
        "but",
        "not",
        "if",
        "then",
        "so",
        "я",
        "ти",
        "він",
        "вона",
        "воно",
        "ми",
        "ви",
        "вони",
        "в",
        "у",
        "на",
        "з",
        "із",
        "зі",
        "до",
        "від",
        "про",
        "для",
        "та",
        "і",
        "й",
        "або",
        "але",
        "чи",
        "що",
        "як",
        "коли",
        "де",
        "хто",
        "який",
        "яка",
        "яке",
        "які",
        "це",
        "цей",
        "ця",
        "ці",
        "той",
        "те",
        "ті",
        "не",
        "ні",
        "так",
        "ще",
        "вже",
        "би",
        "б",
    }
)

_DDL_STATEMENTS: tuple[str, ...] = (
    "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT)",
    """CREATE TABLE IF NOT EXISTS drawers(
        sha TEXT PRIMARY KEY,
        commit_sha TEXT,
        wing TEXT,
        hall TEXT,
        room TEXT,
        drawer_id TEXT,
        aaak_cue TEXT,
        content TEXT,
        created_at TEXT,
        source_path TEXT DEFAULT '',
        source_blob_sha TEXT DEFAULT '',
        dense_q8 BLOB
    )""",
    "CREATE INDEX IF NOT EXISTS idx_drawers_wing ON drawers(wing)",
    """CREATE VIRTUAL TABLE IF NOT EXISTS drawers_fts USING fts5(
        sha UNINDEXED, wing, hall, room, aaak_cue, content,
        tokenize='porter unicode61'
    )""",
    """CREATE TABLE IF NOT EXISTS concept_anchors(
        anchor_id INTEGER NOT NULL,
        sha TEXT NOT NULL,
        weight REAL NOT NULL DEFAULT 1.0,
        qvec BLOB,
        PRIMARY KEY(anchor_id, sha)
    ) WITHOUT ROWID""",
    "CREATE INDEX IF NOT EXISTS idx_concept_anchors_sha ON concept_anchors(sha)",
    """CREATE TABLE IF NOT EXISTS tunnel_edges(
        src_sha TEXT,
        dst_sha TEXT,
        hall TEXT,
        boundary_object TEXT,
        weight REAL,
        direction TEXT,
        tier TEXT,
        pheromone REAL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_tunnel_src ON tunnel_edges(src_sha)",
    "CREATE INDEX IF NOT EXISTS idx_tunnel_dst ON tunnel_edges(dst_sha)",
    """CREATE TABLE IF NOT EXISTS fsrs_state(
        sha TEXT PRIMARY KEY,
        difficulty REAL,
        stability REAL,
        reps INTEGER,
        lapses INTEGER,
        last_review TEXT,
        target_retention REAL
    )""",
    """CREATE TABLE IF NOT EXISTS bitemporal_triples(
        note_sha TEXT,
        subject TEXT,
        predicate TEXT,
        obj TEXT,
        valid_from TEXT,
        valid_to TEXT,
        superseded_by TEXT,
        tx_at TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS idx_bitemporal_subj ON bitemporal_triples(subject)",
    """CREATE TABLE IF NOT EXISTS epigenetic_marks(
        sha TEXT PRIMARY KEY,
        state TEXT,
        slot_tag TEXT,
        weight REAL,
        updated_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS zeigarnik_loops(
        sha TEXT PRIMARY KEY,
        status TEXT,
        tension REAL,
        schema_mismatch INTEGER,
        updated_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS pheromone_weights(
        src_sha TEXT,
        dst_sha TEXT,
        tau REAL,
        hits INTEGER,
        last_hit TEXT,
        PRIMARY KEY(src_sha, dst_sha)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS attractor_hits(
        drawer_sha TEXT,
        attractor_id TEXT,
        score REAL,
        PRIMARY KEY(drawer_sha, attractor_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS wunderkammer_anomalies(
        sha TEXT PRIMARY KEY,
        paradigm TEXT,
        weight REAL,
        status TEXT,
        domain TEXT,
        summary TEXT,
        created_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS entities(
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        type TEXT NOT NULL DEFAULT 'entity',
        properties TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS idx_entities_name ON entities(name)",
    """CREATE TABLE IF NOT EXISTS triples(
        id TEXT PRIMARY KEY,
        subject TEXT NOT NULL,
        predicate TEXT NOT NULL,
        object TEXT NOT NULL,
        valid_from TEXT,
        valid_to TEXT,
        confidence REAL NOT NULL DEFAULT 1.0,
        source_closet TEXT DEFAULT '',
        source_file TEXT DEFAULT '',
        source_drawer_id TEXT DEFAULT '',
        adapter_name TEXT DEFAULT 'git-cortex',
        extracted_at TEXT DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS idx_triples_subj ON triples(subject)",
    "CREATE INDEX IF NOT EXISTS idx_triples_obj ON triples(object)",
    "CREATE INDEX IF NOT EXISTS idx_triples_pred ON triples(predicate)",
)


class _DenseEncoder:
    """Optional zero-ChromaDB ONNX all-MiniLM-L6-v2 encoder with int8 quantization."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._initialized = False
        self._available = False
        self._session: Any = None
        self._vocab: dict[str, int] = {}
        self._fast_tokenizer: Any = None
        self._query_cache: OrderedDict[str, bytes] = OrderedDict()
        self._doc_cache: OrderedDict[bytes, bytes] = OrderedDict()
        self._np: Any = None

    def _ensure_loaded(self) -> bool:
        if self._initialized:
            return self._available
        with self._lock:
            if self._initialized:
                return self._available  # type: ignore[unreachable]
            self._initialized = True
            model_path = _ONNX_MODEL_DIR / "model.onnx"
            vocab_path = _ONNX_MODEL_DIR / "vocab.txt"
            if not model_path.is_file() or not vocab_path.is_file():
                return False
            try:
                import numpy as np  # noqa: PLC0415
                import onnxruntime as ort  # noqa: PLC0415

                vocab = {
                    line.rstrip("\r\n"): idx
                    for idx, line in enumerate(
                        vocab_path.read_text(encoding="utf-8", errors="replace").splitlines()
                    )
                }
                tok_json = _ONNX_MODEL_DIR / "tokenizer.json"
                if tok_json.is_file():
                    try:
                        from tokenizers import Tokenizer  # noqa: PLC0415

                        tok = Tokenizer.from_file(str(tok_json))
                        tok.no_padding()
                        self._fast_tokenizer = tok
                    except Exception:
                        self._fast_tokenizer = None
                opts = ort.SessionOptions()
                opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                opts.inter_op_num_threads = 1
                opts.intra_op_num_threads = 2
                opts.log_severity_level = 3
                sess = ort.InferenceSession(
                    str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
                )
                dummy_ids = np.array([[101, 102]], dtype=np.int64)
                dummy_mask = np.ones((1, 2), dtype=np.int64)
                dummy_z = np.zeros((1, 2), dtype=np.int64)
                sess.run(
                    None,
                    {
                        "input_ids": dummy_ids,
                        "attention_mask": dummy_mask,
                        "token_type_ids": dummy_z,
                    },
                )
                self._np = np
                self._vocab = vocab
                self._session = sess
                self._available = True
            except Exception:
                self._available = False
            return self._available

    @property
    def available(self) -> bool:
        return self._ensure_loaded()

    def _wordpiece(self, word: str) -> list[int]:
        unk_id = self._vocab.get("[UNK]", 100)
        if word in self._vocab:
            return [self._vocab[word]]
        sub_ids: list[int] = []
        start = 0
        n = len(word)
        while start < n:
            end = n
            cur_id: int | None = None
            while start < end:
                sub = word[start:end] if start == 0 else f"##{word[start:end]}"
                if sub in self._vocab:
                    cur_id = self._vocab[sub]
                    break
                end -= 1
            if cur_id is None:
                return [unk_id]
            sub_ids.append(cur_id)
            start = end
        return sub_ids

    def _tokenize_ids(self, text: str, max_len: int = 128) -> list[int]:
        cls_id = self._vocab.get("[CLS]", 101)
        sep_id = self._vocab.get("[SEP]", 102)
        ids = [cls_id]
        for raw_tok in re.findall(r"[0-9A-Za-z\u0400-\u04FF]+|[^\s\w]", text.lower()):
            ids.extend(self._wordpiece(raw_tok))
            if len(ids) >= max_len - 1:
                break
        ids = ids[: max_len - 1]
        ids.append(sep_id)
        return ids

    def _encode_batch_ids(self, texts: list[str], max_length: int) -> list[list[int]]:
        if self._fast_tokenizer is not None:
            clean_texts = [t.encode("utf-8", errors="replace").decode("utf-8") for t in texts]
            with self._lock:
                self._fast_tokenizer.enable_truncation(max_length=max_length)
                if len(clean_texts) == 1:
                    return [self._fast_tokenizer.encode(clean_texts[0]).ids]
                encs = self._fast_tokenizer.encode_batch(clean_texts)
            return [enc.ids for enc in encs]
        return [self._tokenize_ids(t, max_len=max_length) for t in texts]

    def encode_f32_batch(self, texts: list[str], *, max_length: int = 128) -> Any:
        if not texts or not self._ensure_loaded():
            return None
        np = self._np
        batch_ids = self._encode_batch_ids(texts, max_length)
        max_len = max(len(x) for x in batch_ids)
        b_size = len(batch_ids)
        input_ids = np.zeros((b_size, max_len), dtype=np.int64)
        attn_mask = np.zeros((b_size, max_len), dtype=np.int64)
        token_type = np.zeros((b_size, max_len), dtype=np.int64)
        for idx, seq in enumerate(batch_ids):
            slen = len(seq)
            input_ids[idx, :slen] = seq
            attn_mask[idx, :slen] = 1
        outputs = self._session.run(
            None,
            {
                "input_ids": input_ids,
                "attention_mask": attn_mask,
                "token_type_ids": token_type,
            },
        )
        token_emb = outputs[0]
        mask_exp = attn_mask[:, :, None].astype(np.float32)
        summed = (token_emb * mask_exp).sum(axis=1)
        counts = np.clip(mask_exp.sum(axis=1), a_min=1e-9, a_max=None)
        pooled = summed / counts
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        norms = np.clip(norms, a_min=1e-12, a_max=None)
        return (pooled / norms).astype(np.float32)

    def encode_query_q8(self, query: str) -> bytes | None:
        if not query or not self._ensure_loaded():
            return None
        q_hash = hashlib.sha256(query.encode("utf-8", errors="replace")).hexdigest()
        with self._lock:
            cached = self._query_cache.get(q_hash)
            if cached is not None:
                self._query_cache.move_to_end(q_hash)
                return cached
        vecs = self.encode_f32_batch([query], max_length=64)
        if vecs is None:
            return None
        np = self._np
        q8_bytes = bytes(np.clip(np.round(vecs[0] * 127.0), -127, 127).astype(np.int8).tobytes())
        with self._lock:
            self._query_cache[q_hash] = q8_bytes
            self._query_cache.move_to_end(q_hash)
            while len(self._query_cache) > 1024:
                self._query_cache.popitem(last=False)
        return q8_bytes

    def _encode_q8_misses(
        self,
        misses: list[tuple[int, bytes, str]],
        out: list[bytes | None],
        step: int,
    ) -> None:
        np = self._np
        for start in range(0, len(misses), step):
            chunk = misses[start : start + step]
            vecs = self.encode_f32_batch([item[2] for item in chunk], max_length=128)
            if vecs is None:
                continue
            q8 = np.clip(np.round(vecs * 127.0), -127, 127).astype(np.int8)
            with self._lock:
                for i, (orig_idx, d_key, _) in enumerate(chunk):
                    raw_b = bytes(q8[i].tobytes())
                    out[orig_idx] = raw_b
                    self._doc_cache[d_key] = raw_b
                    self._doc_cache.move_to_end(d_key)
                while len(self._doc_cache) > 16384:
                    self._doc_cache.popitem(last=False)

    def encode_q8_batch(self, texts: list[str], chunk_size: int = 64) -> list[bytes | None]:
        if not texts or not self._ensure_loaded():
            return [None] * len(texts)
        out: list[bytes | None] = [None] * len(texts)
        misses: list[tuple[int, bytes, str]] = []
        keys = [hashlib.sha256(t.encode("utf-8", errors="replace")).digest() for t in texts]
        with self._lock:
            for idx, (d_key, t) in enumerate(zip(keys, texts, strict=True)):
                hit = self._doc_cache.get(d_key)
                if hit is not None:
                    self._doc_cache.move_to_end(d_key)
                    out[idx] = hit
                else:
                    misses.append((idx, d_key, t))
        if misses:
            self._encode_q8_misses(misses, out, max(1, chunk_size))
        return out

    def score_q8_rows(
        self,
        query: str,
        rows: list[tuple[str, bytes]],
        *,
        top_n: int = 24,
        min_score: float = 0.18,
    ) -> dict[str, float]:
        if not rows or not self._ensure_loaded():
            return {}
        q_vecs = self.encode_f32_batch([query])
        if q_vecs is None:
            return {}
        np = self._np
        q_vec = q_vecs[0]
        dim = int(q_vec.shape[0])
        valid_shas: list[str] = []
        valid_bufs: list[bytes] = []
        for sha, blob in rows:
            if len(blob) == dim:
                valid_shas.append(sha)
                valid_bufs.append(blob)
        if not valid_bufs:
            return {}
        mat = np.frombuffer(b"".join(valid_bufs), dtype=np.int8).reshape(len(valid_bufs), dim)
        sims = mat.astype(np.float32) @ (q_vec / 127.0)
        return self._top_n_from_sims(valid_shas, sims, top_n, min_score)

    def _top_n_from_sims(
        self,
        valid_shas: list[str],
        sims: Any,
        top_n: int,
        min_score: float,
    ) -> dict[str, float]:
        np = self._np
        n = len(valid_shas)
        if n <= top_n:
            idxs = np.argsort(-sims)
        else:
            part = np.argpartition(-sims, top_n - 1)[:top_n]
            idxs = part[np.argsort(-sims[part])]
        out: dict[str, float] = {}
        for i in idxs:
            sc = float(sims[int(i)])
            if sc >= min_score:
                out[valid_shas[int(i)]] = sc
        return out

    def score_cached_matrix(
        self,
        query: str,
        valid_shas: list[str],
        mat_f32: Any,
        *,
        top_n: int = 24,
        min_score: float = 0.18,
    ) -> dict[str, float]:
        if not valid_shas or not self._ensure_loaded():
            return {}
        q8_bytes = self.encode_query_q8(query)
        if q8_bytes is None:
            return {}
        np = self._np
        q_vec = np.frombuffer(q8_bytes, dtype=np.int8).astype(np.float32) / 127.0
        sims = mat_f32 @ q_vec
        return self._top_n_from_sims(valid_shas, sims, top_n, min_score)


_DENSE_ENCODER = _DenseEncoder()


def resolve_cache_path(repo_path: Path) -> Path:
    """Resolve the ephemeral SQLite cache path without creating any file."""
    dot_git = repo_path / ".git"
    if dot_git.is_dir():
        return dot_git / "info" / "cortex_cache.sqlite3"
    if dot_git.is_file():
        try:
            raw = dot_git.read_text(encoding="utf-8", errors="replace").strip()
            if raw.startswith("gitdir:"):
                git_dir = Path(raw[7:].strip())
                if not git_dir.is_absolute():
                    git_dir = (repo_path / git_dir).resolve()
                return git_dir / "info" / "cortex_cache.sqlite3"
        except OSError:
            pass
    if (repo_path / "HEAD").is_file() and (repo_path / "objects").is_dir():
        return repo_path / "info" / "cortex_cache.sqlite3"
    return repo_path / CACHE_REL_PATH


def open_readonly_cache(cache_path: Path) -> sqlite3.Connection | None:
    """Open SQLite cache strictly in read-only mode after checking non-empty valid DB."""
    if not cache_path.is_file():
        return None
    conn: sqlite3.Connection | None = None
    try:
        if cache_path.stat().st_size <= 0:
            return None
        uri = f"{cache_path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
        return conn
    except (OSError, sqlite3.Error):
        if conn is not None:
            conn.close()
        return None


_RO_CONN_LOCAL = threading.local()


def _evict_borrowed_cache(cache_path: Path) -> None:
    store: dict[str, tuple[tuple[str, int, int, int], sqlite3.Connection]] = getattr(
        _RO_CONN_LOCAL, "conns", {}
    )
    entry = store.pop(str(cache_path), None)
    if entry is not None:
        with contextlib.suppress(sqlite3.Error):
            entry[1].close()


def _borrow_readonly_cache(cache_path: Path) -> sqlite3.Connection | None:
    store: dict[str, tuple[tuple[str, int, int, int], sqlite3.Connection]] | None = getattr(
        _RO_CONN_LOCAL, "conns", None
    )
    if store is None:
        store = {}
        _RO_CONN_LOCAL.conns = store
    path_str = str(cache_path)
    try:
        st = cache_path.stat()
    except OSError:
        _evict_borrowed_cache(cache_path)
        return None
    if st.st_size <= 0:
        _evict_borrowed_cache(cache_path)
        return None
    sig = (path_str, st.st_ino, st.st_mtime_ns, st.st_size)
    cached = store.get(path_str)
    if cached is not None:
        if cached[0] == sig:
            return cached[1]
        _evict_borrowed_cache(cache_path)
    conn = open_readonly_cache(cache_path)
    if conn is None:
        return None
    if len(store) >= 8:
        oldest_k = next(iter(store))
        old_entry = store.pop(oldest_k)
        with contextlib.suppress(sqlite3.Error):
            old_entry[1].close()
    store[path_str] = (sig, conn)
    return conn


def _tokenize(text: str) -> list[str]:
    return [m.group(0).lower() for m in _TOKEN_RE.finditer(text)]


@functools.lru_cache(maxsize=4096)
def _trigrams(text: str) -> frozenset[str]:
    norm = " ".join(_tokenize(text))
    if len(norm) < 3:
        return frozenset({norm}) if norm else frozenset()
    return frozenset(norm[i : i + 3] for i in range(len(norm) - 2))


def _trigram_jaccard(q_tris: set[str] | frozenset[str], d_tris: set[str] | frozenset[str]) -> float:
    if not q_tris or not d_tris:
        return 0.0
    inter = len(q_tris & d_tris)
    if inter == 0:
        return 0.0
    return inter / (len(q_tris) + len(d_tris) - inter)


def _simhash_similarity(a: bytes | None, b: bytes | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    diff_bits = 0
    for ba, bb in zip(a, b, strict=True):
        diff_bits += (ba ^ bb).bit_count()
    total_bits = len(a) * 8
    return max(0.0, 1.0 - (diff_bits / total_bits))


def _parse_iso_dt(value: str) -> datetime | None:
    raw = value.strip()
    if not raw or raw.lower() == "null":
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except ValueError:
        return None


def _parse_frontmatter_lines(lines: list[str]) -> tuple[dict[str, str], str]:
    end_idx = next(
        (idx for idx in range(1, min(len(lines), 40)) if lines[idx].strip() == "---"), -1
    )
    if end_idx <= 0:
        return {}, "\n".join(lines)
    meta: dict[str, str] = {}
    for meta_line in lines[1:end_idx]:
        match = _FRONTMATTER_KV_RE.match(meta_line.strip())
        if match:
            meta[match.group(1).lower()] = match.group(2).strip().strip('"').strip("'")
    return meta, "\n".join(lines[end_idx + 1 :]).strip()


def _parse_drawer_blob(
    blob_text: str,
    rel_path: str,
    blob_sha: str,
    commit_sha: str,
    wing_from_ref: str,
) -> dict[str, str]:
    parts = Path(rel_path).parts
    # Expected layout: drawers/<hall>/<room>/<id>.md
    is_drawer_path = len(parts) >= 4 and parts[0] == "drawers"
    hall = parts[1] if is_drawer_path else HallType.METHODOLOGICAL.value
    room = parts[2] if is_drawer_path else "general"
    drawer_id = Path(parts[-1]).stem if parts else blob_sha[:12]
    wing = wing_from_ref
    aaak_cue = ""
    created_at = ""
    source_path = ""
    source_blob_sha = ""
    content = blob_text

    lines = blob_text.splitlines()
    if lines and lines[0].strip() == "---":
        meta, content = _parse_frontmatter_lines(lines)
        drawer_id = meta.get("drawer_id") or drawer_id
        wing = meta.get("wing") or wing
        hall = meta.get("hall") or hall
        room = meta.get("room") or room
        aaak_cue = meta.get("aaak_cue") or meta.get("aaak") or ""
        created_at = meta.get("created_at") or ""
        source_path = meta.get("source_path") or ""
        source_blob_sha = meta.get("source_blob_sha") or ""
    else:
        for head_line in lines[:8]:
            if head_line.strip().lower().startswith(("aaak:", "aaak_cue:")):
                aaak_cue = head_line.split(":", 1)[1].strip()
                break

    return {
        "sha": blob_sha,
        "commit_sha": commit_sha,
        "wing": wing,
        "hall": hall,
        "room": room,
        "drawer_id": drawer_id,
        "aaak_cue": aaak_cue,
        "content": content,
        "created_at": created_at,
        "source_path": source_path,
        "source_blob_sha": source_blob_sha,
    }


def _list_refs(plumbing: GitPlumbing, prefix: str) -> dict[str, str]:
    proc = plumbing.run_git(
        ["for-each-ref", "--format=%(refname)\t%(objectname)", prefix],
        check=False,
    )
    if proc.returncode != 0:
        return {}
    refs: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if "\t" not in line:
            continue
        refname, oid = line.split("\t", 1)
        refs[refname.strip()] = oid.strip()
    return refs


def _score_attractor_text(
    drawer_tokens: set[str],
    drawer_anchors: set[int],
    drawer_tris: set[str] | frozenset[str],
    spec: AttractorSpec,
) -> float:
    q_text = f"{spec.title} {spec.query_text}".strip()
    q_tokens = set(_tokenize(q_text))
    q_translit = set(_tokenize(transliterate_kmu2010(q_text)))
    q_all = q_tokens | q_translit
    q_anchors = set(extract_concept_anchors(q_text))
    q_tris = _trigrams(f"{q_text} {transliterate_kmu2010(q_text)}")

    tok_overlap = (len(drawer_tokens & q_all) / len(q_all)) if q_all else 0.0
    anc_overlap = (len(drawer_anchors & q_anchors) / len(q_anchors)) if q_anchors else 0.0
    tri_overlap = _trigram_jaccard(q_tris, drawer_tris)
    return round(min(1.0, 0.50 * tok_overlap + 0.35 * anc_overlap + 0.15 * tri_overlap), 6)


def _load_existing_tips(cache_path: Path) -> tuple[dict[str, str], str, str]:
    conn = open_readonly_cache(cache_path)
    if conn is None:
        return {}, "", ""
    try:
        rows = conn.execute(
            "SELECT key, value FROM meta WHERE key LIKE 'last_indexed_tip:%'"
        ).fetchall()
        tips = {str(r["key"]): str(r["value"]) for r in rows}
        qvec_row = conn.execute("SELECT value FROM meta WHERE key = 'enable_qvec'").fetchone()
        qvec_flag = str(qvec_row["value"]) if qvec_row else ""
        ver_row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        ver_flag = str(ver_row["value"]) if ver_row else ""
        return tips, qvec_flag, ver_flag
    except sqlite3.Error:
        return {}, "", ""
    finally:
        conn.close()


def _collect_tree_entries(
    plumbing: GitPlumbing, wing_refs: dict[str, str]
) -> tuple[list[tuple[str, str, str, str]], list[str], list[str]]:
    drawer_entries: list[tuple[str, str, str, str]] = []
    index_blob_oids: list[str] = []
    drawer_blob_oids: list[str] = []
    for refname in sorted(wing_refs):
        commit_sha = wing_refs[refname]
        wing = refname.removeprefix("refs/wings/").removeprefix("federated/")
        ls_proc = plumbing.run_git(["ls-tree", "-r", "-z", commit_sha], check=False)
        if ls_proc.returncode != 0:
            continue
        for rec in ls_proc.stdout.split("\0"):
            if "\t" not in rec:
                continue
            meta_part, path_part = rec.split("\t", 1)
            meta_fields = meta_part.split()
            if len(meta_fields) < 3 or meta_fields[1] != "blob":
                continue
            blob_sha = meta_fields[2]
            if path_part == "INDEX.aaak":
                index_blob_oids.append(blob_sha)
            elif path_part.startswith("drawers/") and path_part.endswith(".md"):
                drawer_entries.append((wing, path_part, blob_sha, commit_sha))
                drawer_blob_oids.append(blob_sha)
    return drawer_entries, index_blob_oids, drawer_blob_oids


def _extract_aaak_cues(blobs: dict[str, bytes], index_blob_oids: list[str]) -> dict[str, str]:
    cues: dict[str, str] = {}
    for oid in index_blob_oids:
        raw = blobs.get(oid)
        if not raw:
            continue
        for line in raw.decode("utf-8", errors="replace").splitlines():
            parts = line.split("|", 4)
            if len(parts) >= 5 and parts[3] and parts[4]:
                cues[parts[3].strip()] = parts[4].strip()
    return cues


def _collect_commit_source_meta(
    plumbing: GitPlumbing, commit_shas: list[str]
) -> dict[str, tuple[str, str]]:
    unique_shas = sorted({s for s in commit_shas if s})
    if not unique_shas:
        return {}
    raw_commits = plumbing.cat_file_batch(unique_shas)
    out: dict[str, tuple[str, str]] = {}
    for csha, raw in raw_commits.items():
        text = raw.decode("utf-8", errors="replace")
        src_path = ""
        src_blob = ""
        for ln in text.splitlines():
            if ln.startswith("Source-Path:"):
                src_path = ln.split(":", 1)[1].strip()
            elif ln.startswith("Source-Blob-SHA:"):
                src_blob = ln.split(":", 1)[1].strip()
        if src_path or src_blob:
            out[csha] = (src_path, src_blob)
    return out


def _build_rows_from_entries(
    plumbing: GitPlumbing,
    drawer_entries: list[tuple[str, str, str, str]],
    aaak_by_blob: dict[str, str],
    blobs: dict[str, bytes],
    enable_qvec: bool,
    enable_dense: bool | None = None,
) -> tuple[list[dict[str, Any]], list[tuple[int, str, float, bytes | None]]]:
    _ = plumbing
    drawers_rows: list[dict[str, Any]] = []
    anchor_rows: list[tuple[int, str, float, bytes | None]] = []
    seen_paths: set[tuple[str, str]] = set()
    ordered = sorted(drawer_entries, key=lambda x: (x[0], x[1], x[2]))
    parsed_items: list[dict[str, Any]] = []
    texts_for_dense: list[str] = []
    for wing, rel_path, blob_sha, commit_sha in ordered:
        path_key = (wing, rel_path)
        if path_key in seen_paths:
            continue
        seen_paths.add(path_key)
        blob_text = blobs.get(blob_sha, b"").decode("utf-8", errors="replace")
        row: dict[str, Any] = _parse_drawer_blob(blob_text, rel_path, blob_sha, commit_sha, wing)
        if not row["aaak_cue"]:
            row["aaak_cue"] = aaak_by_blob.get(blob_sha, "")
        parsed_items.append(row)
        texts_for_dense.append(f"{row['wing']} {row['room']} {row['aaak_cue']} {row['content']}")

    should_dense = True if enable_dense is None else enable_dense
    dense_vecs = (
        _DENSE_ENCODER.encode_q8_batch(texts_for_dense)
        if (should_dense and texts_for_dense and _DENSE_ENCODER.available)
        else [None] * len(parsed_items)
    )
    for row, full_text, dq8 in zip(parsed_items, texts_for_dense, dense_vecs, strict=True):
        row["dense_q8"] = dq8
        drawers_rows.append(row)
        qvec = compute_simhash64(full_text) if enable_qvec else None
        anchors = extract_concept_anchors(full_text)
        if not anchors and qvec is not None:
            anchors = [0]
        anchor_rows.extend((aid, str(row["sha"]), 1.0, qvec) for aid in anchors)
    return drawers_rows, anchor_rows


def _collect_drawers_and_anchors(
    plumbing: GitPlumbing,
    wing_refs: dict[str, str],
    enable_qvec: bool,
    enable_dense: bool | None = None,
) -> tuple[list[dict[str, Any]], list[tuple[int, str, float, bytes | None]]]:
    drawer_entries, idx_oids, drawer_oids = _collect_tree_entries(plumbing, wing_refs)
    all_oids = sorted(set(idx_oids + drawer_oids))
    blobs = plumbing.cat_file_batch(all_oids) if all_oids else {}
    aaak_by_blob = _extract_aaak_cues(blobs, idx_oids)
    return _build_rows_from_entries(
        plumbing, drawer_entries, aaak_by_blob, blobs, enable_qvec, enable_dense=enable_dense
    )


def _decode_note_group(
    plumbing: GitPlumbing, ref_name: str, decoder: Any, *, with_oid: bool = False
) -> list[Any]:
    out: list[Any] = []
    for target_oid, line in plumbing.read_notes_lines(ref_name):
        try:
            out.append(decoder(line, note_sha=target_oid) if with_oid else decoder(line))
        except ValueError:
            continue
    return out


def _collect_all_notes(plumbing: GitPlumbing) -> dict[str, list[Any]]:
    return {
        "tunnels": _decode_note_group(plumbing, "refs/notes/tunnels", decode_tunnel_note),
        "fsrs": _decode_note_group(plumbing, "refs/notes/fsrs", decode_fsrs_note),
        "bitemp": _decode_note_group(
            plumbing, "refs/notes/bitemporal", decode_bitemporal_note, with_oid=True
        ),
        "epi": _decode_note_group(plumbing, "refs/notes/epigenetics", decode_epigenetic_note),
        "zeig": _decode_note_group(plumbing, "refs/notes/zeigarnik", decode_zeigarnik_note),
        "phero": _decode_note_group(plumbing, "refs/notes/pheromones", decode_pheromone_note),
        "wunder": _decode_note_group(plumbing, "refs/notes/wunderkammer", decode_wunderkammer_note),
    }


def _insert_drawer_and_anchor_rows(
    conn: sqlite3.Connection,
    drawers_rows: list[dict[str, Any]],
    anchor_rows: list[tuple[int, str, float, bytes | None]],
) -> None:
    if drawers_rows:
        conn.executemany(
            "INSERT OR REPLACE INTO drawers"
            "(sha, commit_sha, wing, hall, room, drawer_id, aaak_cue, content, "
            "created_at, source_path, source_blob_sha, dense_q8) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    d["sha"],
                    d["commit_sha"],
                    d["wing"],
                    d["hall"],
                    d["room"],
                    d["drawer_id"],
                    d["aaak_cue"],
                    d["content"],
                    d["created_at"],
                    d.get("source_path", ""),
                    d.get("source_blob_sha", ""),
                    d.get("dense_q8"),
                )
                for d in drawers_rows
            ],
        )
        conn.executemany(
            "INSERT INTO drawers_fts(sha, wing, hall, room, aaak_cue, content) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    d["sha"],
                    d["wing"],
                    d["hall"],
                    d["room"],
                    d["aaak_cue"],
                    f"{d['content']}\n"
                    f"{transliterate_kmu2010(d['aaak_cue'] + ' ' + d['content'])}".strip(),
                )
                for d in drawers_rows
            ],
        )
    if anchor_rows:
        conn.executemany(
            "INSERT OR REPLACE INTO concept_anchors(anchor_id, sha, weight, qvec) "
            "VALUES (?, ?, ?, ?)",
            anchor_rows,
        )


def _populate_sqlite_cache(
    conn: sqlite3.Connection,
    meta_items: list[tuple[str, str]],
    drawers_rows: list[dict[str, Any]],
    anchor_rows: list[tuple[int, str, float, bytes | None]],
    notes: dict[str, list[Any]],
    attractors: list[AttractorSpec],
) -> None:
    conn.executemany("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", sorted(meta_items))
    _insert_drawer_and_anchor_rows(conn, drawers_rows, anchor_rows)
    phero_map = {(s, d): tau for s, d, tau, _hits, _last in notes["phero"]}
    if notes["tunnels"]:
        conn.executemany(
            "INSERT INTO tunnel_edges"
            "(src_sha, dst_sha, hall, boundary_object, weight, direction, tier, pheromone) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    t.src_sha,
                    t.dst_sha,
                    t.hall.value,
                    t.boundary_object,
                    t.weight,
                    t.direction,
                    t.epistemic_tier.value,
                    phero_map.get((t.src_sha, t.dst_sha), t.pheromone),
                )
                for t in notes["tunnels"]
            ],
        )
    _insert_remaining_note_tables(conn, notes, attractors, drawers_rows)


def _insert_remaining_note_tables(
    conn: sqlite3.Connection,
    notes: dict[str, list[Any]],
    attractors: list[AttractorSpec],
    drawers_rows: list[dict[str, Any]],
) -> None:
    if notes["fsrs"]:
        conn.executemany(
            "INSERT OR REPLACE INTO fsrs_state"
            "(sha, difficulty, stability, reps, lapses, last_review, target_retention) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    f.sha,
                    f.difficulty,
                    f.stability,
                    f.reps,
                    f.lapses,
                    f.last_review,
                    f.target_retention,
                )
                for f in notes["fsrs"]
            ],
        )
    if notes["bitemp"]:
        conn.executemany(
            "INSERT INTO bitemporal_triples"
            "(note_sha, subject, predicate, obj, valid_from, valid_to, superseded_by, tx_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    b.note_sha,
                    b.subject,
                    b.predicate,
                    b.obj,
                    b.valid_from,
                    b.valid_to,
                    b.superseded_by,
                    b.tx_at,
                )
                for b in notes["bitemp"]
            ],
        )
    if notes["epi"]:
        conn.executemany(
            "INSERT OR REPLACE INTO epigenetic_marks(sha, state, slot_tag, weight, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            [(e.sha, e.state.value, e.slot_tag, e.weight, e.updated_at) for e in notes["epi"]],
        )
    if notes["zeig"]:
        conn.executemany(
            "INSERT OR REPLACE INTO zeigarnik_loops"
            "(sha, status, tension, schema_mismatch, updated_at) VALUES (?, ?, ?, ?, ?)",
            [
                (z.sha, z.status.value, z.tension, z.schema_mismatch, z.updated_at)
                for z in notes["zeig"]
            ],
        )
    if notes["phero"]:
        conn.executemany(
            "INSERT OR REPLACE INTO pheromone_weights(src_sha, dst_sha, tau, hits, last_hit) "
            "VALUES (?, ?, ?, ?, ?)",
            notes["phero"],
        )
    if notes["wunder"]:
        conn.executemany(
            "INSERT OR REPLACE INTO wunderkammer_anomalies"
            "(sha, paradigm, weight, status, domain, summary, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (w.sha, w.paradigm, w.weight, w.status, w.domain, w.summary, w.created_at)
                for w in notes["wunder"]
            ],
        )
    if attractors and drawers_rows:
        _insert_attractor_hits(conn, attractors, drawers_rows)


def _insert_attractor_hits(
    conn: sqlite3.Connection,
    attractors: list[AttractorSpec],
    drawers_rows: list[dict[str, Any]],
) -> None:
    ah_rows: list[tuple[str, str, float]] = []
    for d in drawers_rows:
        d_text = f"{d['aaak_cue']} {d['content']}"
        d_tok = set(_tokenize(d_text)) | set(_tokenize(transliterate_kmu2010(d_text)))
        d_anc = set(extract_concept_anchors(d_text))
        d_tri = _trigrams(f"{d_text} {transliterate_kmu2010(d_text)}")
        for spec in attractors:
            sc = _score_attractor_text(d_tok, d_anc, d_tri, spec)
            if sc > 0.0:
                ah_rows.append((d["sha"], spec.attractor_id, sc))
    if ah_rows:
        conn.executemany(
            "INSERT OR REPLACE INTO attractor_hits(drawer_sha, attractor_id, score) "
            "VALUES (?, ?, ?)",
            ah_rows,
        )


def _delete_drawers_by_shas(conn: sqlite3.Connection, shas: list[str]) -> None:
    if not shas:
        return
    shas_json = json.dumps(sorted(set(shas)))
    conn.execute("DELETE FROM drawers WHERE sha IN (SELECT value FROM json_each(?))", (shas_json,))
    conn.execute(
        "DELETE FROM drawers_fts WHERE sha IN (SELECT value FROM json_each(?))", (shas_json,)
    )
    conn.execute(
        "DELETE FROM concept_anchors WHERE sha IN (SELECT value FROM json_each(?))",
        (shas_json,),
    )


def _diff_wing_entries(
    plumbing: GitPlumbing,
    wing: str,
    old_tip: str,
    new_tip: str,
) -> tuple[list[str], list[tuple[str, str, str, str]], list[str]]:
    proc = plumbing.run_git(
        ["diff-tree", "-r", "-z", "--no-commit-id", old_tip, new_tip], check=False
    )
    if proc.returncode != 0:
        return [], [], []
    removed_shas: list[str] = []
    added_entries: list[tuple[str, str, str, str]] = []
    idx_oids: list[str] = []
    tokens = proc.stdout.split("\0")
    i = 0
    while i + 1 < len(tokens):
        meta_tok = tokens[i]
        path_tok = tokens[i + 1]
        i += 2
        if not meta_tok.startswith(":"):
            continue
        fields = meta_tok[1:].split()
        if len(fields) < 5:
            continue
        old_sha, new_sha, status = fields[2], fields[3], fields[4]
        if path_tok == "INDEX.aaak" and not status.startswith("D"):
            idx_oids.append(new_sha)
            continue
        if not (path_tok.startswith("drawers/") and path_tok.endswith(".md")):
            continue
        if status.startswith(("D", "M", "R")) and not old_sha.startswith("000000"):
            removed_shas.append(old_sha)
        if status.startswith(("A", "M", "C", "R")) and not new_sha.startswith("000000"):
            added_entries.append((wing, path_tok, new_sha, new_tip))
    return removed_shas, added_entries, idx_oids


def _refresh_note_tables(
    conn: sqlite3.Connection, plumbing: GitPlumbing, notes_changed: bool, attr_changed: bool
) -> None:
    if notes_changed:
        for delete_sql in (
            "DELETE FROM tunnel_edges",
            "DELETE FROM fsrs_state",
            "DELETE FROM bitemporal_triples",
            "DELETE FROM epigenetic_marks",
            "DELETE FROM zeigarnik_loops",
            "DELETE FROM pheromone_weights",
            "DELETE FROM wunderkammer_anomalies",
        ):
            conn.execute(delete_sql)
        notes = _collect_all_notes(plumbing)
        phero_map = {(s, d): tau for s, d, tau, _hits, _last in notes["phero"]}
        if notes["tunnels"]:
            conn.executemany(
                "INSERT INTO tunnel_edges"
                "(src_sha, dst_sha, hall, boundary_object, weight, direction, tier, pheromone) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        t.src_sha,
                        t.dst_sha,
                        t.hall.value,
                        t.boundary_object,
                        t.weight,
                        t.direction,
                        t.epistemic_tier.value,
                        phero_map.get((t.src_sha, t.dst_sha), t.pheromone),
                    )
                    for t in notes["tunnels"]
                ],
            )
        _insert_remaining_note_tables(conn, notes, [], [])
    if attr_changed:
        conn.execute("DELETE FROM attractor_hits")
        attractors = plumbing.list_attractors()[:12]
        if attractors:
            rows = conn.execute("SELECT sha, aaak_cue, content FROM drawers").fetchall()
            d_list = [
                {
                    "sha": str(r[0]),
                    "aaak_cue": str(r[1] or ""),
                    "content": str(r[2] or ""),
                }
                for r in rows
            ]
            _insert_attractor_hits(conn, attractors, d_list)
        payload = [
            {
                "attractor_id": a.attractor_id,
                "title": a.title,
                "query_text": a.query_text,
                "wing_hint": a.wing_hint,
                "priority": a.priority,
            }
            for a in attractors
        ]
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES ('attractors_json', ?)",
            (json.dumps(payload, sort_keys=True, ensure_ascii=False),),
        )


def _collect_incremental_deltas(
    plumbing: GitPlumbing,
    old_tips: dict[str, str],
    current_tips: dict[str, str],
) -> tuple[list[str], list[tuple[str, str, str, str]], list[str], list[str], bool, bool]:
    removed_shas: list[str] = []
    added_entries: list[tuple[str, str, str, str]] = []
    idx_oids: list[str] = []
    deleted_wings: list[str] = []
    notes_changed = False
    attr_changed = False
    for k in sorted(set(old_tips) | set(current_tips)):
        old_oid, new_oid = old_tips.get(k), current_tips.get(k)
        if old_oid == new_oid:
            continue
        ref = k.removeprefix("last_indexed_tip:")
        if ref.startswith("refs/notes/"):
            notes_changed = True
        elif ref.startswith("refs/attractors/"):
            attr_changed = True
        elif ref.startswith("refs/wings/"):
            wing = ref.removeprefix("refs/wings/").removeprefix("federated/")
            if new_oid is None:
                deleted_wings.append(wing)
            elif old_oid is None:
                entries, i_oids, _ = _collect_tree_entries(plumbing, {ref: new_oid})
                added_entries.extend(entries)
                idx_oids.extend(i_oids)
            else:
                rem, add, i_oids = _diff_wing_entries(plumbing, wing, old_oid, new_oid)
                removed_shas.extend(rem)
                added_entries.extend(add)
                idx_oids.extend(i_oids)
    return removed_shas, added_entries, idx_oids, deleted_wings, notes_changed, attr_changed


def _try_incremental_update(
    cache_path: Path,
    plumbing: GitPlumbing,
    wing_refs: dict[str, str],
    old_tips: dict[str, str],
    current_tips: dict[str, str],
    enable_qvec: bool,
    enable_dense: bool | None = None,
) -> dict[str, Any] | None:
    _ = wing_refs
    removed_shas, added_entries, idx_oids, deleted_wings, notes_changed, attr_changed = (
        _collect_incremental_deltas(plumbing, old_tips, current_tips)
    )

    new_blob_oids = sorted({e[2] for e in added_entries} | set(idx_oids))
    blobs = plumbing.cat_file_batch(new_blob_oids) if new_blob_oids else {}
    aaak_by_blob = _extract_aaak_cues(blobs, idx_oids)
    d_rows, a_rows = _build_rows_from_entries(
        plumbing, added_entries, aaak_by_blob, blobs, enable_qvec, enable_dense=enable_dense
    )

    conn = sqlite3.connect(str(cache_path), timeout=10.0)
    try:
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("BEGIN IMMEDIATE")
        for w in deleted_wings:
            w_shas = [
                str(r[0])
                for r in conn.execute("SELECT sha FROM drawers WHERE wing = ?", (w,)).fetchall()
            ]
            _delete_drawers_by_shas(conn, w_shas)
        _delete_drawers_by_shas(conn, removed_shas)
        _insert_drawer_and_anchor_rows(conn, d_rows, a_rows)
        for ref, new_oid in wing_refs.items():
            if old_tips.get(f"last_indexed_tip:{ref}") != new_oid:
                w_name = ref.removeprefix("refs/wings/").removeprefix("federated/")
                conn.execute("UPDATE drawers SET commit_sha = ? WHERE wing = ?", (new_oid, w_name))
        _refresh_note_tables(conn, plumbing, notes_changed, attr_changed)
        for k in set(old_tips) - set(current_tips):
            conn.execute("DELETE FROM meta WHERE key = ?", (k,))
        conn.executemany(
            "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
            sorted(current_tips.items()),
        )
        drawer_count_row = conn.execute("SELECT COUNT(*) FROM drawers").fetchone()
        drawer_count = int(drawer_count_row[0]) if drawer_count_row is not None else 0
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        return None
    finally:
        conn.close()

    return {
        "ok": True,
        "cache_path": str(cache_path),
        "rebuilt": True,
        "incremental": True,
        "delta_added": len(d_rows),
        "delta_removed": len(removed_shas),
        "drawer_count": drawer_count,
        "checksum": compute_cache_checksum(cache_path),
    }


def _preserve_kg_tables(old_cache_path: Path, new_conn: sqlite3.Connection) -> None:
    old_conn = open_readonly_cache(old_cache_path)
    if old_conn is None:
        return
    try:
        ent_rows = old_conn.execute(
            "SELECT id, name, type, properties, created_at FROM entities"
        ).fetchall()
        if ent_rows:
            new_conn.executemany(
                "INSERT OR REPLACE INTO entities(id, name, type, properties, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                [tuple(r) for r in ent_rows],
            )
        tr_rows = old_conn.execute(
            "SELECT id, subject, predicate, object, valid_from, valid_to, confidence, "
            "source_closet, source_file, source_drawer_id, adapter_name, extracted_at "
            "FROM triples"
        ).fetchall()
        if tr_rows:
            new_conn.executemany(
                "INSERT OR REPLACE INTO triples(id, subject, predicate, object, valid_from, "
                "valid_to, confidence, source_closet, source_file, source_drawer_id, "
                "adapter_name, extracted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [tuple(r) for r in tr_rows],
            )
    except sqlite3.Error:
        pass
    finally:
        old_conn.close()


def _list_cortex_refs(
    plumbing: GitPlumbing,
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    all_refs_res = plumbing.run_git(
        [
            "for-each-ref",
            "--format=%(refname)\t%(objectname)",
            "refs/wings/",
            "refs/notes/",
            "refs/attractors/",
        ],
        check=False,
    )
    wing_refs: dict[str, str] = {}
    note_refs: dict[str, str] = {}
    attractor_refs: dict[str, str] = {}
    if all_refs_res.returncode != 0:
        return wing_refs, note_refs, attractor_refs
    for line in all_refs_res.stdout.splitlines():
        if "\t" not in line:
            continue
        r_name, r_oid = (p.strip() for p in line.split("\t", 1))
        if not r_name or not r_oid:
            continue
        if r_name.startswith("refs/wings/"):
            wing_refs[r_name] = r_oid
        elif r_name.startswith("refs/notes/"):
            note_refs[r_name] = r_oid
        elif r_name.startswith("refs/attractors/"):
            attractor_refs[r_name] = r_oid
    return wing_refs, note_refs, attractor_refs


def rebuild_cache(
    plumbing: GitPlumbing,
    *,
    incremental: bool = True,
    bridge: RustBridge | None = None,
    enable_qvec: bool = False,
    enable_dense: bool | None = None,
) -> dict[str, Any]:
    """Deterministically build or incrementally update .git/info/cortex_cache.sqlite3."""
    using_rust = bool(bridge is not None and bridge.using_rust)
    cache_path = resolve_cache_path(plumbing.repo_path)
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    wing_refs, note_refs, attractor_refs = _list_cortex_refs(plumbing)
    current_tips = {
        f"last_indexed_tip:{ref}": oid
        for ref, oid in sorted({**wing_refs, **note_refs, **attractor_refs}.items())
    }

    if incremental and cache_path.is_file() and cache_path.stat().st_size > 0:
        old_tips, old_qvec, old_ver = _load_existing_tips(cache_path)
        if old_ver == _CACHE_SCHEMA_VERSION and old_qvec == ("1" if enable_qvec else "0"):
            if old_tips == current_tips:
                return {
                    "ok": True,
                    "cache_path": str(cache_path),
                    "rebuilt": False,
                    "incremental": True,
                    "using_rust": using_rust,
                    "drawer_count": _count_drawers_ro(cache_path),
                    "checksum": compute_cache_checksum(cache_path),
                }
            if old_tips:
                inc_res = _try_incremental_update(
                    cache_path,
                    plumbing,
                    wing_refs,
                    old_tips,
                    current_tips,
                    enable_qvec,
                    enable_dense=enable_dense,
                )
                if inc_res is not None:
                    inc_res["using_rust"] = using_rust
                    return inc_res

    drawers_rows, anchor_rows = _collect_drawers_and_anchors(
        plumbing, wing_refs, enable_qvec, enable_dense=enable_dense
    )
    notes = _collect_all_notes(plumbing)
    attractors = plumbing.list_attractors()[:12]
    attractors_payload = [
        {
            "attractor_id": a.attractor_id,
            "title": a.title,
            "query_text": a.query_text,
            "wing_hint": a.wing_hint,
            "priority": a.priority,
        }
        for a in attractors
    ]
    meta_items = list(current_tips.items()) + [
        ("schema_version", _CACHE_SCHEMA_VERSION),
        ("enable_qvec", "1" if enable_qvec else "0"),
        ("attractors_json", json.dumps(attractors_payload, sort_keys=True, ensure_ascii=False)),
    ]

    fd, tmp_name = tempfile.mkstemp(
        prefix=".cortex_cache_", suffix=".tmp", dir=str(cache_path.parent)
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        conn = sqlite3.connect(str(tmp_path), timeout=10.0)
        try:
            for ddl in _DDL_STATEMENTS:
                conn.execute(ddl)
            _populate_sqlite_cache(conn, meta_items, drawers_rows, anchor_rows, notes, attractors)
            if cache_path.is_file():
                _preserve_kg_tables(cache_path, conn)
            conn.commit()
        finally:
            conn.close()
        tmp_path.replace(cache_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    return {
        "ok": True,
        "cache_path": str(cache_path),
        "rebuilt": True,
        "incremental": incremental,
        "using_rust": using_rust,
        "drawer_count": len(drawers_rows),
        "tunnel_count": len(notes["tunnels"]),
        "anchor_count": len(anchor_rows),
        "checksum": compute_cache_checksum(cache_path),
    }


def _count_drawers_ro(cache_path: Path) -> int:
    conn = open_readonly_cache(cache_path)
    if conn is None:
        return 0
    try:
        row = conn.execute("SELECT COUNT(*) AS c FROM drawers").fetchone()
        return int(row["c"]) if row else 0
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def compute_cache_checksum(cache_path: Path) -> str:
    """Compute a deterministic SHA-256 checksum over the SQLite cache logical contents."""
    conn = open_readonly_cache(cache_path)
    if conn is None:
        return ""
    conn.row_factory = None
    hasher = hashlib.sha256()
    queries = (
        "SELECT key, value FROM meta ORDER BY key",
        "SELECT sha, commit_sha, wing, hall, room, drawer_id, aaak_cue, content, created_at "
        "FROM drawers ORDER BY sha",
        "SELECT anchor_id, sha, weight, hex(COALESCE(qvec, X'')) "
        "FROM concept_anchors ORDER BY anchor_id, sha",
        "SELECT src_sha, dst_sha, hall, boundary_object, weight, direction, tier, pheromone "
        "FROM tunnel_edges ORDER BY src_sha, dst_sha, hall, boundary_object",
        "SELECT sha, difficulty, stability, reps, lapses, last_review, target_retention "
        "FROM fsrs_state ORDER BY sha",
        "SELECT note_sha, subject, predicate, obj, valid_from, valid_to, superseded_by, tx_at "
        "FROM bitemporal_triples ORDER BY note_sha, subject, predicate, obj",
        "SELECT sha, state, slot_tag, weight, updated_at FROM epigenetic_marks ORDER BY sha",
        "SELECT sha, status, tension, schema_mismatch, updated_at "
        "FROM zeigarnik_loops ORDER BY sha",
        "SELECT src_sha, dst_sha, tau, hits, last_hit FROM pheromone_weights "
        "ORDER BY src_sha, dst_sha",
        "SELECT drawer_sha, attractor_id, score FROM attractor_hits "
        "ORDER BY drawer_sha, attractor_id",
        "SELECT sha, paradigm, weight, status, domain, summary, created_at "
        "FROM wunderkammer_anomalies ORDER BY sha",
    )
    try:
        for sql in queries:
            try:
                rows = conn.execute(sql).fetchall()
            except sqlite3.Error:
                continue
            hasher.update(sql.encode("utf-8"))
            if rows:
                hasher.update("\n".join(map(repr, rows)).encode("utf-8", errors="replace"))
        return hasher.hexdigest()
    finally:
        conn.close()


def _sae_text_vector(text: str) -> list[float]:
    vec = [0.0] * 16
    raw = text.encode("utf-8")
    if not raw:
        return vec
    for idx, b in enumerate(raw):
        vec[idx % 16] += ((b % 97) / 97.0) - 0.5
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _sae_profile_params(profile: SAEProfile) -> tuple[int, float, float, float]:
    if profile == SAEProfile.AGUDEZA:
        return 6, 1.25, 0.35, 0.40
    if profile == SAEProfile.VIA_NEGATIVA:
        return 5, 1.15, -0.10, 0.30
    return 7, 1.35, 0.45, 0.50


def _scale_local_sae_feature(j: int, val: float, profile: SAEProfile, strength: float) -> float:
    if profile == SAEProfile.AGUDEZA:
        return val * (1.0 + 0.5 * strength) if j % 3 == 0 else val
    if profile == SAEProfile.VIA_NEGATIVA:
        return val * max(0.0, 1.0 - 0.8 * strength) if j % 2 == 1 else val
    if j >= 16:
        return val * (1.0 + 0.6 * strength)
    return val * max(0.1, 1.0 - 0.4 * strength) if j < 8 else val


def _steered_vec_local(text: str, profile: SAEProfile) -> list[float]:
    """Deterministic pure-Python mirror of sae_steering.rs for sub-ms query loops."""
    base = _sae_text_vector(text)
    inv_sqrt16 = 0.25
    k, strength, _, _ = _sae_profile_params(profile)
    latent: list[float] = []
    for j in range(32):
        val = max(
            0.0,
            sum(
                base[i] * math.cos((j + 1) * (i + 1) * 0.61803398875) * inv_sqrt16
                for i in range(16)
            ),
        )
        latent.append(_scale_local_sae_feature(j, val, profile, strength))
    top_k_idx = sorted(range(32), key=lambda idx: latent[idx], reverse=True)[:k]
    steered = [0.0] * 16
    for j in top_k_idx:
        val = latent[j]
        for i in range(16):
            steered[i] += val * math.cos((j + 1) * (i + 1) * 0.61803398875) * inv_sqrt16
    return steered


def _ppr_edge_weight(
    row: sqlite3.Row,
    drawer_wings: dict[str, str],
    sae_profile: SAEProfile | None,
    q_steered: list[float] | None,
    gamma_cross: float,
    lam: float,
) -> float:
    w0 = max(0.01, float(row["weight"] or 0.5)) * max(0.05, float(row["pheromone"] or 1.0))
    if str(row["tier"] or "verified") == "inferred":
        w0 *= 0.70
    if sae_profile is not None and q_steered is not None:
        e_vec = _steered_vec_local(str(row["boundary_object"] or ""), sae_profile)
        cos_val = _cosine(q_steered, e_vec)
        src, dst = str(row["src_sha"]), str(row["dst_sha"])
        cross = 1.0 if drawer_wings.get(src, "") != drawer_wings.get(dst, "") else 0.0
        w0 *= max(0.1, min(3.0, 1.0 + lam * cos_val + gamma_cross * cross))
    return w0


def _build_ppr_frontier(
    rows: list[sqlite3.Row],
    frontier: dict[str, float],
    drawer_wings: dict[str, str],
    sae_profile: SAEProfile | None,
    q_steered: list[float] | None,
    gamma_cross: float,
    lam: float,
) -> tuple[list[tuple[str, str, float]], dict[str, float]]:
    out_sums: dict[str, float] = {}
    edges: list[tuple[str, str, float]] = []
    for r in rows:
        if str(r["tier"] or "verified") == "tombstone":
            continue
        src, dst = str(r["src_sha"]), str(r["dst_sha"])
        w0 = _ppr_edge_weight(r, drawer_wings, sae_profile, q_steered, gamma_cross, lam)
        if src in frontier:
            edges.append((src, dst, w0))
            out_sums[src] = out_sums.get(src, 0.0) + w0
        if str(r["direction"] or "bi") == "bi" and dst in frontier:
            edges.append((dst, src, w0))
            out_sums[dst] = out_sums.get(dst, 0.0) + w0
    return edges, out_sums


def _advance_ppr_frontier(
    edges: list[tuple[str, str, float]],
    out_sums: dict[str, float],
    scores: dict[str, float],
    alpha: float,
    prev_frontier: dict[str, float],
) -> dict[str, float]:
    next_frontier: dict[str, float] = {}
    for u, v, w in edges:
        denom = out_sums.get(u, 1.0) or 1.0
        delta = alpha * prev_frontier[u] * (w / denom)
        next_frontier[v] = next_frontier.get(v, 0.0) + delta
        scores[v] = scores.get(v, 0.0) + delta
    return next_frontier


def _run_2hop_ppr(
    conn: sqlite3.Connection,
    seeds: dict[str, float],
    *,
    hops: int,
    drawer_wings: dict[str, str],
    sae_profile: SAEProfile | None,
    q_steered: list[float] | None,
) -> dict[str, float]:
    if not seeds or hops <= 0:
        return {}
    if conn.execute("SELECT 1 FROM tunnel_edges LIMIT 1").fetchone() is None:
        return dict(seeds)
    alpha = 0.85
    scores = dict(seeds)
    _, _, gamma_cross, lam = (
        _sae_profile_params(sae_profile) if sae_profile is not None else (6, 1.0, 0.0, 0.0)
    )
    frontier = dict(seeds)
    for _ in range(hops):
        if not frontier:
            break
        frontier_json = json.dumps(list(frontier.keys()))
        rows = conn.execute(
            "SELECT src_sha, dst_sha, boundary_object, weight, direction, tier, pheromone "
            "FROM tunnel_edges "
            "WHERE src_sha IN (SELECT value FROM json_each(?)) "
            "OR (direction = 'bi' AND dst_sha IN (SELECT value FROM json_each(?)))",
            (frontier_json, frontier_json),
        ).fetchall()
        edges, out_sums = _build_ppr_frontier(
            rows, frontier, drawer_wings, sae_profile, q_steered, gamma_cross, lam
        )
        frontier = _advance_ppr_frontier(edges, out_sums, scores, alpha, frontier)
    return scores


def _strip_stopwords(tokens: list[str]) -> list[str]:
    filtered = [t for t in tokens if t not in _STOPWORDS and len(t) > 1]
    return filtered or tokens


def _query_fts_rows(
    conn: sqlite3.Connection,
    raw_q_tokens: list[str],
    all_q_tokens: list[str],
    wing: str | None,
    hall_val: str | None,
    cand_cap: int,
) -> dict[str, float]:
    unfiltered = wing is None and hall_val is None
    sql = (
        "SELECT sha, -bm25(drawers_fts) AS rank_score "
        "FROM drawers_fts WHERE drawers_fts MATCH ? ORDER BY rank_score DESC LIMIT ?"
        if unfiltered
        else "SELECT drawers_fts.sha AS sha, -bm25(drawers_fts) AS rank_score "
        "FROM drawers_fts JOIN drawers d ON d.sha = drawers_fts.sha "
        "WHERE drawers_fts MATCH ? AND (? IS NULL OR d.wing = ?) "
        "AND (? IS NULL OR d.hall = ?) ORDER BY rank_score DESC LIMIT ?"
    )
    scores: dict[str, float] = {}
    clean_raw = _strip_stopwords(raw_q_tokens)
    clean_all = _strip_stopwords(all_q_tokens)
    if len(clean_raw) >= 2:
        and_expr = " ".join(f'"{t}"' for t in clean_raw[:12])
        params: tuple[Any, ...] = (
            (and_expr, cand_cap)
            if unfiltered
            else (and_expr, wing, wing, hall_val, hall_val, cand_cap)
        )
        try:
            for r in conn.execute(sql, params).fetchall():
                scores[str(r["sha"])] = max(0.0, float(r["rank_score"] or 0.0))
        except sqlite3.Error:
            pass
    if len(scores) < cand_cap and clean_all:
        or_expr = " OR ".join(f'"{t}"' for t in clean_all[:16])
        params = (
            (or_expr, cand_cap)
            if unfiltered
            else (or_expr, wing, wing, hall_val, hall_val, cand_cap)
        )
        try:
            for r in conn.execute(sql, params).fetchall():
                sha = str(r["sha"])
                val = max(0.0, float(r["rank_score"] or 0.0))
                if val > scores.get(sha, 0.0):
                    scores[sha] = val
        except sqlite3.Error:
            pass
    return scores


_DENSE_MAT_CACHE: dict[
    tuple[str, int, int, str | None, str | None], tuple[list[str], int, bytes, Any]
] = {}


def _load_dense_matrix(
    conn: sqlite3.Connection,
    wing: str | None,
    hall_val: str | None,
    *,
    need_f32: bool = True,
) -> tuple[list[str], int, bytes, Any] | None:
    rows = conn.execute(
        "SELECT sha, dense_q8 FROM drawers "
        "WHERE dense_q8 IS NOT NULL AND (? IS NULL OR wing = ?) AND (? IS NULL OR hall = ?)",
        (wing, wing, hall_val, hall_val),
    ).fetchall()
    if not rows:
        return None
    dim = len(bytes(rows[0]["dense_q8"]))
    if dim <= 0:
        return None
    valid_shas: list[str] = []
    valid_bufs: list[bytes] = []
    for r in rows:
        blob = bytes(r["dense_q8"])
        if len(blob) == dim:
            valid_shas.append(str(r["sha"]))
            valid_bufs.append(blob)
    if not valid_bufs:
        return None
    flat_i8 = b"".join(valid_bufs)
    mat_f32: Any = None
    if need_f32:
        np = _DENSE_ENCODER._np
        mat_f32 = (
            np.frombuffer(flat_i8, dtype=np.int8).reshape(len(valid_bufs), dim).astype(np.float32)
            / 127.0
        )
    return valid_shas, dim, flat_i8, mat_f32


def _score_dense_with_rust(
    bridge: RustBridge,
    arena_key: str,
    q8_bytes: bytes,
    loaded: tuple[list[str], int, bytes, Any] | None,
    conn: sqlite3.Connection,
    wing: str | None,
    hall_val: str | None,
    cache_key: tuple[str, int, int, str | None, str | None] | None,
    top_n: int,
) -> dict[str, float] | None:
    res = bridge.q8_dot_topn(arena_key, q8_bytes, top_n=top_n, min_score=0.18)
    if not res.get("ok"):
        if loaded is None:
            loaded = _load_dense_matrix(conn, wing, hall_val, need_f32=False)
            if loaded is None:
                return {}
            if cache_key is not None:
                if len(_DENSE_MAT_CACHE) >= 8:
                    _DENSE_MAT_CACHE.clear()
                _DENSE_MAT_CACHE[cache_key] = loaded
        valid_shas, dim, flat_i8, _ = loaded
        load_res = bridge.q8_load_arena(arena_key, valid_shas, flat_i8, dim)
        if not load_res.get("ok"):
            return None
        res = bridge.q8_dot_topn(arena_key, q8_bytes, top_n=top_n, min_score=0.18)
        if not res.get("ok"):
            return None
    return {str(r["sha"]): float(r["score"]) for r in (res.get("results") or [])}


def _make_dense_cache_key(
    cache_path: Path | None, wing: str | None, hall_val: str | None
) -> tuple[str, int, int, str | None, str | None] | None:
    if cache_path is None:
        return None
    try:
        st = cache_path.stat()
        return (str(cache_path), st.st_mtime_ns, st.st_size, wing, hall_val)
    except OSError:
        return None


def _query_dense_rows(
    conn: sqlite3.Connection,
    query: str,
    wing: str | None,
    hall_val: str | None,
    top_k: int,
    cache_path: Path | None = None,
    bridge: RustBridge | None = None,
) -> dict[str, float]:
    if not _DENSE_ENCODER.available or not query.strip():
        return {}
    top_n = max(top_k * 3, 20)
    cache_key = _make_dense_cache_key(cache_path, wing, hall_val)
    cached_entry = _DENSE_MAT_CACHE.get(cache_key) if cache_key is not None else None

    if bridge is not None and bridge.using_rust and cache_key is not None:
        q8_bytes = _DENSE_ENCODER.encode_query_q8(query)
        if q8_bytes is not None:
            arena_key = f"{cache_key[0]}:{cache_key[1]}:{cache_key[2]}:{wing}:{hall_val}"
            rust_scores = _score_dense_with_rust(
                bridge, arena_key, q8_bytes, cached_entry, conn, wing, hall_val, cache_key, top_n
            )
            if rust_scores is not None:
                return rust_scores

    if cached_entry is not None and cached_entry[3] is not None:
        return _DENSE_ENCODER.score_cached_matrix(
            query, cached_entry[0], cached_entry[3], top_n=top_n, min_score=0.18
        )
    loaded = _load_dense_matrix(conn, wing, hall_val, need_f32=True)
    if loaded is None:
        return {}
    if cache_key is not None:
        if len(_DENSE_MAT_CACHE) >= 8:
            _DENSE_MAT_CACHE.clear()
        _DENSE_MAT_CACHE[cache_key] = loaded
    return _DENSE_ENCODER.score_cached_matrix(
        query, loaded[0], loaded[3], top_n=top_n, min_score=0.18
    )


def _query_anchor_rows(
    conn: sqlite3.Connection,
    q_anchors: list[int],
    wing: str | None,
    hall_val: str | None,
    anchor_cap: int,
) -> tuple[dict[str, set[int]], dict[str, bytes]]:
    anchor_hits: dict[str, set[int]] = {}
    qvec_map: dict[str, bytes] = {}
    if not q_anchors:
        return anchor_hits, qvec_map
    if wing is None and hall_val is None:
        if len(q_anchors) == 1:
            a_rows = conn.execute(
                "SELECT sha, CAST(anchor_id AS TEXT) AS aids, qvec "
                "FROM concept_anchors WHERE anchor_id = ? LIMIT ?",
                (q_anchors[0], anchor_cap),
            ).fetchall()
        else:
            a_rows = conn.execute(
                "SELECT sha, GROUP_CONCAT(anchor_id) AS aids, MAX(qvec) AS qvec "
                "FROM concept_anchors "
                "WHERE anchor_id IN (SELECT value FROM json_each(?)) "
                "GROUP BY sha ORDER BY COUNT(*) DESC, sha ASC LIMIT ?",
                (json.dumps(q_anchors), anchor_cap),
            ).fetchall()
    else:
        a_rows = conn.execute(
            "SELECT ca.sha AS sha, GROUP_CONCAT(ca.anchor_id) AS aids, MAX(ca.qvec) AS qvec "
            "FROM concept_anchors ca JOIN drawers d ON d.sha = ca.sha "
            "WHERE ca.anchor_id IN (SELECT value FROM json_each(?)) "
            "AND (? IS NULL OR d.wing = ?) AND (? IS NULL OR d.hall = ?) "
            "GROUP BY ca.sha ORDER BY COUNT(*) DESC, ca.sha ASC LIMIT ?",
            (json.dumps(q_anchors), wing, wing, hall_val, hall_val, anchor_cap),
        ).fetchall()
    for r in a_rows:
        sha = str(r["sha"])
        anchor_hits[sha] = {int(tok) for tok in str(r["aids"] or "").split(",") if tok}
        if r["qvec"] is not None and sha not in qvec_map:
            qvec_map[sha] = bytes(r["qvec"])
    return anchor_hits, qvec_map


def _fetch_bm25_and_anchor_hits(
    conn: sqlite3.Connection,
    raw_q_tokens: list[str],
    all_q_tokens: list[str],
    q_anchors: list[int],
    wing: str | None,
    hall_val: str | None,
    top_k: int,
) -> tuple[dict[str, float], dict[str, set[int]], dict[str, bytes]]:
    cand_cap = max(top_k * 3, 18)
    bm25_scores = _query_fts_rows(conn, raw_q_tokens, all_q_tokens, wing, hall_val, cand_cap)
    anchor_cap = max(top_k * 3, 16) if len(bm25_scores) >= top_k else cand_cap
    anchor_hits, qvec_map = _query_anchor_rows(conn, q_anchors, wing, hall_val, anchor_cap)
    return bm25_scores, anchor_hits, qvec_map


def _fetch_walk_candidates(
    conn: sqlite3.Connection,
    query: str,
    raw_q_tokens: list[str],
    all_q_tokens: list[str],
    q_anchors: list[int],
    wing: str | None,
    hall_val: str | None,
    seed_sha: str | None,
    top_k: int,
    cache_path: Path | None = None,
    bridge: RustBridge | None = None,
) -> tuple[dict[str, float], dict[str, float], dict[str, set[int]], dict[str, bytes], set[str]]:
    bm25_scores, anchor_hits, qvec_map = _fetch_bm25_and_anchor_hits(
        conn, raw_q_tokens, all_q_tokens, q_anchors, wing, hall_val, top_k
    )
    dense_scores = _query_dense_rows(
        conn, query, wing, hall_val, top_k, cache_path=cache_path, bridge=bridge
    )
    candidate_shas: set[str] = set(bm25_scores) | set(anchor_hits) | set(dense_scores)
    if seed_sha:
        candidate_shas.add(seed_sha)
    return bm25_scores, dense_scores, anchor_hits, qvec_map, candidate_shas


def _fetch_candidate_metadata(
    conn: sqlite3.Connection, cand_json: str, now: datetime, include_historical: bool
) -> tuple[
    dict[str, sqlite3.Row],
    dict[str, tuple[str, float]],
    dict[str, tuple[str, float]],
    dict[str, tuple[float, str]],
    set[str],
]:
    joined_rows = conn.execute(
        "SELECT d.sha, d.wing, d.hall, d.room, d.drawer_id, d.aaak_cue, d.content, "
        "d.created_at, d.source_path, d.source_blob_sha, "
        "e.state AS epi_state, e.weight AS epi_weight, "
        "z.status AS zeig_status, z.tension AS zeig_tension, "
        "f.stability AS fsrs_stability, f.last_review AS fsrs_last_review "
        "FROM drawers d "
        "LEFT JOIN epigenetic_marks e ON e.sha = d.sha "
        "LEFT JOIN zeigarnik_loops z ON z.sha = d.sha "
        "LEFT JOIN fsrs_state f ON f.sha = d.sha "
        "WHERE d.sha IN (SELECT value FROM json_each(?))",
        (cand_json,),
    ).fetchall()
    drawer_map: dict[str, sqlite3.Row] = {}
    epi_map: dict[str, tuple[str, float]] = {}
    zeig_map: dict[str, tuple[str, float]] = {}
    fsrs_map: dict[str, tuple[float, str]] = {}
    for r in joined_rows:
        sha = str(r["sha"])
        drawer_map[sha] = r
        if r["epi_state"] is not None:
            epi_map[sha] = (str(r["epi_state"]), float(r["epi_weight"] or 1.0))
        if r["zeig_status"] is not None:
            zeig_map[sha] = (str(r["zeig_status"]), float(r["zeig_tension"] or 0.0))
        if r["fsrs_stability"] is not None:
            fsrs_map[sha] = (float(r["fsrs_stability"] or 1.0), str(r["fsrs_last_review"] or ""))

    superseded_shas: set[str] = set()
    if (
        not include_historical
        and conn.execute("SELECT 1 FROM bitemporal_triples LIMIT 1").fetchone() is not None
    ):
        bt_rows = conn.execute(
            "SELECT subject, valid_to, superseded_by FROM bitemporal_triples "
            "WHERE subject IN (SELECT value FROM json_each(?))",
            (cand_json,),
        ).fetchall()
        for r in bt_rows:
            sup = str(r["superseded_by"] or "").strip()
            v_to = str(r["valid_to"] or "").strip()
            if sup and sup.lower() != "null":
                superseded_shas.add(str(r["subject"]))
            elif v_to and v_to.lower() != "null":
                dt_to = _parse_iso_dt(v_to)
                if dt_to is not None and dt_to < now:
                    superseded_shas.add(str(r["subject"]))
    return drawer_map, epi_map, zeig_map, fsrs_map, superseded_shas


def _compute_fsrs_urgency(fsrs_entry: tuple[float, str] | None, now: datetime) -> float:
    if fsrs_entry is None:
        return 0.0
    stab, last_rev = fsrs_entry
    dt_rev = _parse_iso_dt(last_rev)
    elapsed = max(0.0, (now - dt_rev).total_seconds() / 86400.0) if dt_rev else 1.0
    ret = fsrs_retrievability(elapsed, stab)
    if 0.70 <= ret <= 0.90:
        return 0.15
    return 0.08 if ret < 0.70 else 0.0


_WORD_NUMBERS: dict[str, int] = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "couple": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
}
_REL_AGO_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|a|an|couple)"
    r"(?:\s+of)?\s+(day|days|week|weeks|month|months|year|years)\s+ago\b",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_REL_BEFORE_AFTER_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+"
    r"(day|days|week|weeks|month|months|year|years)\s+(before|after)\s+(20\d{2}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)


def _unit_days(unit: str) -> float:
    u = unit.lower().rstrip("s")
    if u == "day":
        return 1.0
    if u == "week":
        return 7.0
    if u == "month":
        return 30.0
    return 365.0


def _parse_num_word(tok: str) -> int:
    low = tok.lower()
    if low.isdigit():
        return int(low)
    return _WORD_NUMBERS.get(low, 1)


def _parse_temporal_target(query: str, ref_dt: datetime) -> tuple[datetime | None, float]:
    low = query.lower()
    m_ba = _REL_BEFORE_AFTER_RE.search(query)
    if m_ba:
        n = _parse_num_word(m_ba.group(1))
        days = n * _unit_days(m_ba.group(2))
        anchor = _parse_iso_dt(m_ba.group(4))
        if anchor is not None:
            sign = -1.0 if m_ba.group(3).lower() == "before" else 1.0
            return anchor + timedelta(days=sign * days), max(3.0, 0.35 * days)
    m_ago = _REL_AGO_RE.search(query)
    if m_ago:
        n = _parse_num_word(m_ago.group(1))
        days = n * _unit_days(m_ago.group(2))
        return ref_dt - timedelta(days=days), max(3.0, 0.35 * days)
    if "yesterday" in low:
        return ref_dt - timedelta(days=1), 2.0
    if "last week" in low:
        return ref_dt - timedelta(days=7), 7.0
    if "last month" in low:
        return ref_dt - timedelta(days=30), 15.0
    if "last year" in low:
        return ref_dt - timedelta(days=365), 45.0
    m_iso = _ISO_DATE_RE.search(query)
    if m_iso:
        dt = _parse_iso_dt(m_iso.group(1))
        if dt is not None:
            return dt, 7.0
    return None, 0.0


def _extract_doc_dates(row: sqlite3.Row) -> list[datetime]:
    dates: list[datetime] = []
    created = str(row["created_at"] or "")
    if created:
        dt = _parse_iso_dt(created)
        if dt is not None:
            dates.append(dt)
    content = str(row["content"] or "")
    for m in _ISO_DATE_RE.finditer(content):
        dt = _parse_iso_dt(m.group(1))
        if dt is not None:
            dates.append(dt)
    return dates


def _temporal_proximity(row: sqlite3.Row, target_dt: datetime | None, tol_days: float) -> float:
    if target_dt is None or tol_days <= 0.0:
        return 0.0
    doc_dates = _extract_doc_dates(row)
    if not doc_dates:
        return 0.0
    min_days = min(abs((d - target_dt).total_seconds()) / 86400.0 for d in doc_dates)
    return math.exp(-min_days / tol_days)


def _rank_map(scores: dict[str, float]) -> dict[str, int]:
    ordered = sorted(
        ((sha, sc) for sha, sc in scores.items() if sc > 0.0),
        key=lambda kv: (-kv[1], kv[0]),
    )
    return {sha: idx + 1 for idx, (sha, _) in enumerate(ordered)}


def _check_head_blob_shas(repo_path: Path, paths: list[str]) -> dict[str, str]:
    unique_paths = sorted({p for p in paths if p})
    if not unique_paths:
        return {}
    plumbing = GitPlumbing(repo_path)
    proc = plumbing.run_git(["ls-tree", "-z", "HEAD", "--", *unique_paths], check=False)
    if proc.returncode != 0:
        return {}
    out: dict[str, str] = {}
    for rec in proc.stdout.split("\0"):
        if "\t" not in rec:
            continue
        meta_part, p_part = rec.split("\t", 1)
        fields = meta_part.split()
        if len(fields) >= 3 and fields[1] == "blob":
            out[p_part] = fields[2]
    return out


@functools.lru_cache(maxsize=8192)
def _cached_drawer_trigrams(
    sha: str, d_wing: str, d_room: str, aaak: str, body: str
) -> frozenset[str]:
    _ = sha
    combined_text = f"{d_wing} {d_room} {aaak} {body}"
    if combined_text.isascii() and "'" not in combined_text:
        return _trigrams(combined_text)
    return _trigrams(f"{combined_text} {transliterate_kmu2010(combined_text)}")


def _score_search_hit(
    sha: str,
    row: sqlite3.Row,
    ctx: dict[str, Any],
) -> SearchHit | None:
    d_wing, d_hall, d_room = str(row["wing"]), str(row["hall"]), str(row["room"])
    if (ctx["wing"] is not None and d_wing != ctx["wing"]) or (
        ctx["hall_val"] is not None and d_hall != ctx["hall_val"]
    ):
        return None
    if sha in ctx["superseded_shas"]:
        return None
    epi_state, epi_weight = ctx["epi_map"].get(sha, ("", 1.0))
    if epi_state == "methylated":
        return None
    body, aaak = str(row["content"] or ""), str(row["aaak_cue"] or "")
    d_tris = _cached_drawer_trigrams(sha, d_wing, d_room, aaak, body)
    bm25_norm = ctx["bm25_scores"].get(sha, 0.0) / ctx["max_bm25"]
    dense_sim = ctx["dense_scores"].get(sha, 0.0)
    tri_score = _trigram_jaccard(ctx["q_tris"], d_tris)
    q_anc = ctx["q_anchor_set"]
    anc_overlap = (len(ctx["anchor_hits"].get(sha, set())) / len(q_anc)) if q_anc else 0.0
    if anc_overlap == 0.0 and sha in ctx["qvec_map"]:
        anc_overlap = max(
            anc_overlap, 0.35 * _simhash_similarity(ctx["q_simhash"], ctx["qvec_map"][sha])
        )
    ppr_norm = ctx["ppr_scores"].get(sha, 0.0) / ctx["max_ppr"]
    fsrs_urgency = _compute_fsrs_urgency(ctx["fsrs_map"].get(sha), ctx["now"])
    temp_sim = ctx["temp_scores"].get(sha, 0.0)

    rrf = sum(
        w * (1.0 / (_RRF_K + rk))
        for r_map, w in ctx["rrf_channels"]
        if (rk := r_map.get(sha)) is not None
    )
    rrf_norm = rrf * _RRF_K

    tri_weight = 0.12 if ctx["dense_scores"] else 0.32
    ppr_weight = (
        0.85
        if (ctx.get("has_genuine_ppr") and ppr_norm > 0.0 and bm25_norm == 0.0 and dense_sim == 0.0)
        else 0.28
    )
    linear = (
        0.42 * bm25_norm
        + 0.30 * dense_sim
        + tri_weight * tri_score
        + 0.22 * anc_overlap
        + ppr_weight * ppr_norm
        + 0.35 * temp_sim
        + fsrs_urgency
    )
    total = 0.55 * linear + 0.45 * rrf_norm
    if ctx.get("has_temporal_target"):
        total *= 0.45 + 0.95 * temp_sim
    if epi_state == "acetylated":
        total *= 1.0 + 0.25 * min(2.0, max(0.0, epi_weight))
    elif epi_state == "poised":
        total *= 1.0 + 0.08 * min(2.0, max(0.0, epi_weight))
    z_status, z_tension = ctx["zeig_map"].get(sha, ("", 0.0))
    if z_status == "open":
        total += 0.04 * min(1.0, max(0.0, z_tension))

    src_path = str(row["source_path"] or "")
    src_blob = str(row["source_blob_sha"] or "")
    is_stale = False
    if src_path and src_blob:
        is_stale = ctx["head_blobs"].get(src_path, "") != src_blob

    return SearchHit(
        sha=sha,
        wing=d_wing,
        room=d_room,
        hall=d_hall,
        score=round(total, 6),
        bm25=round(bm25_norm, 6),
        trigram=round(tri_score, 6),
        anchor_overlap=round(anc_overlap, 6),
        ppr_score=round(ppr_norm, 6),
        fsrs_urgency=round(fsrs_urgency, 6),
        snippet=body.replace("\n", " ").strip()[:240],
        verbatim_loaded=False,
        stale=is_stale,
    )


def _run_ppr_with_bridge(
    conn: sqlite3.Connection,
    ppr_seeds: dict[str, float],
    *,
    hops: int,
    drawer_wings: dict[str, str],
    sae_profile: SAEProfile | None,
    q_steered: list[float] | None,
    bridge: RustBridge | None,
) -> dict[str, float]:
    if not ppr_seeds or hops <= 0:
        return {}
    if bridge is not None and bridge.using_rust and sae_profile is None:
        edge_rows = conn.execute(
            "SELECT src_sha, dst_sha, weight, direction, tier, pheromone FROM tunnel_edges"
        ).fetchall()
        if not edge_rows:
            return dict(ppr_seeds)
        edges_payload: list[dict[str, Any]] = []
        for r in edge_rows:
            if str(r["tier"] or "verified") == "tombstone":
                continue
            w = max(0.01, float(r["weight"] or 0.5)) * max(0.05, float(r["pheromone"] or 1.0))
            if str(r["tier"] or "verified") == "inferred":
                w *= 0.70
            src, dst = str(r["src_sha"]), str(r["dst_sha"])
            edges_payload.append({"src": src, "dst": dst, "weight": w, "pheromone": 1.0})
            if str(r["direction"] or "bi") == "bi":
                edges_payload.append({"src": dst, "dst": src, "weight": w, "pheromone": 1.0})
        resp = bridge.ppr_walk(ppr_seeds, edges_payload, damping=0.85, iterations=max(2, hops * 2))
        raw_scores = resp.get("scores") if resp.get("ok") else None
        if isinstance(raw_scores, dict):
            return {str(k): float(v) for k, v in raw_scores.items() if float(v) > 0.0}
    return _run_2hop_ppr(
        conn,
        ppr_seeds,
        hops=hops,
        drawer_wings=drawer_wings,
        sae_profile=sae_profile,
        q_steered=q_steered,
    )


def _hydrate_candidate_anchors(
    conn: sqlite3.Connection,
    cand_json: str,
    q_anchors: list[int],
    anchor_hits: dict[str, set[int]],
) -> None:
    if not q_anchors:
        return
    a_cand_rows = conn.execute(
        "SELECT sha, anchor_id FROM concept_anchors "
        "WHERE sha IN (SELECT value FROM json_each(?)) "
        "AND anchor_id IN (SELECT value FROM json_each(?))",
        (cand_json, json.dumps(q_anchors)),
    ).fetchall()
    for r in a_cand_rows:
        anchor_hits.setdefault(str(r["sha"]), set()).add(int(r["anchor_id"]))


_DEFAULT_BRIDGE: RustBridge | None = None


def _get_default_bridge() -> RustBridge:
    global _DEFAULT_BRIDGE
    if _DEFAULT_BRIDGE is None:
        _DEFAULT_BRIDGE = RustBridge()
    return _DEFAULT_BRIDGE


def _build_ppr_seeds(
    seed_sha: str | None,
    bm25_scores: dict[str, float],
    dense_scores: dict[str, float],
    anchor_hits: dict[str, set[int]],
    q_anchors: list[int],
) -> dict[str, float]:
    if seed_sha:
        return {seed_sha: 1.0}
    max_bm = max(bm25_scores.values(), default=0.0) or 1.0
    max_anc = len(q_anchors) or 1
    scored: list[tuple[str, float]] = []
    for sha in set(bm25_scores) | set(anchor_hits) | set(dense_scores):
        s_bm = bm25_scores.get(sha, 0.0) / max_bm
        s_de = dense_scores.get(sha, 0.0)
        s_an = len(anchor_hits.get(sha, ())) / max_anc if q_anchors else 0.0
        strength = (0.55 * s_bm + 0.30 * s_de + 0.15 * s_an) if bm25_scores else max(s_de, s_an)
        if strength > 0.0:
            scored.append((sha, strength))
    if not scored:
        return {}
    scored.sort(key=lambda kv: (-kv[1], kv[0]))
    top_strength = scored[0][1]
    return {
        sha: strength * strength for sha, strength in scored[:5] if strength >= 0.60 * top_strength
    }


def _compute_ppr_scores(
    conn: sqlite3.Connection,
    ppr_seeds: dict[str, float],
    *,
    hops: int,
    has_tunnels: bool,
    sae_profile: SAEProfile | None,
    query: str,
    bridge: RustBridge,
) -> dict[str, float]:
    if not has_tunnels:
        return {}
    drawer_wings = (
        {
            str(r["sha"]): str(r["wing"])
            for r in conn.execute("SELECT sha, wing FROM drawers").fetchall()
        }
        if sae_profile is not None
        else {}
    )
    q_steered = _steered_vec_local(query, sae_profile) if sae_profile is not None else None
    raw_ppr = _run_ppr_with_bridge(
        conn,
        ppr_seeds,
        hops=hops,
        drawer_wings=drawer_wings,
        sae_profile=sae_profile,
        q_steered=q_steered,
        bridge=bridge,
    )
    return {
        sha: sc for sha, sc in raw_ppr.items() if sc > 0.0 and (hops < 2 or sha not in ppr_seeds)
    }


def _expand_qvec_candidates(
    conn: sqlite3.Connection,
    wing: str | None,
    hall_val: str | None,
    top_k: int,
    qvec_map: dict[str, bytes],
    candidate_shas: set[str],
) -> None:
    qv_rows = conn.execute(
        "SELECT ca.sha AS sha, MAX(ca.qvec) AS qvec "
        "FROM concept_anchors ca JOIN drawers d ON d.sha = ca.sha "
        "WHERE ca.qvec IS NOT NULL "
        "AND (? IS NULL OR d.wing = ?) "
        "AND (? IS NULL OR d.hall = ?) "
        "GROUP BY ca.sha LIMIT ?",
        (wing, wing, hall_val, hall_val, max(top_k * 20, 200)),
    ).fetchall()
    for r in qv_rows:
        if r["qvec"] is not None:
            sha = str(r["sha"])
            qvec_map[sha] = bytes(r["qvec"])
            candidate_shas.add(sha)


def _prepare_query_lexical(query: str) -> tuple[list[str], list[str], str]:
    raw_q_tokens = _tokenize(query)
    if query.isascii() and "'" not in query:
        return raw_q_tokens, raw_q_tokens, query
    q_translit = transliterate_kmu2010(query)
    all_q_tokens = list(dict.fromkeys(raw_q_tokens + _tokenize(q_translit)))
    return raw_q_tokens, all_q_tokens, f"{query} {q_translit}"


def _self_heal_corrupt_cache(repo_path: Path, cache_path: Path, bridge: RustBridge | None) -> bool:
    """Delete a corrupted ephemeral SQLite cache and rebuild from Git plumbing truth."""
    _evict_borrowed_cache(cache_path)
    for sidecar in (
        cache_path,
        Path(f"{cache_path}-wal"),
        Path(f"{cache_path}-shm"),
    ):
        with contextlib.suppress(OSError):
            sidecar.unlink(missing_ok=True)
    if not ((repo_path / ".git").exists() or (repo_path / "HEAD").is_file()):
        return False
    plumbing = GitPlumbing(repo_path, use_reftable=False)
    try:
        rebuild_cache(plumbing, incremental=False, bridge=bridge, enable_qvec=False)
        return cache_path.is_file() and cache_path.stat().st_size > 0
    except Exception:
        return False
    finally:
        plumbing.close()


def query_hybrid_walk(
    repo_path: Path,
    query: str,
    *,
    seed_sha: str | None = None,
    wing: str | None = None,
    hall: HallType | None = None,
    hops: int = 2,
    top_k: int = 10,
    include_historical: bool = False,
    sae_profile: SAEProfile | None = None,
    bridge: RustBridge | None = None,
    as_of: str | None = None,
    question_date: str | None = None,
    self_heal: bool = False,
    _retried_heal: bool = False,
) -> list[SearchHit]:
    """Read-only (?mode=ro) hybrid BM25 + Dense + KMU-2010 + anchors + RRF + 2-hop PPR walk."""
    cache_path = resolve_cache_path(repo_path)
    conn = _borrow_readonly_cache(cache_path)
    if conn is None:
        if (
            self_heal
            and not _retried_heal
            and cache_path.is_file()
            and cache_path.stat().st_size > 0
            and _self_heal_corrupt_cache(repo_path, cache_path, bridge)
        ):
            return query_hybrid_walk(
                repo_path,
                query,
                seed_sha=seed_sha,
                wing=wing,
                hall=hall,
                hops=hops,
                top_k=top_k,
                include_historical=include_historical,
                sae_profile=sae_profile,
                bridge=bridge,
                as_of=as_of,
                question_date=question_date,
                self_heal=False,
                _retried_heal=True,
            )
        return []
    try:
        now = (_parse_iso_dt(as_of) if as_of else None) or datetime.now(UTC)
        ref_dt = (_parse_iso_dt(question_date) if question_date else None) or now
        target_dt, tol_days = _parse_temporal_target(query, ref_dt)

        raw_q_tokens, all_q_tokens, q_combined = _prepare_query_lexical(query)
        q_anchors = extract_concept_anchors(query)
        hall_val = hall.value if hall is not None else None
        active_bridge = bridge if bridge is not None else _get_default_bridge()
        bm25_scores, dense_scores, anchor_hits, qvec_map, candidate_shas = _fetch_walk_candidates(
            conn,
            query,
            raw_q_tokens,
            all_q_tokens,
            q_anchors,
            wing,
            hall_val,
            seed_sha,
            top_k,
            cache_path=cache_path,
            bridge=active_bridge,
        )

        ppr_seeds = _build_ppr_seeds(seed_sha, bm25_scores, dense_scores, anchor_hits, q_anchors)
        max_seed_strength = max(ppr_seeds.values(), default=0.0)
        has_multi_match = (
            bool(seed_sha)
            or bool(dense_scores)
            or (len(all_q_tokens) >= 2 and bool(bm25_scores))
            or (len(q_anchors) >= 2 and bool(anchor_hits))
        )

        has_tunnels = conn.execute("SELECT 1 FROM tunnel_edges LIMIT 1").fetchone() is not None
        ppr_scores = _compute_ppr_scores(
            conn,
            ppr_seeds,
            hops=hops,
            has_tunnels=has_tunnels,
            sae_profile=sae_profile,
            query=query,
            bridge=active_bridge,
        )
        has_genuine_ppr = (
            bool(ppr_scores)
            and has_tunnels
            and hops >= 2
            and max_seed_strength >= 0.45
            and has_multi_match
        )
        # Inject PPR scores BEFORE candidate pruning so 2-hop targets are never drowned out
        if ppr_scores:
            top_ppr = sorted(ppr_scores.items(), key=lambda kv: (-kv[1], kv[0]))[
                : max(top_k * 10, 120)
            ]
            candidate_shas.update(sha for sha, _ in top_ppr)

        if len(candidate_shas) < top_k or (not dense_scores and len(bm25_scores) < top_k * 2):
            _expand_qvec_candidates(conn, wing, hall_val, top_k, qvec_map, candidate_shas)

        if not candidate_shas:
            d_rows = conn.execute(
                "SELECT sha FROM drawers "
                "WHERE (? IS NULL OR wing = ?) AND (? IS NULL OR hall = ?) LIMIT ?",
                (wing, wing, hall_val, hall_val, max(top_k * 4, 32)),
            ).fetchall()
            candidate_shas = {str(r["sha"]) for r in d_rows}

        if not candidate_shas:
            return []

        cand_list = sorted(candidate_shas)
        cand_json = json.dumps(cand_list)
        _hydrate_candidate_anchors(conn, cand_json, q_anchors, anchor_hits)
        drawer_map, epi_map, zeig_map, fsrs_map, superseded_shas = _fetch_candidate_metadata(
            conn, cand_json, now, include_historical
        )

        temp_scores = (
            {sha: _temporal_proximity(row, target_dt, tol_days) for sha, row in drawer_map.items()}
            if target_dt is not None
            else {}
        )
        anc_scores = (
            {sha: len(aids) / len(q_anchors) for sha, aids in anchor_hits.items()}
            if q_anchors
            else {}
        )
        has_temporal_target = target_dt is not None
        rrf_channels: list[tuple[dict[str, int], float]] = [
            (_rank_map(bm25_scores), 1.30),
            (_rank_map(dense_scores), 1.15),
            (_rank_map(anc_scores), 0.90),
            (_rank_map(ppr_scores), 3.60 if has_genuine_ppr else 1.30),
            (_rank_map(temp_scores), 2.20 if has_temporal_target else 1.20),
        ]

        src_paths = [
            str(r["source_path"])
            for r in drawer_map.values()
            if r["source_path"] and r["source_blob_sha"]
        ]
        head_blobs = _check_head_blob_shas(repo_path, src_paths) if src_paths else {}

        ctx: dict[str, Any] = {
            "wing": wing,
            "hall_val": hall_val,
            "superseded_shas": superseded_shas,
            "epi_map": epi_map,
            "zeig_map": zeig_map,
            "fsrs_map": fsrs_map,
            "bm25_scores": bm25_scores,
            "max_bm25": max(bm25_scores.values(), default=1.0) or 1.0,
            "dense_scores": dense_scores,
            "ppr_scores": ppr_scores,
            "max_ppr": max(ppr_scores.values(), default=1.0) or 1.0,
            "has_genuine_ppr": has_genuine_ppr,
            "temp_scores": temp_scores,
            "has_temporal_target": has_temporal_target,
            "rrf_channels": rrf_channels,
            "head_blobs": head_blobs,
            "q_tris": _trigrams(q_combined),
            "q_anchor_set": set(q_anchors),
            "anchor_hits": anchor_hits,
            "q_simhash": compute_simhash64(q_combined) if qvec_map else b"\x00" * 8,
            "qvec_map": qvec_map,
            "now": now,
        }
        hits = [
            hit
            for sha, row in drawer_map.items()
            if (hit := _score_search_hit(sha, row, ctx)) is not None
        ]
        hits.sort(key=lambda h: (-h.score, h.sha))
        return hits[:top_k]
    except sqlite3.DatabaseError:
        _evict_borrowed_cache(cache_path)
        if (
            self_heal
            and not _retried_heal
            and _self_heal_corrupt_cache(repo_path, cache_path, bridge)
        ):
            return query_hybrid_walk(
                repo_path,
                query,
                seed_sha=seed_sha,
                wing=wing,
                hall=hall,
                hops=hops,
                top_k=top_k,
                include_historical=include_historical,
                sae_profile=sae_profile,
                bridge=bridge,
                as_of=as_of,
                question_date=question_date,
                self_heal=False,
                _retried_heal=True,
            )
        return []
    except sqlite3.Error:
        _evict_borrowed_cache(cache_path)
        return []


def score_attractors_fast(
    repo_path: Path,
    drawer_text: str,
    drawer_sha: str,
    *,
    top_k: int = 3,
) -> list[tuple[str, float]]:
    """Score <=12 pinned Feynman problem attractors against drawer_text in <1.5ms."""
    _ = drawer_sha
    attractors: list[AttractorSpec] = []
    conn = open_readonly_cache(resolve_cache_path(repo_path))
    if conn is not None:
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'attractors_json'").fetchone()
            if row and row["value"]:
                raw_list = json.loads(str(row["value"]))
                attractors.extend(
                    AttractorSpec(
                        attractor_id=str(item["attractor_id"]),
                        title=str(item["title"]),
                        query_text=str(item["query_text"]),
                        wing_hint=str(item.get("wing_hint", "")),
                        priority=int(item.get("priority", 1)),
                    )
                    for item in raw_list[:12]
                )
        except (sqlite3.Error, json.JSONDecodeError, KeyError, TypeError):
            attractors = []
        finally:
            conn.close()

    if not attractors:
        attractors = GitPlumbing(repo_path).list_attractors()[:12]
    if not attractors:
        return []

    d_tok = set(_tokenize(drawer_text)) | set(_tokenize(transliterate_kmu2010(drawer_text)))
    d_anc = set(extract_concept_anchors(drawer_text))
    d_tri = _trigrams(f"{drawer_text} {transliterate_kmu2010(drawer_text)}")

    scored: list[tuple[str, float]] = []
    for spec in attractors[:12]:
        sc = _score_attractor_text(d_tok, d_anc, d_tri, spec)
        if sc > 0.0:
            scored.append((spec.attractor_id, sc))
    scored.sort(key=lambda pair: (-pair[1], pair[0]))
    return scored[:top_k]


def fsrs_retrievability(elapsed_days: float, stability: float) -> float:
    """Compute FSRS retrievability R(t, S) = (1 + 19/81 * t/S)^(-0.5)."""
    if stability <= 0.0:
        return 0.0
    if elapsed_days <= 0.0:
        return 1.0
    r = math.pow(1.0 + (19.0 / 81.0) * (elapsed_days / stability), -0.5)
    return max(0.0, min(1.0, r))


def fsrs_next_interval(stability: float, target_retention: float = 0.90) -> float:
    """Compute FSRS next review interval I(S, R_t) in days."""
    s = max(0.01, stability)
    r_t = max(0.01, min(0.999, target_retention))
    return (81.0 / 19.0) * s * (math.pow(r_t, -2.0) - 1.0)


def zpd_review_queue(
    repo_path: Path,
    *,
    low_r: float = 0.70,
    high_r: float = 0.90,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Return FSRS review candidates falling in Vygotsky's ZPD band [low_r, high_r]."""
    conn = open_readonly_cache(resolve_cache_path(repo_path))
    if conn is None:
        return []
    try:
        rows = conn.execute(
            "SELECT f.sha, f.difficulty, f.stability, f.reps, f.lapses, "
            "f.last_review, f.target_retention, "
            "d.wing, d.room, d.aaak_cue, COALESCE(e.state, '') AS epi_state "
            "FROM fsrs_state f "
            "LEFT JOIN drawers d ON d.sha = f.sha "
            "LEFT JOIN epigenetic_marks e ON e.sha = f.sha"
        ).fetchall()
        now = datetime.now(UTC)
        zpd_mid = (low_r + high_r) / 2.0
        queue: list[dict[str, Any]] = []
        for r in rows:
            if str(r["epi_state"]) == "methylated":
                continue
            stab = float(r["stability"] or 1.0)
            last_rev = str(r["last_review"] or "")
            dt_rev = _parse_iso_dt(last_rev)
            elapsed = max(0.0, (now - dt_rev).total_seconds() / 86400.0) if dt_rev else stab
            ret = fsrs_retrievability(elapsed, stab)
            if low_r <= ret <= high_r:
                target_r = float(r["target_retention"] or 0.90)
                queue.append(
                    {
                        "sha": str(r["sha"]),
                        "wing": str(r["wing"] or ""),
                        "room": str(r["room"] or ""),
                        "aaak_cue": str(r["aaak_cue"] or ""),
                        "retrievability": round(ret, 6),
                        "stability": stab,
                        "difficulty": float(r["difficulty"] or 5.0),
                        "reps": int(r["reps"] or 0),
                        "lapses": int(r["lapses"] or 0),
                        "next_interval_days": round(fsrs_next_interval(stab, target_r), 4),
                        "_zpd_dist": abs(ret - zpd_mid),
                    }
                )
        queue.sort(
            key=lambda item: (
                float(item["_zpd_dist"]),
                float(item["retrievability"]),
                str(item["sha"]),
            )
        )
        for item in queue:
            item.pop("_zpd_dist", None)
        return queue[:limit]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Bitemporal Entity Knowledge Graph (MemPalaceKGAdapter parity)
# ---------------------------------------------------------------------------


def _kg_repo_path(repo_or_plumbing: Path | str | GitPlumbing) -> Path:
    if isinstance(repo_or_plumbing, GitPlumbing):
        return repo_or_plumbing.repo_path
    return Path(repo_or_plumbing)


def _open_rw_kg(repo_or_plumbing: Path | str | GitPlumbing) -> sqlite3.Connection:
    cache_path = resolve_cache_path(_kg_repo_path(repo_or_plumbing))
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(cache_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    for ddl in _DDL_STATEMENTS:
        conn.execute(ddl)
    return conn


def _entity_slug(name: str) -> str:
    clean = re.sub(r"[^a-z0-9_]+", "_", name.strip().lower()).strip("_")
    return clean or hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]


def add_entity(
    repo_path: Path | str | GitPlumbing,
    name: str,
    *,
    entity_type: str = "entity",
    properties: dict[str, Any] | None = None,
    entity_id: str | None = None,
    created_at: str = "",
) -> dict[str, Any]:
    """Upsert an entity into the bitemporal KG entities table."""
    eid = entity_id or _entity_slug(name)
    ts = created_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    props_json = json.dumps(properties or {}, sort_keys=True, ensure_ascii=False)
    conn = _open_rw_kg(repo_path)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO entities(id, name, type, properties, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (eid, name.strip(), entity_type.strip() or "entity", props_json, ts),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "id": eid,
        "name": name.strip(),
        "type": entity_type.strip() or "entity",
        "properties": properties or {},
        "created_at": ts,
    }


def add_triple(
    repo_path: Path | str | GitPlumbing,
    subject: str,
    predicate: str,
    obj: str,
    *,
    valid_from: str | None = None,
    valid_to: str | None = None,
    confidence: float = 1.0,
    source_closet: str = "",
    source_file: str = "",
    source_drawer_id: str = "",
    adapter_name: str = "git-cortex",
    triple_id: str | None = None,
    extracted_at: str = "",
) -> dict[str, Any]:
    """Insert a bitemporal triple and ensure subject/object entities exist."""
    subj_name = subject.strip()
    pred_name = predicate.strip()
    obj_name = obj.strip()
    vf = valid_from if valid_from is not None else datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    ts = extracted_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    tid = (
        triple_id
        or hashlib.sha256(f"{subj_name}|{pred_name}|{obj_name}|{vf}".encode()).hexdigest()[:16]
    )
    subj_id = _entity_slug(subj_name)
    obj_id = _entity_slug(obj_name)

    conn = _open_rw_kg(repo_path)
    try:
        conn.execute(
            "INSERT OR IGNORE INTO entities(id, name, type, properties, created_at) "
            "VALUES (?, ?, 'entity', '{}', ?)",
            (subj_id, subj_name, ts),
        )
        conn.execute(
            "INSERT OR IGNORE INTO entities(id, name, type, properties, created_at) "
            "VALUES (?, ?, 'entity', '{}', ?)",
            (obj_id, obj_name, ts),
        )
        conn.execute(
            "INSERT OR REPLACE INTO triples"
            "(id, subject, predicate, object, valid_from, valid_to, confidence, "
            "source_closet, source_file, source_drawer_id, adapter_name, extracted_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                tid,
                subj_name,
                pred_name,
                obj_name,
                vf,
                valid_to,
                float(confidence),
                source_closet,
                source_file,
                source_drawer_id,
                adapter_name,
                ts,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "id": tid,
        "subject": subj_name,
        "predicate": pred_name,
        "object": obj_name,
        "valid_from": vf,
        "valid_to": valid_to,
        "confidence": float(confidence),
        "source_closet": source_closet,
        "source_file": source_file,
        "source_drawer_id": source_drawer_id,
        "adapter_name": adapter_name,
        "extracted_at": ts,
    }


def _row_to_triple_dict(r: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "subject": str(r["subject"]),
        "predicate": str(r["predicate"]),
        "object": str(r["object"]),
        "valid_from": r["valid_from"],
        "valid_to": r["valid_to"],
        "confidence": float(r["confidence"]),
        "source_closet": str(r["source_closet"] or ""),
        "source_file": str(r["source_file"] or ""),
        "source_drawer_id": str(r["source_drawer_id"] or ""),
        "adapter_name": str(r["adapter_name"] or ""),
        "extracted_at": str(r["extracted_at"] or ""),
    }


_SQL_KG_QUERY_ENTITY = (
    "SELECT id, subject, predicate, object, valid_from, valid_to, confidence, "
    "source_closet, source_file, source_drawer_id, adapter_name, extracted_at "
    "FROM triples WHERE ("
    "  (? = 'out' AND LOWER(subject) = LOWER(?)) OR "
    "  (? = 'in' AND LOWER(object) = LOWER(?)) OR "
    "  (? NOT IN ('out', 'in') AND (LOWER(subject) = LOWER(?) OR LOWER(object) = LOWER(?)))"
    ") AND (? IS NULL OR LOWER(predicate) = LOWER(?)) "
    "AND ("
    "  (? IS NOT NULL AND (valid_from IS NULL OR valid_from = '' OR valid_from <= ?) "
    "   AND (valid_to IS NULL OR valid_to = '' OR valid_to > ?)) OR "
    "  (? IS NULL AND (? = 1 OR valid_to IS NULL OR valid_to = ''))"
    ") ORDER BY COALESCE(valid_from, extracted_at, '') ASC, id ASC"
)

_SQL_KG_TIMELINE = (
    "SELECT id, subject, predicate, object, valid_from, valid_to, confidence, "
    "source_closet, source_file, source_drawer_id, adapter_name, extracted_at "
    "FROM triples "
    "WHERE (? IS NULL OR LOWER(subject) = LOWER(?) OR LOWER(object) = LOWER(?)) "
    "AND (? IS NULL OR LOWER(predicate) = LOWER(?)) "
    "ORDER BY COALESCE(valid_from, extracted_at, '') ASC, id ASC LIMIT ?"
)


def query_entity(
    repo_path: Path | str | GitPlumbing,
    entity_name: str,
    *,
    as_of: str | None = None,
    predicate: str | None = None,
    direction: str = "both",
    include_invalidated: bool = False,
) -> list[dict[str, Any]]:
    """Query bitemporal KG triples for an entity with optional point-in-time as_of filter."""
    conn = open_readonly_cache(resolve_cache_path(_kg_repo_path(repo_path)))
    if conn is None:
        return []
    try:
        key = entity_name.strip()
        pred = predicate.strip() if predicate is not None else None
        inc_flag = 1 if include_invalidated else 0
        as_of_from = (
            f"{as_of}T23:59:59Z"
            if (as_of is not None and len(as_of) == 10 and as_of[4] == "-" and as_of[7] == "-")
            else as_of
        )
        params: tuple[Any, ...] = (
            direction,
            key,
            direction,
            key,
            direction,
            key,
            key,
            pred,
            pred,
            as_of,
            as_of_from,
            as_of,
            as_of,
            inc_flag,
        )
        rows = conn.execute(_SQL_KG_QUERY_ENTITY, params).fetchall()
        return [_row_to_triple_dict(r) for r in rows]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def timeline(
    repo_path: Path | str | GitPlumbing,
    entity_name: str | None = None,
    *,
    predicate: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return chronological bitemporal triples, optionally filtered by entity or predicate."""
    conn = open_readonly_cache(resolve_cache_path(_kg_repo_path(repo_path)))
    if conn is None:
        return []
    try:
        key = entity_name.strip() if entity_name is not None else None
        pred = predicate.strip() if predicate is not None else None
        rows = conn.execute(
            _SQL_KG_TIMELINE,
            (key, key, key, pred, pred, max(1, limit)),
        ).fetchall()
        return [_row_to_triple_dict(r) for r in rows]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def invalidate_triple(
    repo_path: Path | str | GitPlumbing,
    subject: str,
    predicate: str,
    obj: str,
    *,
    valid_to: str | None = None,
    triple_id: str | None = None,
) -> int:
    """Close validity window (set valid_to) on matching active bitemporal triples."""
    end_ts = valid_to or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = _open_rw_kg(repo_path)
    try:
        if triple_id is not None:
            cur = conn.execute(
                "UPDATE triples SET valid_to = ? "
                "WHERE id = ? AND (valid_to IS NULL OR valid_to = '')",
                (end_ts, triple_id),
            )
        else:
            cur = conn.execute(
                "UPDATE triples SET valid_to = ? "
                "WHERE LOWER(subject) = LOWER(?) AND LOWER(predicate) = LOWER(?) "
                "AND LOWER(object) = LOWER(?) AND (valid_to IS NULL OR valid_to = '')",
                (end_ts, subject.strip(), predicate.strip(), obj.strip()),
            )
        conn.commit()
        return int(cur.rowcount)
    finally:
        conn.close()


invalidate = invalidate_triple
