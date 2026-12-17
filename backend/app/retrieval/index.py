import json
from collections import Counter
from typing import List, Optional, Set, Tuple

import numpy as np

from app.database import get_conn, get_db_path
from app.retrieval.bm25 import BM25Index
from app.retrieval.dense import DenseIndex


_CACHE_KEY: Optional[Tuple[str, int, int]] = None
_CACHED_INDEX: Optional["HybridIndex"] = None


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
            dense_segment_ids = await self.dense.search(query, k=min(pool_k, len(self.dense.ids) or 1))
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

    Automatically invalidates whenever segments count or max(id) changes, so
    newly added cases are searchable immediately without rebuilding files.
    """
    global _CACHE_KEY, _CACHED_INDEX

    with get_conn() as conn:
        meta = conn.execute("SELECT COUNT(*) AS cnt, COALESCE(MAX(id), 0) AS max_id FROM segments").fetchone()
        key = (get_db_path(), meta["cnt"], meta["max_id"])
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
    for r in rows:
        if r["embedding"]:
            dense_ids.append(r["id"])
            embeddings.append(json.loads(r["embedding"]))
    if embeddings:
        dense = DenseIndex(dense_ids, np.array(embeddings))
    else:
        dense = DenseIndex([], np.zeros((0, 0)))

    _CACHED_INDEX = HybridIndex(bm25, dense, segment_ids)
    _CACHE_KEY = key
    return _CACHED_INDEX
