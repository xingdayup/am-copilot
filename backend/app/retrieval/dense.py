import json
import pickle
import numpy as np
from pathlib import Path
from typing import List

from app.config import get_settings
from app.llm_client import get_embedding
from app.database import get_conn


class DenseIndex:
    def __init__(self, ids: List[int], embeddings: np.ndarray):
        self.ids = ids
        self.embeddings = embeddings
        if embeddings.size:
            self.norm = embeddings / (np.linalg.norm(embeddings, axis=1, keepdims=True) + 1e-10)
        else:
            self.norm = embeddings

    def search(self, query: str, k: int = 20) -> List[int]:
        q_emb = np.array(get_embedding([query])[0])
        q_norm = q_emb / (np.linalg.norm(q_emb) + 1e-10)
        scores = self.norm @ q_norm
        top = scores.argsort()[::-1][:k]
        return [self.ids[i] for i in top]

    def save(self, ids_path: str, vectors_path: str):
        with open(ids_path, "w", encoding="utf-8") as f:
            json.dump(self.ids, f, ensure_ascii=False)
        np.save(vectors_path, self.embeddings)

    @classmethod
    def load(cls, ids_path: str, vectors_path: str):
        with open(ids_path, "r", encoding="utf-8") as f:
            ids = json.load(f)
        embeddings = np.load(vectors_path)
        return cls(ids, embeddings)


async def build_dense_index() -> DenseIndex:
    from app.llm_client import get_embedding
    with get_conn() as conn:
        rows = conn.execute("SELECT id, search_text, embedding FROM segments WHERE embedding IS NOT NULL").fetchall()
    ids = [r["id"] for r in rows]
    embeddings = np.array([json.loads(r["embedding"]) for r in rows])
    return DenseIndex(ids, embeddings)
