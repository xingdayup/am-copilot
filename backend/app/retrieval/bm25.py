import re
import pickle
import math
from collections import Counter
from typing import List


class BM25Index:
    def __init__(self, docs: List[str], k1: float = 1.5, b: float = 0.75):
        self.docs = docs
        self.toks = [self._tokenize(d) for d in docs]
        self.k1 = k1
        self.b = b
        self.N = len(docs)
        self.avgdl = sum(len(t) for t in self.toks) / self.N if self.N else 0
        self.df = Counter(t for d in self.toks for t in set(d))
        self.tfs = [Counter(t) for t in self.toks]

    @staticmethod
    def _tokenize(s: str) -> List[str]:
        from app.normalize import tokenize_bigrams
        return tokenize_bigrams(s)

    def search(self, q: str, k: int = 20) -> List[int]:
        qt = set(self._tokenize(q))
        scores = [0.0] * self.N
        for i, tf in enumerate(self.tfs):
            for t in qt:
                if t in tf:
                    idf = math.log(1 + (self.N - self.df[t] + 0.5) / (self.df[t] + 0.5))
                    dl = len(self.toks[i])
                    denom = tf[t] + self.k1 * (1 - self.b + self.b * dl / self.avgdl)
                    scores[i] += idf * tf[t] * (self.k1 + 1) / denom
        return sorted(range(self.N), key=lambda i: -scores[i])[:k]

    def save(self, path: str):
        with open(path, "wb") as f:
            pickle.dump({"docs": self.docs}, f)

    @classmethod
    def load(cls, path: str):
        with open(path, "rb") as f:
            data = pickle.load(f)
        return cls(data["docs"])
