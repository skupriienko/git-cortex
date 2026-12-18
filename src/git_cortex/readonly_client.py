"""Read-only (`?mode=ro`) SQLite sidecar client for hot-path memory and KG queries."""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path
from typing import Any

from git_cortex.cache import open_readonly_cache, query_hybrid_walk, resolve_cache_path
from git_cortex.models import HallType

_SQL_CHECK_TABLES = "SELECT name FROM sqlite_master WHERE type = 'table';"
_SQL_COUNT_DRAWERS = "SELECT COUNT(*) FROM drawers;"
_SQL_COUNT_TUNNELS = "SELECT COUNT(*) FROM tunnel_edges;"
_SQL_COUNT_ENTITIES = "SELECT COUNT(*) FROM entities;"
_SQL_COUNT_TRIPLES = "SELECT COUNT(*) FROM triples;"
_SQL_SELECT_TRIPLES = (
    "SELECT t.id, COALESCE(es.name, t.subject), t.predicate, COALESCE(eo.name, t.object), "
    "t.valid_from, t.valid_to, t.confidence, t.source_closet, t.source_file "
    "FROM triples AS t "
    "LEFT JOIN entities AS es ON es.id = t.subject "
    "LEFT JOIN entities AS eo ON eo.id = t.object "
    "ORDER BY t.confidence DESC, t.id ASC LIMIT ?;"
)


class ReadOnlyMemoryClient:
    """Non-mutating ``?mode=ro`` client for git-cortex SQLite sidecars."""

    def __init__(self, repo_or_hub: Path | str, *, db_path: Path | str | None = None) -> None:
        self._root = Path(repo_or_hub).expanduser().resolve()
        self._explicit_db = Path(db_path).expanduser().resolve() if db_path is not None else None

    @property
    def db_path(self) -> Path:
        if self._explicit_db is not None:
            return self._explicit_db
        return resolve_cache_path(self._root)

    def _open_ro(self) -> sqlite3.Connection | None:
        path = self.db_path
        if not path.is_file() or path.stat().st_size <= 0:
            return None
        return open_readonly_cache(path)

    def status(self) -> dict[str, Any]:
        """Return read-only sidecar availability and row counts."""
        path = self.db_path
        if not path.is_file() or path.stat().st_size <= 0:
            return {
                "available": False,
                "db_path": str(path),
                "drawers": 0,
                "tunnels": 0,
                "triples": 0,
            }
        conn = self._open_ro()
        if conn is None:
            return {
                "available": False,
                "db_path": str(path),
                "drawers": 0,
                "tunnels": 0,
                "triples": 0,
            }
        with contextlib.closing(conn):
            tables = {str(r[0]) for r in conn.execute(_SQL_CHECK_TABLES).fetchall()}
            drawers = (
                int(conn.execute(_SQL_COUNT_DRAWERS).fetchone()[0]) if "drawers" in tables else 0
            )
            tunnels = (
                int(conn.execute(_SQL_COUNT_TUNNELS).fetchone()[0])
                if "tunnel_edges" in tables
                else 0
            )
            entities = (
                int(conn.execute(_SQL_COUNT_ENTITIES).fetchone()[0]) if "entities" in tables else 0
            )
            triples = (
                int(conn.execute(_SQL_COUNT_TRIPLES).fetchone()[0]) if "triples" in tables else 0
            )
        return {
            "available": True,
            "db_path": str(path),
            "drawers": drawers,
            "tunnels": tunnels,
            "entities": entities,
            "triples": triples,
        }

    def search(
        self,
        query: str,
        *,
        wing: str | None = None,
        hall: HallType | None = None,
        top_k: int = 10,
    ) -> list[dict[str, Any]]:
        """Run hybrid FTS5 + PPR walk recall in read-only mode."""
        hits = query_hybrid_walk(self._root, query, wing=wing, hall=hall, top_k=top_k)
        return [
            {
                "sha": h.sha,
                "wing": h.wing,
                "hall": h.hall,
                "room": h.room,
                "score": h.score,
                "snippet": h.snippet,
            }
            for h in hits
        ]

    def list_triples(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """List bitemporal knowledge-graph triples from the read-only sidecar."""
        conn = self._open_ro()
        if conn is None:
            return []
        with contextlib.closing(conn):
            tables = {str(r[0]) for r in conn.execute(_SQL_CHECK_TABLES).fetchall()}
            if "triples" not in tables:
                return []
            rows = conn.execute(_SQL_SELECT_TRIPLES, (limit,)).fetchall()
        return [
            {
                "id": r[0],
                "subject": r[1],
                "predicate": r[2],
                "object": r[3],
                "valid_from": r[4],
                "valid_to": r[5],
                "confidence": r[6],
                "source_closet": r[7],
                "source_file": r[8],
            }
            for r in rows
        ]
