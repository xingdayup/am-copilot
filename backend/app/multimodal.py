"""Multimodal PPTX & Image parsing with optional VLM vision analysis and SQLite media attachment."""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.config import get_settings
from app.database import ensure_case_media_table, get_conn, get_db_path
from app.llm_client import vision_completion

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_PPT_IMAGES = 8
MIN_IMAGE_EDGE = 120
STAGING_TTL_SECONDS = 7200

_TOKEN_RE = re.compile(r"^[a-f0-9]{12,32}$")
_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,96}$")
_CASE_ID_RE = re.compile(r"^CASE[A-Z0-9]{4,24}$")

_PPT_IMAGE_PROMPT = (
    "你是安利业务赋能顾问（AM Copilot）的视觉解析器。请精准读取这张 PPT 幻灯片配图/图表/流程图中的业务信息：\n"
    "1. 提取图中所有关键文字、数字指标、流程步骤或表格结论；\n"
    "2. 说明核心业务场景（如读书会、营养早餐、大小群承接、体测转化、骨干培养等）与可迁移做法；\n"
    "3. 只陈述图中真实可见的内容，严禁编造不存在的人物、城市、职级或业绩数据。\n"
    "输出一段简洁清晰的中文要点（80–220 字，不要输出套话或开场白）。"
)

_POSTER_IMAGE_PROMPT = (
    "你是安利业务赋能顾问（AM Copilot）的视觉解析器。请把这张活动海报 / 复盘截图 / 课件照片解析成一份结构化的可入库案例草稿：\n"
    "1. 首行写简洁标题；\n"
    "2. 若图中明确出现领导人姓名、属地城市、PF 职级或活动日期，如实列出（未出现则不要猜测）；\n"
    "3. 完整提炼图中的核心痛点、实操步骤、互动机制、产品搭配或复盘要点；\n"
    "4. 只依据图中真实可见内容，严禁编造。\n"
    "输出纯中文结构化文本（120–450 字）。"
)


def _media_root() -> Path:
    root = Path(get_db_path()).parent / "media"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _staging_root() -> Path:
    root = _media_root() / "_staging"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _cleanup_expired_staging() -> None:
    root = _staging_root()
    now = time.time()
    for child in root.iterdir():
        if not child.is_dir():
            continue
        try:
            if now - child.stat().st_mtime > STAGING_TTL_SECONDS:
                shutil.rmtree(child, ignore_errors=True)
        except OSError:
            pass


def _normalize_image(raw_bytes: bytes) -> Tuple[bytes, str, str, int, int]:
    """Validate and normalize an image (resize huge photos cleanly to <=1600px max edge for VLM & web preview)."""
    with Image.open(io.BytesIO(raw_bytes)) as img:
        img.load()
        fmt = (img.format or "PNG").upper()
        w, h = img.size
        if max(w, h) > 1600:
            img.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            w, h = img.size
        buf = io.BytesIO()
        if fmt in ("JPEG", "JPG"):
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.save(buf, format="JPEG", quality=86, optimize=True)
            return buf.getvalue(), "image/jpeg", "jpg", w, h
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue(), "image/png", "png", w, h


