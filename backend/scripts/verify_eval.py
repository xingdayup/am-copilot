"""Offline checks against independent, local test expectations. Never imported by the app."""
import argparse
from collections import Counter
import json
import re
import statistics
from pathlib import Path

from app.config import get_settings
from app.database import get_conn
from app.knowledge import names
from scripts.eval_run import questions


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def match(text, target):
    return all(re.search(p, text, re.I) for p in target.get("terms", []))


def hard_ok(c, target):
    if "tier" in target and c["city_tier"] not in target["tier"]:
        return False
    if "city" in target and (c["city"] or "").split("群")[0] != target["city"]:
        return False
    if "rank" in target and not target["rank"][0] <= (c["rank_idx"] or 0) <= target["rank"][1]:
        return False
    return True


def check(item, target, cases, materials):
    answer = item["answer"]
    case_task = item["group"] == "case"
    route = item.get("diagnosis", {}).get("intent")
    steps = {s["step"]:s["detail"] for s in item["trace"]["steps"]}
    retrieval = steps.get("retrieve", {})
    gen = steps.get("generate", {})
    calls = retrieval.get("calls")
    evidence = retrieval.get("evidence", [])
    ids = [c["case_id"] for c in item.get("case_meta", [])][:5]
    cms = [m["id"] for m in item.get("materials", [])][:5]
    hits = [cases[c] for c in ids if c in cases]
    refs = set(re.findall(r"\bCASE[A-Z0-9]{4,}\b", answer))
    relevant = []
    for c in hits:
        text = (c["intro"] or "").split("案例标签")[0] + "\n" + (c["content"] or "")
        if hard_ok(c, target) and match(text, target) and target.get("city_fact", "") in (c["city"] or ""):
            relevant.append(c)
    if case_task:
        top5 = bool(relevant) and all(any(p in names(c) for c in relevant) for p in target.get("people", []))
    else:
        top5 = any(match(" ".join([str(m[k] or "") for k in ("title","content","attachments")]), target)
                   for m in (materials[i] for i in cms if i in materials))
    hard = any(k in target for k in ("city", "tier", "rank"))
    exact = bool(refs) and all(cid in cases and hard_ok(cases[cid], target) for cid in refs)
    if calls is not None:
        exact = exact and bool(hits) and all(hard_ok(c, target) for c in hits)

    gaps = []
    for e in evidence:
        c = cases[e["case_id"]]
        if not c[e["field"]].startswith(e["evidence_quote"], e["offset"]):
            gaps.append("span_mismatch")
        if not c["has_full_text"] and e["field"] != "intro":
            gaps.append("intro_boundary")
        if e["leader"] not in [*names(c), "、".join(names(c)), "未署名"]:
            gaps.append("wrong_identity")
    if calls is not None:
        if not all(cid in ids for cid in refs):
            gaps.append("invalid_ref")
        for sel in gen.get("selected", []):
            c = cases[sel["case_id"]]
            if c["id"] not in refs:
                gaps.append("missing_ref")
            if "offset" in sel and not any(
                    all(e[k] == sel[k] for k in ("case_id","field","offset","leader")) and e["evidence_quote"] in answer
                    for e in evidence):
                gaps.append("missing_source_text")
            if "value" in sel and (sel["value"] != c[sel["field"]] or sel["value"] not in answer):
                gaps.append("metadata_mismatch")
        for m in item.get("materials", []):
            c = materials[m["id"]]
            if m["material_title"] != c["title"] or m["article_id"] != c["article_id"]:
                gaps.append("cms_mismatch")
            for q in m.get("quotes", []):
                if not c["content"].startswith(q["text"], q["offset"]):
                    gaps.append("cms_excerpt")
        for cid in gen.get("material_ids", []):
            if cid not in cms or f'[CMS {materials[cid]["article_id"]}]' not in answer:
                gaps.append("cms_reference")
    printed = re.findall(r"^原文依据：(.+)$", answer, re.M)
    verified = 0
    for line in printed:
        if calls is None:
            line = line.removeprefix("“").removesuffix("”")
        if any(line in ((cases[c]["intro"] or "") + "\n" + (cases[c]["content"] or "")) for c in refs if c in cases) or any(
                line in materials[i]["content"] for i in cms if i in materials):
            verified += 1
    if len(printed) != verified:
        gaps.append("quote_not_found")
    if target.get("people") and calls is not None:
        if any(e["leader"] not in target["people"] for e in evidence):
            gaps.append("wrong_person")
        for p in target["people"]:
            if not any(p in names(cases[c]) for c in refs if c in cases):
                gaps.append("missing_person")
    clarify = target.get("clarify", False)
    verified_route = bool(re.fullmatch(target["intent"], route or ""))
    tool_names = [c["tool"] for c in calls or []]
    wrong_source = (route == "material") == case_task
    if calls is not None:
        wrong_source |= any(("material" in s) == case_task for s in tool_names)
    redundant = None if calls is None else bool(len(set(tool_names)) < len(tool_names) or
                    (clarify and calls) or any(c["tool"].startswith("get_") and not c.get("result") for c in calls))
    traced = (not gaps and bool(refs if case_task else gen.get("material_ids")) and
              calls is not None and bool(gen.get("selected") or gen.get("material_ids")))
    return dict(id=item["id"], success=bool(answer and not item.get("error")),
                intent_ok=verified_route, wrong_source=bool(wrong_source),
                case_hit=top5 if case_task and not clarify else None, material_hit=top5 if not case_task else None,
                hard_ok=exact if hard else None, redundant=redundant,
                calls=len(calls) if calls is not None else None, quote_count=len(printed), verified_quotes=verified,
                issues=sorted(set(gaps)), traced=traced if not clarify and calls is not None else None,
                stop=retrieval.get("stop"), mode=gen.get("mode"), seconds=item["seconds"])


