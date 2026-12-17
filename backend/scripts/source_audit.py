"""Check an archived run against the original files without importing the app or opening its DB."""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_sources(folder):
    csv.field_size_limit(32 * 1024 * 1024)
    cases = {}
    with (folder / "case.csv").open(encoding="utf-8-sig", newline="") as f:
        for line in csv.DictReader(f):
            key = line["key"]
            if not key:
                continue
            if key in cases:
                raise ValueError("Duplicate case identifier")
            cases[key] = {k: line[v] for k, v in (
                ("intro","case_intro"), ("content","content"), ("title","case_title"), ("names","leader_name"))}
    cms = defaultdict(lambda: {"titles":set(), "files":set(), "passages":{}, "start":{}, "size":0})
    book = load_workbook(folder / "other.xlsx", read_only=True, data_only=True)
    try:
        rows = iter(book.active.values)
        columns = list(next(rows))
        for number,cells in enumerate(rows, 2):
            line = dict(zip(columns, cells))
            key = str(line["文章ID"])
            item = cms[key]
            item["titles"].add(str(line["文章标题"] or ""))
            item["files"].add(tuple(str(line[k] or "").strip() for k in ("附件标题", "link")))
            cell = str(line["内容"]) if line["内容"] is not None else ""
            item["passages"][number] = cell
            item["start"][number] = item["size"] + 1
            item["size"] += 1 + len(cell)
    finally:
        book.close()
    return cases, cms


def shortest(text, patterns):
    """Shortest original span containing a match for each pattern in one field."""
    if not patterns:
        return 0
    events = sorted((m.start(), m.end(), i) for i,p in enumerate(patterns)
                    for m in re.finditer(p, text, re.I))
    ends = {}
    best = None
    for start, end, index in reversed(events):
        ends[index] = min(end, ends.get(index, end))
        if len(ends) == len(patterns):
            length = max(ends.values()) - start
            best = length if best is None else min(length, best)
    return best


def proximity(row, gold, cases):
    if row["group"] != "case" or gold.get("clarify"):
        return None
    pattern = gold.get("terms", [])
    witnesses = []
    for candidate in row.get("case_meta", [])[:5]:
        raw = cases[candidate["case_id"]]
        if gold.get("city") and (candidate.get("city") or "").split("群")[0] != gold["city"]:
            continue
        if gold.get("tier") and candidate.get("city_tier") not in gold["tier"]:
            continue
        if "rank" in gold and not gold["rank"][0] <= (candidate.get("rank_idx") or 0) <= gold["rank"][1]:
            continue
        if gold.get("city_fact","") not in raw["title"] + raw["intro"]:
            continue
        for name in gold.get("people") or [""]:
            if name and name not in raw["names"]:
                continue
            lengths = [shortest(text, pattern) for text in (raw["intro"].split("案例标签")[0],raw["content"])]
            found = [n for n in lengths if n is not None]
            if found:
                witnesses.append((name, min(found)))
    lengths = [min((n for p,n in witnesses if p == person), default=-1) for person in gold.get("people") or [""]]
    return max(lengths) if min(lengths) >= 0 else -1


