import re
from typing import List


def normalize_leader_field(text: str) -> List[str]:
    """Parse leader_name field into list of person names."""
    if not text:
        return []
    text = re.sub(r"[（(][^）)]+[）)]", " ", str(text))
    text = re.sub(r"领导人访谈\d*", "", text)
    parts = re.split(r"[/、,，\s]+", text)
    return [p for p in parts if 2 <= len(p) <= 4 and re.match(r"^[一-龥]+$", p)]


def tokenize_bigrams(text: str) -> List[str]:
    """Chinese char-bigram tokenizer for BM25."""
    out = []
    for seg in re.findall(r"[一-鿿]+", str(text)):
        out += [seg[i:i+2] for i in range(len(seg)-1)] or [seg]
    out.extend(re.findall(r"[a-z]+[0-9]*|[0-9]+(?:\.[0-9]+)?", str(text).lower()))
    return out
