"""Unified batch preprocessing script: convert heterogeneous case & material files into standard Markdown.

Produces two strictly separated folders (never mixed):
1. `backend/data/markdown/cases/`     — 374 canonical cases from `case.csv` + 41 extracted frontline case docs
2. `backend/data/markdown/materials/` — official company DOCX/PDF/XLSX guides & scripts (skips quiz/legacy/scan)
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List

from app.doc_preprocess import (
    QUIZ_SKIP_RE,
    case_row_to_markdown,
    file_to_markdown,
    safe_md_filename,
)
from app.ingestion import load_cases
from app.knowledge import metadata as extract_case_metadata
from app.normalize import normalize_leader_field
from app.segmentation import classify_doc_type


def _export_cases_from_csv(csv_path: Path, db_path: Path, out_dir: Path) -> Dict[str, Any]:
    """Export canonical cases from case.csv (enriched with DB/metadata fields) to markdown/cases/."""
    df = load_cases(csv_path)
    db_meta: Dict[str, Dict[str, Any]] = {}
    if db_path.exists():
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            for r in conn.execute(
                "SELECT id, leader, leaders, city, city_tier, rank_current, doc_type, has_full_text FROM cases"
            ):
                db_meta[r["id"]] = dict(r)
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    written = 0
    for _, row in df.iterrows():
        cid = str(row["key"])
        leaders = normalize_leader_field(row["leader_name"])
        leader = leaders[0] if leaders else ""
        doc_type = classify_doc_type(row["case_title"], row["content"], row["article_title"])
        cached = db_meta.get(cid)
        if cached:
            city = cached.get("city") or ""
            city_tier = cached.get("city_tier") or ""
            rank_current = cached.get("rank_current") or ""
            doc_type = cached.get("doc_type") or doc_type
            has_full = bool(cached.get("has_full_text"))
        else:
            fake_row = {"intro": row["case_intro"], "leader": leader, "title": row["case_title"]}
            city, city_tier, rank_current, _ = extract_case_metadata(fake_row)
            has_full = bool(row["content"] and len(row["content"]) > 50)

        md = case_row_to_markdown({
            "id": cid,
            "title": row["case_title"],
            "intro": row["case_intro"],
            "content": row["content"],
            "leader": leader,
            "leaders": leaders,
            "city": city,
            "city_tier": city_tier,
            "rank_current": rank_current,
            "doc_type": doc_type,
            "article_title": row["article_title"],
            "has_full_text": has_full,
        })
        fname = safe_md_filename(cid, row["case_title"], fallback=cid)
        (out_dir / fname).write_text(md, encoding="utf-8")
        written += 1

    return {"case_csv_written": written}


def _export_asset_bucket(
    manifest_items: List[Dict[str, Any]],
    assets_root: Path,
    bucket: str,
    track: str,
    out_dir: Path,
    *,
    skip_quiz: bool,
) -> Dict[str, Any]:
    stats = {
        "written": 0,
        "skipped_quiz": 0,
        "skipped_legacy": 0,
        "skipped_scan_pdf": 0,
        "skipped_empty": 0,
        "failed": 0,
    }
    seq = 0
    for item in manifest_items:
        if item.get("bucket") != bucket or not item.get("local_path"):
            continue
        ext = (item.get("ext") or "").lower()
        name = item.get("attachment_name") or item["filename"]
        if skip_quiz and QUIZ_SKIP_RE.search(name):
            stats["skipped_quiz"] += 1
            continue
        if ext not in ("pdf", "docx", "xlsx"):
            stats["skipped_legacy"] += 1
            continue
        fpath = assets_root / item["local_path"]
        if not fpath.exists():
            continue

        seq += 1
        stem_parts = Path(item["filename"]).stem.split("_")
        mat_tag = stem_parts[1] if len(stem_parts) > 1 else f"{seq:04d}"
        doc_id = f"CASEDOC_{seq:03d}" if track == "case" else f"MAT_{item['article_id']}_{mat_tag}"
        meta = {
            "track": track,
            "source": "case_doc" if track == "case" else "official_material",
            "doc_id": doc_id,
            "article_id": str(item.get("article_id") or ""),
            "article_title": item.get("article_title") or "",
            "asset_name": name,
            "filename": item["filename"],
            "title": name,
        }
        try:
            md, info = file_to_markdown(fpath, meta)
            if info["is_scan"] and info["empty"]:
                stats["skipped_scan_pdf"] += 1
                continue
            if info["empty"]:
                stats["skipped_empty"] += 1
                continue
            prefix = doc_id if track == "case" else f"MAT_{seq:04d}"
            fname = safe_md_filename(prefix, name, fallback=doc_id)
            (out_dir / fname).write_text(md, encoding="utf-8")
            stats["written"] += 1
        except Exception:
            stats["failed"] += 1
    return stats


def run_preprocess(
    csv_path: Path,
    db_path: Path,
    assets_root: Path,
    md_root: Path,
    *,
    clean: bool = True,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    cases_dir = md_root / "cases"
    materials_dir = md_root / "materials"
    cases_dir.mkdir(parents=True, exist_ok=True)
    materials_dir.mkdir(parents=True, exist_ok=True)

    if clean:
        for d in (cases_dir, materials_dir):
            for old in d.glob("*.md"):
                old.unlink()

    summary: Dict[str, Any] = {}
    if csv_path.exists():
        summary.update(_export_cases_from_csv(csv_path, db_path, cases_dir))
    else:
        summary["case_csv_written"] = 0

    manifest_path = assets_root / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        items = manifest.get("items") or []
        summary["case_docs"] = _export_asset_bucket(
            items, assets_root, bucket="case_docs", track="case", out_dir=cases_dir, skip_quiz=False
        )
        summary["materials"] = _export_asset_bucket(
            items, assets_root, bucket="docs", track="material", out_dir=materials_dir, skip_quiz=True
        )
    else:
        summary["case_docs"] = {"written": 0}
        summary["materials"] = {"written": 0}

    summary["total_cases_md"] = len(list(cases_dir.glob("*.md")))
    summary["total_materials_md"] = len(list(materials_dir.glob("*.md")))
    summary["elapsed_seconds"] = round(time.perf_counter() - t0, 2)

    (md_root / "manifest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Preprocess cases and official materials into standard Markdown.")
    parser.add_argument("--csv", default="backend/data/case.csv")
    parser.add_argument("--db", default="backend/data/am_copilot.sqlite3")
    parser.add_argument("--assets", default="backend/data/material_assets")
    parser.add_argument("--out", default="backend/data/markdown")
    args = parser.parse_args()

    res = run_preprocess(Path(args.csv), Path(args.db), Path(args.assets), Path(args.out))
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
