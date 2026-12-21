import json
from typing import List, Optional, Set

import numpy as np

from app.config import get_settings
from app.llm_client import get_embedding


class DenseIndex:
    def __init__(
        self,
        ids: List[int],
        embeddings: np.ndarray,
        model: Optional[str] = None,
        enforce_model: bool = False,
    ):
        self.ids = ids
        self.embeddings = embeddings
        self.model = (model or "").strip()
        self.enforce_model = enforce_model
        if embeddings.size:
            self.norm = embeddings / (np.linalg.norm(embeddings, axis=1, keepdims=True) + 1e-10)
        else:
            self.norm = embeddings

    async def search(self, query: str, k: int = 20, allowed_ids: Optional[Set[int]] = None) -> List[int]:
        if not self.ids or not self.embeddings.size:
            return []
        if allowed_ids is not None:
            positions = [i for i, sid in enumerate(self.ids) if sid in allowed_ids]
            if not positions:
                return []
        else:
            positions = None
        if self.enforce_model:
            gateway = get_settings().embedding_gateway
            if not gateway.enabled:
                raise RuntimeError("model_offline")
            if not self.model:
                raise RuntimeError("embedding_model_unrecorded")
            if self.model != gateway.model:
                raise RuntimeError(f"embedding_model_mismatch:{self.model}!={gateway.model}")
        q_emb = np.array((await get_embedding([query], timeout_seconds=12.0))[0])
        if q_emb.ndim != 1 or q_emb.shape[0] != self.embeddings.shape[1]:
            raise ValueError("embedding_dimension_mismatch")
        q_norm = q_emb / (np.linalg.norm(q_emb) + 1e-10)
        if positions is not None:
            scores = self.norm[positions] @ q_norm
            top = scores.argsort()[::-1][:k]
            return [self.ids[positions[i]] for i in top]
        scores = self.norm @ q_norm
        top = scores.argsort()[::-1][:k]
        return [self.ids[i] for i in top]

    @classmethod
    def load(cls, ids_path: str, vectors_path: str):
        with open(ids_path, "r", encoding="utf-8") as f:
            ids = json.load(f)
        embeddings = np.load(vectors_path)
        return cls(ids, embeddings)
