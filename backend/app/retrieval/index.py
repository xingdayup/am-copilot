"""Cached in-memory DenseIndex loader backed by SQLite segment embeddings."""
import json
from typing import Optional, Tuple

import numpy as np

from app.database import get_conn, get_db_path, get_index_meta
from app.retrieval.dense import DenseIndex

_CACHE_KEY: Optional[Tuple[str, int, int, int, str, str]] = None
_CACHED_DENSE: Optional[DenseIndex] = None


def reset_dense_index_cache() -> None:
    global _CACHE_KEY, _CACHED_DENSE
    _CACHE_KEY = None
    _CACHED_DENSE = None


async def load_dense_index() -> DenseIndex:
    """Build or reuse the in-memory DenseIndex from SQLite, auto-invalidating on writes."""
    global _CACHE_KEY, _CACHED_DENSE

    with get_conn() as conn:
        meta = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(MAX(id), 0) AS max_id, "
            "SUM(CASE WHEN embedding IS NOT NULL AND embedding != '' THEN 1 ELSE 0 END) AS emb_cnt "
            "FROM segments"
        ).fetchone()
        index_meta = get_index_meta(conn)
        stored_model = index_meta.get("embedding_model", "").strip()
        stored_updated = index_meta.get("embedding_updated_at", "")
        key = (get_db_path(), meta["cnt"], meta["max_id"], int(meta["emb_cnt"] or 0), stored_model, stored_updated)
        if _CACHED_DENSE is not None and _CACHE_KEY == key:
            return _CACHED_DENSE

        rows = conn.execute(
            "SELECT id, embedding FROM segments WHERE embedding IS NOT NULL AND embedding != '' ORDER BY id"
        ).fetchall()

    dense_ids = []
    embeddings = []
    expected_dim = 0
    for r in rows:
        try:
            vec = json.loads(r["embedding"])
        except Exception:
            continue
        if not isinstance(vec, list) or not vec:
            continue
        if not expected_dim:
            expected_dim = len(vec)
        if len(vec) != expected_dim:
            continue
        dense_ids.append(r["id"])
        embeddings.append(vec)

    dense = (
        DenseIndex(dense_ids, np.array(embeddings), model=stored_model, enforce_model=True)
        if embeddings
        else DenseIndex([], np.zeros((0, 0)), model=stored_model, enforce_model=True)
    )
    _CACHED_DENSE = dense
    _CACHE_KEY = key
    return dense
