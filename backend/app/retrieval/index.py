import json
from collections import Counter
from typing import List, Optional, Set, Tuple

import numpy as np

from app.database import get_conn, get_db_path, get_index_meta
from app.retrieval.bm25 import BM25Index
from app.retrieval.dense import DenseIndex


_CACHE_KEY: Optional[Tuple[str, int, int, int, str, str]] = None
_CACHED_INDEX: Optional["HybridIndex"] = None


def reset_hybrid_index_cache() -> None:
    global _CACHE_KEY, _CACHED_INDEX
    _CACHE_KEY = None
    _CACHED_INDEX = None


class HybridIndex:
    def __init__(self, bm25: BM25Index, dense: DenseIndex, segment_ids: List[int]):
        self.bm25 = bm25
        self.dense = dense
        self.segment_ids = segment_ids
        self.last_degraded = False

    async def search(
        self,
        query: str,
        k: int = 20,
        allowed_ids: Optional[Set[int]] = None,
    ) -> List[int]:
        if not self.segment_ids:
            return []
        pool_k = len(self.segment_ids) if allowed_ids else 50
        bm25_doc_indices = self.bm25.search(query, k=min(pool_k, len(self.segment_ids)))

        dense_segment_ids: List[int] = []
        self.last_degraded = False
        try:
            dense_segment_ids = await self.dense.search(
                query,
                k=min(pool_k, len(self.dense.ids) or 1),
                allowed_ids=allowed_ids,
            )
        except Exception:
            # Graceful fallback to BM25-only when embedding service stalls or disconnects
            self.last_degraded = True

        scores = Counter()
        for pos, idx in enumerate(bm25_doc_indices):
            seg_id = self.segment_ids[idx]
            if allowed_ids is not None and seg_id not in allowed_ids:
                continue
            scores[seg_id] += 1.0 / (60 + pos + 1)
        for pos, seg_id in enumerate(dense_segment_ids):
            if allowed_ids is not None and seg_id not in allowed_ids:
                continue
            scores[seg_id] += 1.0 / (60 + pos + 1)
        return [i for i, _ in scores.most_common(k)]


async def load_hybrid_index() -> HybridIndex:
    """Build or reuse the in-memory hybrid index from SQLite.

    Automatically invalidates whenever segments count, max(id), embedded count,
    or embedding metadata changes, so newly added cases or rebuilt vectors are
    searchable immediately without restarting.
    """
    global _CACHE_KEY, _CACHED_INDEX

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
        if _CACHED_INDEX is not None and _CACHE_KEY == key:
            return _CACHED_INDEX

        rows = conn.execute(
            "SELECT id, search_text, embedding FROM segments ORDER BY id"
        ).fetchall()

    segment_ids = [r["id"] for r in rows]
    docs = [r["search_text"] or "" for r in rows]
    bm25 = BM25Index(docs)

    dense_ids = []
    embeddings = []
    expected_dim = 0
    for r in rows:
        if r["embedding"]:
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
    if embeddings:
        dense = DenseIndex(dense_ids, np.array(embeddings), model=stored_model, enforce_model=True)
    else:
        dense = DenseIndex([], np.zeros((0, 0)), model=stored_model, enforce_model=True)

    _CACHED_INDEX = HybridIndex(bm25, dense, segment_ids)
    _CACHE_KEY = key
    return _CACHED_INDEX
