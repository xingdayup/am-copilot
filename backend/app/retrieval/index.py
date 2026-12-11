import json
from collections import Counter
from pathlib import Path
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
        self.bm25_index_map = {text: i for i, text in enumerate(bm25.docs)}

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
    from app.config import get_settings
    settings = get_settings()
    bm25 = BM25Index.load(str(settings.data_dir / "bm25.pkl"))
    dense = DenseIndex.load(str(settings.data_dir / "dense_ids.json"), str(settings.data_dir / "dense.npy"))
    with get_conn() as conn:
        rows = conn.execute("SELECT id, search_text FROM segments ORDER BY id").fetchall()
    segment_ids = [r["id"] for r in rows]
    return HybridIndex(bm25, dense, segment_ids)
