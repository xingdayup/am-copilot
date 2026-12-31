"""Unified Document-to-Markdown preprocessing funnel.

Standardizes heterogeneous sources (case.csv rows, PDF, DOCX, XLSX, PPTX) into a single
human-readable Markdown (.md) representation with YAML frontmatter and structured headings.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pymupdf
from docx import Document as DocxDocument
from openpyxl import load_workbook

QUIZ_SKIP_RE = re.compile(r"选择题|题库|测试题|考试|答题", re.I)
_ILLEGAL_WIN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_MULTI_SPACE = re.compile(r"[ \t]+")
_MULTI_BLANK = re.compile(r"\n{3,}")


def safe_md_filename(prefix: str, title: str, fallback: str = "doc", max_title_len: int = 44) -> str:
    """Build a clean, Windows-safe, human-readable .md filename."""
    stem = _ILLEGAL_WIN_CHARS.sub("_", (title or "").strip()).strip(" ._")
    stem = re.sub(r"\s+", "_", stem)
    if not stem:
        stem = fallback
    if len(stem) > max_title_len:
        stem = stem[:max_title_len].rstrip(" ._")
    return f"{prefix}_{stem}.md" if prefix else f"{stem}.md"


def _yaml_scalar(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, (list, dict)):
        return json.dumps(val, ensure_ascii=False)
    s = str(val if val is not None else "").replace("\r", " ").replace("\n", " ").strip()
    if not s or any(ch in s for ch in (":", "#", "[", "]", "{", "}", '"', "'", "\t")) or s.startswith(("-", "?", "!", "@", "`", "*")):
        return json.dumps(s, ensure_ascii=False)
    return s


def format_frontmatter(meta: Dict[str, Any]) -> str:
    lines = ["---"]
    for k, v in meta.items():
        if v is None:
            continue
        lines.append(f"{k}: {_yaml_scalar(v)}")
    lines.append("---")
    return "\n".join(lines)


def parse_frontmatter(md_text: str) -> Tuple[Dict[str, Any], str]:
    """Parse YAML-style frontmatter produced by format_frontmatter()."""
    text = (md_text or "").lstrip("\ufeff")
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return {}, text
    lines = text.splitlines()
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, text

    meta: Dict[str, Any] = {}
    for line in lines[1:end_idx]:
        if ":" not in line:
            continue
        key, raw_val = line.split(":", 1)
        key = key.strip()
        val = raw_val.strip()
        if not key:
            continue
        if val in ("true", "false"):
            meta[key] = (val == "true")
        elif val.startswith(("[", "{", '"')):
            try:
                meta[key] = json.loads(val)
            except Exception:
                meta[key] = val.strip('"')
        elif re.fullmatch(r"-?\d+", val):
            meta[key] = int(val)
        else:
            meta[key] = val
    body = "\n".join(lines[end_idx + 1 :]).lstrip("\r\n")
    return meta, body


def _clean_text(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [_MULTI_SPACE.sub(" ", ln).strip() for ln in text.split("\n")]
    return _MULTI_BLANK.sub("\n\n", "\n".join(lines)).strip()


def case_row_to_markdown(case: Dict[str, Any]) -> str:
    """Standardize a case.csv record into structured Markdown with YAML frontmatter."""
    meta = {
        "track": "case",
        "source": "case_csv",
        "doc_id": case.get("id", ""),
        "title": case.get("title", ""),
        "leader": case.get("leader", ""),
        "leaders": case.get("leaders") or [],
        "city": case.get("city", ""),
        "city_tier": case.get("city_tier", ""),
        "rank": case.get("rank_current", ""),
        "doc_type": case.get("doc_type", ""),
        "article_title": case.get("article_title", ""),
        "has_full_text": bool(case.get("has_full_text")),
    }
    parts = [format_frontmatter(meta), "", f"# {case.get('title') or case.get('id') or '未命名案例'}"]
    intro = _clean_text(case.get("intro") or "")
    content = _clean_text(case.get("content") or "")
    if intro:
        parts.extend(["", "## 简介", "", intro])
    if content:
        parts.extend(["", "## 正文", "", content])
    return "\n".join(parts).rstrip() + "\n"


def pdf_to_markdown(path: Path, meta: Dict[str, Any], *, max_pages: int = 80) -> Tuple[str, bool]:
    """Convert a PDF into page-anchored Markdown (`### 第 N 页`). Returns (md, is_scan)."""
    doc = pymupdf.open(str(path))
    pages_md: List[str] = []
    total_chars = 0
    pages_checked = min(len(doc), max_pages)
    try:
        for idx in range(pages_checked):
            raw = _clean_text(doc[idx].get_text("text") or "")
            total_chars += len(raw)
            if len(raw) < 15:
                continue
            pages_md.append(f"### 第 {idx + 1} 页\n\n{raw}")
    finally:
        doc.close()

    is_scan = pages_checked > 0 and (total_chars / pages_checked) < 25
    full_meta = {**meta, "ext": "pdf", "page_count": pages_checked}
    title = meta.get("title") or meta.get("asset_name") or path.stem
    parts = [format_frontmatter(full_meta), "", f"# {title}", "", "## 正文"]
    if pages_md:
        parts.extend(["", "\n\n".join(pages_md)])
    return "\n".join(parts).rstrip() + "\n", is_scan


def _docx_heading_level(style_name: str) -> int:
    m = re.search(r"(?:heading|标题)\s*(\d)", (style_name or "").lower())
    if not m:
        return 0
    return min(4, max(1, int(m.group(1))))


def docx_to_markdown(path: Path, meta: Dict[str, Any]) -> str:
    """Convert a DOCX into heading-preserving Markdown with tables rendered cleanly."""
    doc = DocxDocument(str(path))
    blocks: List[str] = []
    for p in doc.paragraphs:
        txt = _clean_text(p.text or "")
        if not txt:
            continue
        lvl = _docx_heading_level(getattr(p.style, "name", ""))
        if lvl > 0 and len(txt) <= 80:
            hashes = "#" * min(4, lvl + 1)  # H1->##, H2->###, H3->####
            blocks.append(f"{hashes} {txt}")
        else:
            blocks.append(txt)

    tables_md: List[str] = []
    for t_idx, table in enumerate(doc.tables[:15], 1):
        rows = []
        for r in table.rows:
            cells = [_MULTI_SPACE.sub(" ", (c.text or "").replace("\n", " ").strip()) for c in r.cells]
            if any(cells):
                rows.append(cells)
        if not rows:
            continue
        width = max(len(r) for r in rows)
        norm = [r + [""] * (width - len(r)) for r in rows]
        md_tbl = [
            f"### 表格 {t_idx}",
            "",
            "| " + " | ".join(norm[0]) + " |",
            "| " + " | ".join(["---"] * width) + " |",
        ]
        for row in norm[1:40]:
            md_tbl.append("| " + " | ".join(row) + " |")
        tables_md.append("\n".join(md_tbl))

    full_meta = {**meta, "ext": "docx"}
    title = meta.get("title") or meta.get("asset_name") or path.stem
    parts = [format_frontmatter(full_meta), "", f"# {title}", "", "## 正文"]
    if blocks:
        parts.extend(["", "\n\n".join(blocks)])
    if tables_md:
        parts.extend(["", "## 附表", "", "\n\n".join(tables_md)])
    return "\n".join(parts).rstrip() + "\n"


def xlsx_to_markdown(path: Path, meta: Dict[str, Any], *, max_sheets: int = 8, max_rows_per_sheet: int = 200) -> str:
    """Convert an XLSX workbook into row-anchored Markdown (`### 表[Sheet]` + `- **第 N 行**：...`)."""
    wb = load_workbook(str(path), read_only=True, data_only=True)
    sheet_blocks: List[str] = []
    try:
        for sname in wb.sheetnames[:max_sheets]:
            ws = wb[sname]
            headers: List[str] = []
            lines: List[str] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=True), 1):
                vals = [_MULTI_SPACE.sub(" ", str(c if c is not None else "").replace("\n", " ").strip()) for c in row[:12]]
                if not any(vals):
                    continue
                if not headers and r_idx <= 3:
                    headers = vals
                    continue
                pairs = []
                for ci, val in enumerate(vals):
                    if not val:
                        continue
                    h = headers[ci] if ci < len(headers) and headers[ci] else ""
                    pairs.append(f"{h}：{val}" if h and len(h) <= 18 else val)
                line = " ｜ ".join(pairs)
                if len(line) >= 12:
                    lines.append(f"- **第 {r_idx} 行**：{line}")
                if len(lines) >= max_rows_per_sheet:
                    break
            if lines:
                sheet_blocks.append(f"### 表[{sname}]\n\n" + "\n".join(lines))
    finally:
        wb.close()

    full_meta = {**meta, "ext": "xlsx"}
    title = meta.get("title") or meta.get("asset_name") or path.stem
    parts = [format_frontmatter(full_meta), "", f"# {title}", "", "## 正文"]
    if sheet_blocks:
        parts.extend(["", "\n\n".join(sheet_blocks)])
    return "\n".join(parts).rstrip() + "\n"


def file_to_markdown(path: Path, meta: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """Unified file-to-Markdown dispatcher for PDF / DOCX / XLSX / TXT / MD."""
    ext = path.suffix.lower().lstrip(".")
    info: Dict[str, Any] = {"ext": ext, "is_scan": False, "empty": False}
    if ext == "pdf":
        md, is_scan = pdf_to_markdown(path, meta)
        info["is_scan"] = is_scan
    elif ext == "docx":
        md = docx_to_markdown(path, meta)
    elif ext == "xlsx":
        md = xlsx_to_markdown(path, meta)
    elif ext in ("md", "txt"):
        raw = _clean_text(path.read_text(encoding="utf-8", errors="ignore"))
        full_meta = {**meta, "ext": ext}
        title = meta.get("title") or meta.get("asset_name") or path.stem
        md = f"{format_frontmatter(full_meta)}\n\n# {title}\n\n## 正文\n\n{raw}\n"
    else:
        raise ValueError(f"Unsupported file format for Markdown preprocessing: .{ext}")

    _, body = parse_frontmatter(md)
    plain = re.sub(r"^#+\s+.*$", "", body, flags=re.M).strip()
    info["empty"] = len(plain) < 25
    return md, info