def _format_table_markdown(table) -> str:
    rows: List[List[str]] = []
    for row in table.rows:
        cells = [re.sub(r"\s+", " ", (cell.text or "").strip()).replace("|", "｜") for cell in row.cells]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""
    col_n = max(len(r) for r in rows)
    padded = [r + [""] * (col_n - len(r)) for r in rows]
    lines = ["| " + " | ".join(padded[0]) + " |"]
    lines.append("| " + " | ".join(["---"] * col_n) + " |")
    for r in padded[1:]:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def _iter_shape_pictures(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            yield shape
        elif shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_shape_pictures(shape.shapes)


def _iter_shape_texts(shapes) -> Tuple[List[str], List[str]]:
    texts: List[str] = []
    tables: List[str] = []
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            sub_t, sub_tb = _iter_shape_texts(shape.shapes)
            texts.extend(sub_t)
            tables.extend(sub_tb)
            continue
        if shape.has_text_frame:
            lines = [p.text.strip() for p in shape.text_frame.paragraphs if p.text and p.text.strip()]
            if lines:
                texts.append("\n".join(lines))
        if shape.has_table:
            md = _format_table_markdown(shape.table)
            if md:
                tables.append(md)
    return texts, tables


async def _analyze_image(
    image_bytes: bytes,
    mime_type: str,
    prompt: str,
    *,
    context_hint: str = "",
) -> Tuple[str, bool]:
    """Call optional VLM gateway; return (caption, vlm_used)."""
    if not get_settings().vlm_gateway.enabled:
        return "", False
    full_prompt = prompt + (f"\n当前文件/页面上下文：{context_hint[:240]}" if context_hint else "")
    try:
        desc = await vision_completion(image_bytes, mime_type, full_prompt, temperature=0.2, timeout_seconds=45.0)
        if desc:
            return desc.strip(), True
    except Exception:
        pass
    return "", False


async def parse_pptx_bytes(filename: str, raw_bytes: bytes) -> Dict[str, Any]:
    """Parse PPTX slides: text frames, Markdown tables, speaker notes, and deduplicated slide images (+ optional VLM)."""
    prs = Presentation(io.BytesIO(raw_bytes))
    _cleanup_expired_staging()
    token = uuid.uuid4().hex[:16]
    stage_dir = _staging_root() / token
    stage_dir.mkdir(parents=True, exist_ok=True)

    stem = Path(filename).stem.strip() or "PPT复盘案例"
    slide_blocks: List[str] = [stem]
    staged_images: List[Dict[str, Any]] = []
    seen_hashes = set()
    table_count = 0
    vlm_parsed_count = 0

    for idx, slide in enumerate(prs.slides, 1):
        texts, tables = _iter_shape_texts(slide.shapes)
        table_count += len(tables)

        notes_text = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_text = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes_text = ""

        slide_img_notes: List[str] = []
        for pic_idx, pic in enumerate(_iter_shape_pictures(slide.shapes), 1):
            if len(staged_images) >= MAX_PPT_IMAGES:
                break
            try:
                blob = pic.image.blob
            except Exception:
                continue
            if not blob:
                continue
            digest = hashlib.sha256(blob).hexdigest()
            if digest in seen_hashes:
                continue  # Deduplicate repeated master-slide logos/backgrounds
            try:
                norm_bytes, mime, ext, w, h = _normalize_image(blob)
            except Exception:
                continue
            if w < MIN_IMAGE_EDGE or h < MIN_IMAGE_EDGE:
                continue  # Skip tiny icons/bullets
            seen_hashes.add(digest)

            img_name = f"slide_{idx:02d}_img_{pic_idx:02d}.{ext}"
            (stage_dir / img_name).write_bytes(norm_bytes)
            ctx_hint = f"{stem} 第{idx}页 " + " ".join(texts[:2])[:140]
            caption, used_vlm = await _analyze_image(norm_bytes, mime, _PPT_IMAGE_PROMPT, context_hint=ctx_hint)
            if used_vlm:
                vlm_parsed_count += 1
                slide_img_notes.append(f"[第{idx}页配图解析] {caption}")
            else:
                caption = f"第 {idx} 页原图（{w}×{h}），已保存供原文核对"
            staged_images.append({
                "filename": img_name,
                "mime_type": mime,
                "page_no": idx,
                "width": w,
                "height": h,
                "caption": caption,
                "vlm_used": used_vlm,
                "source_kind": "ppt_slide_image",
                "preview_url": f"/api/media/staging/{token}/{img_name}",
            })

        parts: List[str] = []
        if texts:
            parts.append("\n".join(texts))
        for t_idx, md_tbl in enumerate(tables, 1):
            parts.append(f"[表格 {t_idx}]\n{md_tbl}")
        if notes_text:
            parts.append(f"[演讲者备注] {notes_text}")
        if slide_img_notes:
            parts.extend(slide_img_notes)

        if parts:
            slide_blocks.append(f"[第{idx}页]\n" + "\n\n".join(parts))

    if staged_images:
        (stage_dir / "manifest.json").write_text(json.dumps(staged_images, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        shutil.rmtree(stage_dir, ignore_errors=True)
        token = ""

    raw_text = "\n\n".join(slide_blocks).strip()
    if len(raw_text) < 20 and not staged_images:
        raise ValueError("PPT 中未提取到有效文字或图片，请检查文件是否为空")

    return {
        "file_kind": "pptx",
        "filename": filename,
        "raw_text": raw_text,
        "media_token": token or None,
        "images": staged_images,
        "stats": {
            "slide_count": len(prs.slides),
            "table_count": table_count,
            "image_count": len(staged_images),
            "vlm_parsed_count": vlm_parsed_count,
            "vlm_enabled": get_settings().vlm_gateway.enabled,
        },
    }


async def parse_image_bytes(filename: str, raw_bytes: bytes) -> Dict[str, Any]:
    """Parse an uploaded poster, slide photo, or whiteboard screenshot (+ optional VLM transcription)."""
    try:
        norm_bytes, mime, ext, w, h = _normalize_image(raw_bytes)
    except Exception as exc:
        raise ValueError(f"无法读取图片文件：{exc}") from exc

    _cleanup_expired_staging()
    token = uuid.uuid4().hex[:16]
    stage_dir = _staging_root() / token
    stage_dir.mkdir(parents=True, exist_ok=True)
    img_name = f"poster_01.{ext}"
    (stage_dir / img_name).write_bytes(norm_bytes)

    stem = Path(filename).stem.strip() or "图片案例素材"
    caption, used_vlm = await _analyze_image(norm_bytes, mime, _POSTER_IMAGE_PROMPT, context_hint=stem)

    if used_vlm:
        raw_text = caption
        img_caption = caption[:180]
    else:
        orient = "横版" if w >= h else "竖版"
        img_caption = f"{stem}（{orient} {w}×{h}，已保存原图；配置 VLM 后可自动识别图中文字与图表）"
        raw_text = (
            f"{stem}\n\n"
            f"【已保留视觉原图】{filename}（{orient} {w}×{h}）\n"
            "【待补充案例说明】当前未启用视觉大模型（VLM），已为你保存原始图片附件。请在此补充图中核心活动主题、领导人/属地信息及具体实操做法（满 50 字即可预览入库），入库后原图将随案例一起展示。"
        )

    staged = [
        {
            "filename": img_name,
            "mime_type": mime,
            "page_no": 1,
            "width": w,
            "height": h,
            "caption": img_caption,
            "vlm_used": used_vlm,
            "source_kind": "poster_image",
            "preview_url": f"/api/media/staging/{token}/{img_name}",
        }
    ]
    (stage_dir / "manifest.json").write_text(json.dumps(staged, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "file_kind": "image",
        "filename": filename,
        "raw_text": raw_text,
        "media_token": token,
        "images": staged,
        "stats": {
            "slide_count": 1,
            "table_count": 0,
            "image_count": 1,
            "vlm_parsed_count": 1 if used_vlm else 0,
            "vlm_enabled": get_settings().vlm_gateway.enabled,
        },
    }


async def parse_multimodal_upload(filename: str, raw_bytes: bytes) -> Dict[str, Any]:
    if not raw_bytes:
        raise ValueError("上传文件为空")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("文件不能超过 15 MB")
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext == "pptx":
        return await parse_pptx_bytes(filename, raw_bytes)
    if ext in ("png", "jpg", "jpeg", "webp"):
        return await parse_image_bytes(filename, raw_bytes)
    raise ValueError("后端多模态解析仅支持 .pptx / .png / .jpg / .jpeg / .webp 文件")


def attach_staged_media(case_id: str, media_token: Optional[str]) -> List[Dict[str, Any]]:
    """Move staged images into permanent `<db_dir>/media/<case_id>/` and record rows in SQLite `case_media`."""
    if not media_token or not _TOKEN_RE.match(media_token.strip()):
        return []
    cid = case_id.strip().upper()
    if not _CASE_ID_RE.match(cid):
        return []
    stage_dir = _staging_root() / media_token.strip()
    manifest_path = stage_dir / "manifest.json"
    if not manifest_path.exists():
        return []
    try:
        items = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return []

    dest_dir = _media_root() / cid
    dest_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    saved: List[Dict[str, Any]] = []

    with get_conn() as conn:
        ensure_case_media_table(conn)
        for item in items:
            fname = str(item.get("filename") or "")
            if not _SAFE_FILENAME_RE.match(fname):
                continue
            src_file = stage_dir / fname
            if not src_file.exists():
                continue
            dst_file = dest_dir / fname
            shutil.copy2(src_file, dst_file)
            conn.execute(
                """INSERT INTO case_media
                   (case_id, filename, mime_type, page_no, width, height, caption, source_kind, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    cid,
                    fname,
                    str(item.get("mime_type") or "image/png"),
                    int(item.get("page_no") or 0),
                    int(item.get("width") or 0),
                    int(item.get("height") or 0),
                    str(item.get("caption") or "")[:400],
                    str(item.get("source_kind") or "image"),
                    now,
                ),
            )
            saved.append({
                "filename": fname,
                "mime_type": str(item.get("mime_type") or "image/png"),
                "page_no": int(item.get("page_no") or 0),
                "width": int(item.get("width") or 0),
                "height": int(item.get("height") or 0),
                "caption": str(item.get("caption") or "")[:400],
                "source_kind": str(item.get("source_kind") or "image"),
                "url": f"/api/cases/{cid}/media/{fname}",
            })
        conn.commit()

    shutil.rmtree(stage_dir, ignore_errors=True)
    return saved


def list_case_media(case_id: str) -> List[Dict[str, Any]]:
    cid = case_id.strip().upper()
    with get_conn() as conn:
        ensure_case_media_table(conn)
        rows = conn.execute(
            """SELECT id, filename, mime_type, page_no, width, height, caption, source_kind, created_at
               FROM case_media WHERE case_id = ? ORDER BY page_no ASC, id ASC""",
            (cid,),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "filename": r["filename"],
            "mime_type": r["mime_type"],
            "page_no": int(r["page_no"] or 0),
            "width": int(r["width"] or 0),
            "height": int(r["height"] or 0),
            "caption": r["caption"] or "",
            "source_kind": r["source_kind"] or "image",
            "url": f"/api/cases/{cid}/media/{r['filename']}",
        }
        for r in rows
    ]


def resolve_staging_media_path(token: str, filename: str) -> Optional[Path]:
    if not _TOKEN_RE.match(token or "") or not _SAFE_FILENAME_RE.match(filename or ""):
        return None
    p = (_staging_root() / token / filename).resolve()
    try:
        p.relative_to(_staging_root().resolve())
    except ValueError:
        return None
    return p if p.is_file() else None


def resolve_case_media_path(case_id: str, filename: str) -> Optional[Path]:
    cid = (case_id or "").strip().upper()
    if not _CASE_ID_RE.match(cid) or not _SAFE_FILENAME_RE.match(filename or ""):
        return None
    p = (_media_root() / cid / filename).resolve()
    try:
        p.relative_to(_media_root().resolve())
    except ValueError:
        return None
    return p if p.is_file() else None
