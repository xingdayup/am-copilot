import json
from collections import Counter
from typing import List

import numpy as np

from app.database import get_conn
from app.retrieval.bm25 import BM25Index
from app.retrieval.dense import DenseIndex


class HybridIndex:
    def __init__(self, bm25: BM25Index, dense: DenseIndex, segment_ids: List[int]):
        self.bm25 = bm25
        self.dense = dense
        self.segment_ids = segment_ids

    async def search(self, query: str, k: int = 20) -> List[int]:
        bm25_doc_indices = self.bm25.search(query, k=50)
        dense_segment_ids = await self.dense.search(query, k=50)

        scores = Counter()
        for pos, idx in enumerate(bm25_doc_indices):
            seg_id = self.segment_ids[idx]
            scores[seg_id] += 1.0 / (60 + pos + 1)
        for pos, seg_id in enumerate(dense_segment_ids):
            scores[seg_id] += 1.0 / (60 + pos + 1)
        return [i for i, _ in scores.most_common(k)]


async def load_hybrid_index() -> HybridIndex:
    """Build the hybrid index in memory from SQLite.

    The corpus is a few hundred segments, so rebuilding BM25 on each request
    costs milliseconds. This also means newly added cases are searchable
    immediately without rebuilding any index files.
    """
    with get_conn() as conn:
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

    return HybridIndex(bm25, dense, segment_ids)
