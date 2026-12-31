"""Index the standalone Material Library into SQLite from standardized Markdown + poster images.

Strictly isolated from the Case Track (`cases` / `segments` / `experiences` / `wiki_pages`):
- `material_doc_chunks`: built ONLY from `backend/data/markdown/materials/*.md` via `app.md_chunker.chunk_material_markdown`.
- `material_posters`:    built ONLY from `backend/data/material_assets/picture/` (thumbnails + 51-dim visual signatures).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from PIL import Image

from app.md_chunker import chunk_material_markdown


def compute_visual_signature(img: Image.Image) -> List[float]:
    """Compute a compact 51-dim normalized visual signature (4x4 RGB grid = 48 + aspect + brightness + saturation)."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    small = rgb.resize((4, 4), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32).reshape(-1) / 255.0  # 48 dims
    aspect = min(4.0, h / max(1.0, float(w))) / 4.0
    hsv = np.asarray(rgb.resize((16, 16), Image.Resampling.BILINEAR).convert("HSV"), dtype=np.float32) / 255.0
    sat = float(hsv[:, :, 1].mean())
    val = float(hsv[:, :, 2].mean())
    vec = np.concatenate([arr, np.array([aspect * 2.0, sat, val], dtype=np.float32)])
    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec /= norm
    return [round(float(x), 4) for x in vec.tolist()]


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS material_doc_chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            article_id TEXT NOT NULL,
            article_title TEXT NOT NULL,
            asset_name TEXT NOT NULL,
            filename TEXT NOT NULL,
            ext TEXT NOT NULL,
            locator TEXT NOT NULL,
            text TEXT NOT NULL
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mdc_article ON material_doc_chunks(article_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mdc_ext ON material_doc_chunks(ext)")

    conn.execute(
        """CREATE TABLE IF NOT EXISTS material_posters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            article_id TEXT NOT NULL,
            article_title TEXT NOT NULL,
            asset_name TEXT NOT NULL,
            filename TEXT NOT NULL UNIQUE,
            thumb_filename TEXT NOT NULL,
            width INTEGER NOT NULL DEFAULT 0,
            height INTEGER NOT NULL DEFAULT 0,
            is_long_image INTEGER NOT NULL DEFAULT 0,
            visual_sig TEXT NOT NULL DEFAULT '[]',
            caption TEXT NOT NULL DEFAULT ''
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mp_article ON material_posters(article_id)")


def build_asset_indexes(db_path: Path, assets_root: Path, md_materials_dir: Path) -> Dict[str, Any]:
    t0 = time.perf_counter()
    thumbs_dir = assets_root / "thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    ensure_tables(conn)
    conn.execute("DELETE FROM material_doc_chunks")
    conn.execute("DELETE FROM material_posters")

    stats = {
        "md_files_read": 0,
        "md_files_indexed": 0,
        "md_files_failed": 0,
        "doc_chunks_inserted": 0,
        "posters_indexed": 0,
        "posters_long_image": 0,
        "posters_failed": 0,
    }

    # 1. Index official material documents strictly from standardized markdown/materials/*.md
    doc_rows: List[tuple] = []
    for md_path in sorted(md_materials_dir.glob("*.md")):
        stats["md_files_read"] += 1
        try:
            md_text = md_path.read_text(encoding="utf-8")
            meta, chunks = chunk_material_markdown(md_text)
            if not chunks:
                continue
            stats["md_files_indexed"] += 1
            article_id = str(meta.get("article_id") or "")
            article_title = str(meta.get("article_title") or "")
            asset_name = str(meta.get("asset_name") or meta.get("title") or md_path.stem)
            filename = str(meta.get("filename") or md_path.name)
            ext = str(meta.get("ext") or "md").lower()
            for locator, seg in chunks:
                doc_rows.append((article_id, article_title, asset_name, filename, ext, locator, seg))
        except Exception:
            stats["md_files_failed"] += 1

    conn.executemany(
        """INSERT INTO material_doc_chunks
           (article_id, article_title, asset_name, filename, ext, locator, text)
           VALUES (?,?,?,?,?,?,?)""",
        doc_rows,
    )
    stats["doc_chunks_inserted"] = len(doc_rows)

    # 2. Index 428 posters + thumbnails & perceptual signatures from material_assets/picture/
    manifest_path = assets_root / "manifest.json"
    poster_rows: List[tuple] = []
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for item in manifest.get("items") or []:
            if item.get("bucket") != "picture" or not item.get("local_path"):
                continue
            fpath = assets_root / item["local_path"]
            if not fpath.exists():
                continue
            try:
                with Image.open(str(fpath)) as img:
                    img.load()
                    w, h = img.size
                    is_long = 1 if (w > 0 and (h / float(w)) >= 2.0) else 0
                    sig = compute_visual_signature(img)
                    thumb_name = Path(item["filename"]).stem + ".jpg"
                    thumb_path = thumbs_dir / thumb_name
                    if not thumb_path.exists():
                        t_img = img.convert("RGB")
                        if is_long and h > w * 2.4:
                            t_img = t_img.crop((0, 0, w, min(h, int(w * 2.0))))
                        t_img.thumbnail((480, 720), Image.Resampling.LANCZOS)
                        t_img.save(str(thumb_path), format="JPEG", quality=80, optimize=True)
                name = item.get("attachment_name") or item["filename"]
                art_title = item.get("article_title") or ""
                kind_str = "竖版长图海报" if is_long else ("横版视觉图" if w >= h else "竖版海报")
                caption = f"{name} · {kind_str}（{w}×{h}）｜所属物料：{art_title}"
                poster_rows.append((
                    str(item["article_id"]),
                    art_title,
                    name,
                    item["filename"],
                    thumb_name,
                    w,
                    h,
                    is_long,
                    json.dumps(sig),
                    caption[:400],
                ))
                stats["posters_indexed"] += 1
                if is_long:
                    stats["posters_long_image"] += 1
            except Exception:
                stats["posters_failed"] += 1

    conn.executemany(
        """INSERT OR REPLACE INTO material_posters
           (article_id, article_title, asset_name, filename, thumb_filename, width, height, is_long_image, visual_sig, caption)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        poster_rows,
    )
    conn.commit()
    conn.close()
    stats["elapsed_seconds"] = round(time.perf_counter() - t0, 2)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Index standardized Material Library Markdown docs and posters.")
    parser.add_argument("--db", default="backend/data/am_copilot.sqlite3")
    parser.add_argument("--assets", default="backend/data/material_assets")
    parser.add_argument("--md-materials", default="backend/data/markdown/materials")
    args = parser.parse_args()
    summary = build_asset_indexes(Path(args.db), Path(args.assets), Path(args.md_materials))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
