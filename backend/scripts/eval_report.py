import argparse
import json
import re
from pathlib import Path


def analyze(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    total = len(data)
    ok = [d for d in data if d.get("answer") and not d.get("error")]
    failed = [d for d in data if not d.get("answer") or d.get("error")]

    refs_per_answer = [len(set(re.findall(r"CASE\d{3,}", d["answer"]))) for d in ok]
    has_ref = sum(1 for n in refs_per_answer if n > 0)
    lens = [len(d["answer"]) for d in ok]
    intent_counts = {}
    for d in ok:
        hf = (d.get("diagnosis") or {}).get("hard_filters") or {}
        if "person_name" in hf:
            it = "person"
        elif "compare" in hf:
            it = "compare"
        elif "topic" in hf:
            it = "topic"
        else:
            it = "advise"
        intent_counts[it] = intent_counts.get(it, 0) + 1

    return {
        "total": total,
        "ok": len(ok),
        "failed": len(failed),
        "answers_with_case_ref": has_ref,
        "avg_case_refs": round(sum(refs_per_answer) / len(refs_per_answer), 1) if ok else 0,
        "avg_answer_chars": round(sum(lens) / len(lens)) if ok else 0,
        "min_answer_chars": min(lens) if ok else 0,
        "max_answer_chars": max(lens) if ok else 0,
        "intent_counts": intent_counts,
        "failed_queries": [d.get("query", "")[:50] for d in failed],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    args = parser.parse_args()
    report = analyze(Path(args.path))
    print(json.dumps(report, ensure_ascii=False, indent=2))
