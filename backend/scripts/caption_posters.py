"""Batch-generate Chinese VLM captions for indexed official material posters.

Enriches `material_posters.caption` using the configured `VLM_*` gateway so text search
in the Official Material Library can penetrate actual text, themes, and selling points
inside poster & long-infographic images.

Usage:
    python backend/scripts/caption_posters.py                  # caption uncaptioned posters
    python backend/scripts/caption_posters.py --force          # re-caption all posters
    python backend/scripts/caption_posters.py --concurrency 6  # adjust parallel VLM calls
"""
from __future__ import annotations

import argparse
import asyncio
import io
import sqlite3
import sys
import time
from pathlib import Path
from typing import Tuple

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.database import get_db_path
from app.llm_client import vision_completion

_VLM_MARKER = "【画面】"
_CAPTION_PROMPT = (
    "请用 50–90 字提炼这张安利官方宣传海报/长图的核心内容，供内部检索使用。"
    "重点提取：图上大标题、核心活动/产品/专题名称、关键卖点词、目标人群或使用场景。"
    "直接输出一段紧凑中文纯文本，不要换行、不要加引号、不要写“这张海报展示了”等套话。"
)


def _prepare_poster_jpeg(path: Path) -> Tuple[bytes, str]:
    """Resize poster for fast, accurate VLM OCR; crop top + mid sections for ultra-long infographics."""
    with Image.open(path) as img:
        rgb = img.convert("RGB")
        w, h = rgb.size
        ratio = h / max(1, w)
        if ratio > 2.4 and h > 2000:
            # Stitch top hero band + middle content band side-by-side so text stays crisp
            band_h = min(int(w * 1.65), h // 2)
            top_crop = rgb.crop((0, 0, w, band_h))
            mid_y = min(max(band_h, int(h * 0.35)), max(0, h - band_h))
            mid_crop = rgb.crop((0, mid_y, w, min(h, mid_y + band_h)))
            target_w = min(460, w)
            target_h = int(band_h * (target_w / max(1, w)))
            top_s = top_crop.resize((target_w, target_h), Image.Resampling.LANCZOS)
            mid_s = mid_crop.resize((target_w, target_h), Image.Resampling.LANCZOS)
            canvas = Image.new("RGB", (target_w * 2 + 8, target_h), (255, 255, 255))
            canvas.paste(top_s, (0, 0))
            canvas.paste(mid_s, (target_w + 8, 0))
            out_img = canvas
        else:
            max_side = 960
            if max(w, h) > max_side:
                scale = max_side / max(w, h)
                out_img = rgb.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
            else:
                out_img = rgb
        buf = io.BytesIO()
        out_img.save(buf, format="JPEG", quality=82, optimize=True)
        return buf.getvalue(), "image/jpeg"


async def run_captioning(*, force: bool = False, concurrency: int = 6, limit: int = 0) -> dict:
    cfg = get_settings()
    if not cfg.vlm_gateway.enabled:
        raise RuntimeError("VLM gateway is not enabled. Set OFFLINE=false and VLM_BASE_URL/VLM_API_KEY/VLM_MODEL.")

    db_path = Path(get_db_path()).resolve()
    assets_pic = db_path.parent / "material_assets" / "picture"
    if not assets_pic.exists():
        raise FileNotFoundError(assets_pic)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, asset_name, article_title, filename, width, height, is_long_image, caption "
        "FROM material_posters ORDER BY id ASC"
    ).fetchall()

    todo = []
    skipped = 0
    for r in rows:
        if not force and _VLM_MARKER in (r["caption"] or ""):
            skipped += 1
            continue
        p = assets_pic / r["filename"]
        if p.is_file():
            todo.append((dict(r), p))
    if limit > 0:
        todo = todo[:limit]

    t0 = time.perf_counter()
    total = len(todo)
    print(f"VLM captioning: {total} to process, {skipped} already captioned (model={cfg.vlm_gateway.model})", flush=True)
    if not todo:
        conn.close()
        return {"processed": 0, "failed": 0, "skipped": skipped, "elapsed_sec": 0.0}

    sem = asyncio.Semaphore(max(1, concurrency))
    processed = 0
    failed = 0
    pending_updates = []
    lock = asyncio.Lock()

    async def _worker(row: dict, img_path: Path):
        nonlocal processed, failed
        try:
            raw_jpg, mime = await asyncio.to_thread(_prepare_poster_jpeg, img_path)
            async with sem:
                desc = await vision_completion(raw_jpg, mime, _CAPTION_PROMPT, temperature=0.15, timeout_seconds=40.0)
            clean_desc = " ".join((desc or "").split()).strip(" \"'“”")
            if not clean_desc:
                raise ValueError("empty vlm caption")
            kind_cn = "竖版长图" if row["is_long_image"] else "宣传海报"
            full_caption = f"{kind_cn}（{row['width']}×{row['height']}）｜{_VLM_MARKER}{clean_desc[:120]}"
            async with lock:
                pending_updates.append((full_caption, row["id"]))
                processed += 1
                if len(pending_updates) >= 20:
                    conn.executemany("UPDATE material_posters SET caption = ? WHERE id = ?", pending_updates)
                    conn.commit()
                    pending_updates.clear()
                if processed % 20 == 0 or processed + failed == total:
                    elapsed = time.perf_counter() - t0
                    print(f"[{processed + failed}/{total}] ok={processed} fail={failed} elapsed={elapsed:.1f}s", flush=True)
        except Exception as exc:
            async with lock:
                failed += 1
                print(f"[FAIL] {row['filename']}: {type(exc).__name__}: {exc}", flush=True)

    await asyncio.gather(*(_worker(r, p) for r, p in todo))

    if pending_updates:
        conn.executemany("UPDATE material_posters SET caption = ? WHERE id = ?", pending_updates)
        conn.commit()
    conn.close()

    elapsed = round(time.perf_counter() - t0, 1)
    summary = {"processed": processed, "failed": failed, "skipped": skipped, "elapsed_sec": elapsed}
    print("Done:", summary, flush=True)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch-caption material posters with VLM.")
    parser.add_argument("--force", action="store_true", help="Re-caption posters that already have VLM captions.")
    parser.add_argument("--concurrency", type=int, default=6, help="Max concurrent VLM requests.")
    parser.add_argument("--limit", type=int, default=0, help="Optional cap on number of posters to process.")
    args = parser.parse_args()
    asyncio.run(run_captioning(force=args.force, concurrency=args.concurrency, limit=args.limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
