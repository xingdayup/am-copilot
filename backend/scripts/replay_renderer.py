"""Apply only the new rendering policy to saved selections. Never treat timings as a fresh run."""
import argparse
import hashlib
import json
from pathlib import Path

from app.evidence_brief import grounded_brief


def replay(row):
    ret, gen = (x["detail"] for x in row["trace"]["steps"][1:])
    if row["materials"] or row["boundary_notice"] or gen["mode"] == "rules":
        return False
    selected = [next(e for e in ret["evidence"] if all(e[k] == v for k,v in item.items()))
                for item in gen["selected"]]
    meta = {c["case_id"]:c for c in row["case_meta"]}
    answer = grounded_brief(row["diagnosis"], selected, meta, row["filter_note"], gen)
    if answer is None:
        return False
    row["answer"] = answer
    gen["length"] = row["answer_length"] = len(answer)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = json.loads(args.input.read_text(encoding="utf8"))
    assert len({row["version"] for row in rows}) == 1
    version = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(
        (Path(__file__).resolve().parents[1] / "app").rglob("*.py")
    ))).hexdigest()
    for row in rows:
        row["measurement"] = {"type":"renderer_replay", "upstream":row["version"],
                              "seconds_from_upstream":True, "rendered_again":replay(row)}
        row["version"] = version
    print([row["id"] for row in rows if row["measurement"]["rendered_again"]])
    with args.output.open("x",encoding="utf8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