def summarize(rows):
    out = {}
    for key in ("success","intent_ok","wrong_source","case_hit","material_hit","hard_ok","redundant","traced"):
        eligible = [r for r in rows if r[key] is not None]
        out[key] = [sum(r[key] for r in eligible), len(eligible)]
    out["quotes"] = [sum(r["verified_quotes"] for r in rows),sum(r["quote_count"] for r in rows)]
    out["modes"] = Counter(r["mode"] or "not_recorded" for r in rows)
    out["mean_seconds"] = round(statistics.mean(r["seconds"] for r in rows), 2)
    out["mean_calls"] = round(statistics.mean(r["calls"] for r in rows), 2) if all(r["calls"] is not None for r in rows) else None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path)
    ap.add_argument("--rubric", type=Path, default=get_settings().data_dir / "eval" / "rubric.json")
    ap.add_argument("--partial", action="store_true")
    args = ap.parse_args()
    data = load(args.input)
    gold = load(args.rubric)
    expected = list(questions(get_settings().data_dir / "eval.xlsx"))
    if not args.partial and ([(r["id"],r["query"]) for r in data] != [(q["id"],q["query"]) for q in expected]
                             or len(set(r["version"] for r in data)) != 1):
        raise SystemExit("Incomplete run or version mismatch")
    with get_conn() as db:
        cases = {c["id"]:c for c in db.execute("SELECT * FROM cases")}
        materials = {m["id"]:m for m in db.execute("SELECT * FROM materials")}
        results = [check(r, gold[r["id"]], cases, materials) for r in data]
    summary = summarize(results)
    print(json.dumps(summary, ensure_ascii=False))
    for r in results:
        issues = [k for k in ["intent_ok","case_hit","hard_ok","material_hit","traced"] if r[k] is False]
        if r["redundant"]:
            issues.append("redundant")
        if issues or r["issues"]:
            print(r["id"], issues, r["issues"])
    if not args.partial:
        args.input.with_suffix(".audit.json").write_text(
            json.dumps(dict(summary=summary, rows=results), ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()