def inspect(row, cases, cms):
    steps = {e["step"]: e["detail"] for e in row["trace"]["steps"]}
    ret, gen = steps["retrieve"], steps["generate"]
    case_ids = [c["case_id"] for c in row.get("case_meta", [])]
    article_ids = {str(m["article_id"]):m for m in row.get("materials", [])}
    stats = Counter()
    faults = []

    def check(condition, key):
        stats[key + "_checked"] += 1
        if condition:
            stats[key + "_ok"] += 1
        else:
            faults.append(key)

    for m in row.get("case_meta", []):
        raw = cases.get(m["case_id"], {})
        check(m["title"] == raw.get("title"), "archive_title")
    for span in ret["evidence"]:
        field = span["field"]
        source = cases.get(span["case_id"], {}).get(field, "")
        check(field in ("content","intro") and span["case_id"] in case_ids and
              span["offset"] >= 0 and bool(span["evidence_quote"]) and
              source.startswith(span["evidence_quote"], span["offset"]), "archive_span")
    for s in gen.get("selected", []):
        field = s["field"]
        key = s["case_id"]
        raw = cases.get(key, {})
        if field in ("title", "city"):
            value = raw.get("title") if field == "title" else s.get("value")
            check(bool(value) and value in row["answer"] and
                  value in raw.get("intro","") + raw.get("title",""), "field_fact")
        elif field in ("intro","content"):
            check(any(all(e.get(k) == s.get(k) for k in ("case_id","field","offset","leader")) and
                      e["evidence_quote"] in row["answer"] for e in ret["evidence"]), "selected_span")
        else:
            faults.append("unknown_field")
    for aid, item in article_ids.items():
        source = cms.get(aid, {})
        check(item["material_title"] in source.get("titles", ()), "cms_title")
        for a in item["attachments"]:
            check((a["name"],a["link"]) in source.get("files", ()), "attachment")
        for q in item["quotes"]:
            cells = source.get("passages", {})
            rows = [q["sheet_row"]] if "sheet_row" in q else cells
            check(bool(q["text"]) and any(
                n in cells and q["offset"] >= source["start"][n] and
                cells[n].startswith(q["text"], q["offset"] - source["start"][n]) for n in rows
            ), "cms_span")

    # Bind every displayed quote to its immediately preceding reference; never search other hits.
    bound = None
    for line in row["answer"].splitlines():
        if line.startswith("原文依据："):
            value = line[len("原文依据："):]
            valid = False
            if bound and bound[0] == "case":
                valid = any(e["case_id"] == bound[1] and e["leader"] == bound[2] and
                            e["evidence_quote"] == value and
                            cases.get(bound[1], {}).get(e["field"], "").startswith(value,e["offset"])
                            for e in ret["evidence"])
            elif bound and bound[0] == "cms":
                valid = any(value in cell for cell in cms.get(bound[1], {}).get("passages", {}).values()) and any(
                    value == q["text"] for q in article_ids.get(bound[1], {}).get("quotes", []))
            check(bool(value) and valid, "bound_quote")
            continue
        matches = re.findall(r"\[(CASE[A-Z0-9]+) \| (.+?) \| 原文\]|\[CMS ([0-9]+)\]", line)
        for cid, name, aid in matches:
            if cid:
                check(cid in case_ids and cid in cases, "case_ref")
                bound = ("case",cid,name)
            else:
                check(aid in article_ids and aid in cms, "cms_ref")
                bound = ("cms",aid)
        for highlight, cid, leader in re.findall(r'侧重“(.+?)” \[(CASE[A-Z0-9]+) \| (.+?) \| 原文\]',line):
            check(any(e["case_id"]==cid and e["leader"]==leader and highlight in e["evidence_quote"]
                      for e in ret["evidence"]), "contrast")
    if ret["stop"] == "evidence_ready" and not bound:
        faults.append("no_displayed_reference")
    return stats, sorted(set(faults))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("input", type=Path)
    p.add_argument("--sources", type=Path, required=True, help="Folder containing original case.csv and other.xlsx")
    p.add_argument("--rubric", type=Path, help="Optional local expectations used only for a sensitivity analysis")
    args = p.parse_args()
    cases,cms = load_sources(args.sources)
    rows = json.loads(args.input.read_text(encoding="utf8"))
    if not rows or len(set(r["id"] for r in rows)) != len(rows) or any(r.get("error") for r in rows):
        raise SystemExit("Input must contain unique successful runs")
    labels = json.loads(args.rubric.read_text(encoding="utf8")) if args.rubric else {}
    totals = Counter()
    results = []
    for row in rows:
        stats, errors = inspect(row, cases, cms)
        totals.update(stats)
        results.append(dict(id=row["id"], errors=errors, counts=dict(stats),
                            shortest=proximity(row, labels[row["id"]], cases) if labels else None))
    eligible = [r for r in results if r["shortest"] is not None]
    report = dict(run=digest(args.input), raw_files={n:digest(args.sources/n) for n in ("case.csv","other.xlsx")},
                  rubric=digest(args.rubric) if args.rubric else None, n=len(rows),
                  errors={r["id"]:r["errors"] for r in results if r["errors"]}, counts=dict(totals),
                  proximity_n=len(eligible),
                  proximity={n:sum(0<=r["shortest"]<=n for r in eligible) for n in (100,250,500,1000)},
                  no_single_field=[r["id"] for r in eligible if r["shortest"]<0])
    print(json.dumps(report,ensure_ascii=False))
    args.input.with_suffix(".sources.json").write_text(
        json.dumps(dict(report, rows=results), ensure_ascii=False,indent=2), encoding="utf8")
    if report["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
