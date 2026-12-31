"""Download Plan-B high-value CMS material assets into git-ignored backend/data/material_assets/{docs,picture}.

Plan B scope:
- docs/:    All unique DOCX, PDF, XLSX attachments (skip PPTX / video / audio).
- picture/: Only clearly named high-value posters / long infographics (skip unnamed decorative images).

Supports concurrency, safe Windows filenames, resume on re-run, and writes manifest.json.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List

import httpx

HIGH_VALUE_IMG_RE = re.compile(
    r"长图|海报|召集令|流程|指南|卖点|一图|课表|日程|目录|手册|攻略|方案|话术|对比|搭配|成分|功效|清单|折页|展架|倡议|开营|邀请",
    re.I,
)
DOC_EXTS = {"doc", "docx", "pdf", "xls", "xlsx"}
IMG_EXTS = {"jpg", "jpeg", "png", "jfif", "webp"}
INVALID_WIN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def _extract_ext(name: str, link: str) -> str:
    m = re.search(r"\.([a-z0-9]{2,5})(?:$|\?)", (name + " " + link).lower())
    return m.group(1) if m else ""


def _safe_filename(article_id: str, name: str, link: str, ext: str) -> str:
    url_hash = hashlib.sha1(link.encode("utf-8")).hexdigest()[:8]
    stem = Path(name).stem if name else "asset"
    stem = INVALID_WIN_CHARS.sub("_", stem).strip(" ._")
    stem = re.sub(r"\s+", "_", stem)[:56] or "asset"
    clean_ext = "jpg" if ext == "jfif" else ext
    return f"{article_id}_{url_hash}_{stem}.{clean_ext}"


def collect_plan_b_targets(db_path: Path) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    seen_urls = set()
    targets: List[Dict[str, Any]] = []

    for row in conn.execute("SELECT id, article_id, title, attachments FROM materials ORDER BY id ASC"):
        aid = str(row["article_id"] or row["id"])
        art_title = (row["title"] or "").strip()
        try:
            atts = json.loads(row["attachments"] or "[]")
        except Exception:
            continue
        for att in atts:
            name = str(att.get("name") or "").strip()
            link = str(att.get("link") or "").strip()
            if not link.startswith("http") or link in seen_urls:
                continue
            ext = _extract_ext(name, link)
            bucket = None
            if ext in DOC_EXTS:
                bucket = "docs"
            elif ext in IMG_EXTS and HIGH_VALUE_IMG_RE.search(name):
                bucket = "picture"
            if not bucket:
                continue
            seen_urls.add(link)
            targets.append({
                "bucket": bucket,
                "article_id": aid,
                "article_title": art_title,
                "attachment_name": name,
                "ext": ext,
                "url": link,
                "filename": _safe_filename(aid, name, link, ext),
            })
    conn.close()
    return targets


async def download_all(
    targets: List[Dict[str, Any]],
    out_root: Path,
    *,
    concurrency: int = 12,
    retries: int = 2,
) -> Dict[str, Any]:
    docs_dir = out_root / "docs"
    pic_dir = out_root / "picture"
    docs_dir.mkdir(parents=True, exist_ok=True)
    pic_dir.mkdir(parents=True, exist_ok=True)

    sem = asyncio.Semaphore(concurrency)
    results: List[Dict[str, Any]] = []
    counters = {"ok": 0, "skipped_existing": 0, "failed": 0, "docs_ok": 0, "picture_ok": 0, "total_bytes": 0}
    lock = asyncio.Lock()
    t0 = time.perf_counter()

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    }
    timeout = httpx.Timeout(connect=10.0, read=25.0, write=10.0, pool=15.0)

    async with httpx.AsyncClient(
        timeout=timeout,
        follow_redirects=True,
        headers=headers,
        trust_env=False,
    ) as client:

        async def fetch_one(item: Dict[str, Any]) -> Dict[str, Any]:
            dest = (docs_dir if item["bucket"] == "docs" else pic_dir) / item["filename"]
            rel_path = f"{item['bucket']}/{item['filename']}"
            if dest.exists() and dest.stat().st_size > 0:
                size = dest.stat().st_size
                async with lock:
                    counters["skipped_existing"] += 1
                    counters[f"{item['bucket']}_ok"] += 1
                    counters["total_bytes"] += size
                return {**item, "local_path": rel_path, "status": "existing", "bytes": size, "http_status": 200}

            last_err = ""
            http_status = 0
            async with sem:
                for attempt in range(retries + 1):
                    try:
                        resp = await client.get(item["url"])
                        http_status = resp.status_code
                        if resp.status_code == 200 and resp.content:
                            tmp = dest.with_suffix(dest.suffix + ".part")
                            tmp.write_bytes(resp.content)
                            tmp.replace(dest)
                            size = len(resp.content)
                            async with lock:
                                counters["ok"] += 1
                                counters[f"{item['bucket']}_ok"] += 1
                                counters["total_bytes"] += size
                                done = counters["ok"] + counters["skipped_existing"] + counters["failed"]
                                if done % 100 == 0 or done == len(targets):
                                    print(
                                        f"[{done}/{len(targets)}] ok={counters['ok']} existing={counters['skipped_existing']} "
                                        f"failed={counters['failed']} ({counters['total_bytes'] / 1048576:.1f} MB)",
                                        flush=True,
                                    )
                            return {
                                **item,
                                "local_path": rel_path,
                                "status": "downloaded",
                                "bytes": size,
                                "http_status": http_status,
                                "content_type": resp.headers.get("content-type", ""),
                            }
                        last_err = f"HTTP {resp.status_code}"
                        if resp.status_code in (401, 403, 404, 410):
                            break
                    except Exception as exc:
                        last_err = f"{type(exc).__name__}: {exc}"
                    if attempt < retries:
                        await asyncio.sleep(0.5 * (attempt + 1))

            async with lock:
                counters["failed"] += 1
                done = counters["ok"] + counters["skipped_existing"] + counters["failed"]
                if done % 100 == 0 or done == len(targets):
                    print(
                        f"[{done}/{len(targets)}] ok={counters['ok']} existing={counters['skipped_existing']} "
                        f"failed={counters['failed']}",
                        flush=True,
                    )
            return {
                **item,
                "local_path": "",
                "status": "failed",
                "bytes": 0,
                "http_status": http_status,
                "error": last_err[:200],
            }

        results = await asyncio.gather(*(fetch_one(t) for t in targets))

    elapsed = round(time.perf_counter() - t0, 2)
    summary = {
        "total_targets": len(targets),
        "downloaded": counters["ok"],
        "skipped_existing": counters["skipped_existing"],
        "failed": counters["failed"],
        "docs_ready": counters["docs_ok"],
        "picture_ready": counters["picture_ok"],
        "total_mb": round(counters["total_bytes"] / 1048576, 2),
        "elapsed_seconds": elapsed,
        "output_root": str(out_root),
    }
    manifest = {"summary": summary, "items": results}
    (out_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Download Plan B material assets (DOCX/PDF/XLSX + named posters).")
    parser.add_argument("--db", default="backend/data/am_copilot.sqlite3")
    parser.add_argument("--out", default="backend/data/material_assets")
    parser.add_argument("--concurrency", type=int, default=12)
    parser.add_argument("--limit", type=int, default=0, help="Optional cap for quick test runs")
    args = parser.parse_args()

    db_path = Path(args.db)
    out_root = Path(args.out)
    targets = collect_plan_b_targets(db_path)
    if args.limit > 0:
        targets = targets[: args.limit]
    docs_n = sum(1 for t in targets if t["bucket"] == "docs")
    pic_n = sum(1 for t in targets if t["bucket"] == "picture")
    print(f"Plan B targets: total={len(targets)} (docs={docs_n}, picture={pic_n}) -> {out_root}", flush=True)
    summary = asyncio.run(download_all(targets, out_root, concurrency=args.concurrency))
    print("=== SUMMARY ===", flush=True)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
