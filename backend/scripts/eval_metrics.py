"""Additional acceptance diagnostics for a complete run (no online calls)."""
import argparse
import json
import statistics
from collections import Counter
from pathlib import Path

from app.config import get_settings
from app.database import get_conn
from scripts.verify_eval import check, load


def metrics(path, tokenizer=None):
    rows = load(path)
    rubric = load(get_settings().data_dir / "eval" / "rubric.json")
    audit = load(path.with_suffix(".audit.json"))
    if [r["id"] for r in audit["rows"]] != [r["id"] for r in rows]:
        raise ValueError("mismatched audit")
    judges = path.with_suffix(".judge.json")
    with get_conn() as conn:
        cases = {c["id"]:c for c in conn.execute("SELECT * FROM cases")}
        materials = {m["id"]:m for m in conn.execute("SELECT * FROM materials")}
    result = {"version":rows[0]["version"], **audit["summary"]}
    count = Counter()
    calls, risk, payloads = [], [], []
    for r in rows:
        key = r["id"]
        target = rubric[key]
        det, gen = (x["detail"] for x in r["trace"]["steps"][1:])
        calls.append(len(det["calls"]))
        if gen.get("gap"):
            risk.append(key)
        count["diagnosis_fallback"] += int(bool(r["diagnosis"].get("fallback")))
        count["vector_fallback"] += int(bool(det.get("degraded_bm25")))
        if r["group"] != "case" or target.get("clarify"):
            continue
        count["case_n"] += 1
        for n in (1, 2, 3, 5):
            truncated = dict(r, case_meta=r["case_meta"][:n])
            count[f"top{n}"] += check(truncated, target, cases, materials)["case_hit"]
        if target.get("people"):
            count["person_n"] += 1
            count["person_hit"] += check(r, target, cases, materials)["case_hit"]
        if gen["mode"] != "model_selection":
            continue
        # Compare just the evidence arrays, same candidates and provenance per entry.
        spans = [dict(i=i,source=e["case_id"],person=e["leader"],side=e["side"],
                      field=e["field"],text=e["evidence_quote"]) for i,e in enumerate(det["evidence"])]
        full = []
        for i, item in enumerate(r["case_meta"]):
            c = cases[item["case_id"]]
            full.append(dict(i=i,source=c["id"],person=item["leader"],side="",field="intro+content",
                             text=(c["intro"] or "") + "\n" + (c["content"] or "")))
        payloads.append([json.dumps(arr, ensure_ascii=False) for arr in (spans,full)])
    result.update(counts=dict(count), calls_histogram=dict(Counter(calls)), gap=risk,
                  median_seconds=statistics.median(r["seconds"] for r in rows),
                  p95_seconds=statistics.quantiles([r["seconds"] for r in rows],n=100,method="inclusive")[94],
                  context_n=len(payloads), context_chars=[sum(len(s) for s in group) for group in zip(*payloads)])
    if tokenizer:
        from tokenizers import Tokenizer
        tok = Tokenizer.from_file(str(tokenizer))
        tok.no_truncation()
        tok.no_padding()
        result["context_tokens"] = [sum(len(tok.encode(s, add_special_tokens=False).ids) for s in group)
                                    for group in zip(*payloads)]
    if judges.exists():
        j = load(judges)
        for group in ("case", "other"):
            keys = [r["id"] for r in rows if r["group"] == group]
            good = [k for k in keys if k in j and not j[k].get("error")]
            flags = {"wrong_case","fabricated_quote","fabricated_number","unsupported","perspective_mismatch"}
            scores = [j[k]["score"] for k in good if j[k]["score"] is not None]
            result[group] = dict(valid=len(good), n=len(keys),
                mean_score=round(statistics.mean(scores), 3) if scores else None,
                useful=sum(j[k]["useful"] for k in good),
                traceable=sum(j[k]["traceable"] for k in good),
                perspective_ok=sum(j[k]["perspective_ok"] for k in good),
                faithful=sum(j[k]["perspective_ok"] and not flags.intersection(j[k]["issues"]) for k in good),
                issues=dict(Counter(code for k in good for code in j[k]["issues"])),
                flagged=[k for k in good if flags.intersection(j[k]["issues"]) or not j[k]["perspective_ok"]],
                not_useful=[k for k in good if not j[k]["useful"]])
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("input",type=Path)
    p.add_argument("--tokenizer",type=Path,help="Optional local tokenizer.json for a reproducible token proxy")
    args = p.parse_args()
    report = json.dumps(metrics(args.input,args.tokenizer), ensure_ascii=False, indent=2)
    args.input.with_suffix(".metrics.json").write_text(report, encoding="utf8")
    print(report)
