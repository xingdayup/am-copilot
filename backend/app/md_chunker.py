"""Standard Markdown-native chunker for both Case Track and Material Library Track.

Both tracks consume the exact same standardized `.md` format produced by `doc_preprocess.py`,
while applying track-appropriate chunking granularity:
- Case Track (`chunk_case_markdown`): two-tier chunks
  1) `segments` (400-700 chars, heading-aware + contextual prefix + overlap) for semantic retrieval & Wiki
  2) `passages` (<=150 chars, exact sentence spans via `knowledge._line_spans`) for verified citations
- Material Track (`chunk_material_markdown`): structure & locator-preserving chunks
  - PDF (`### 第 N 页`): keeps whole page <=600 chars, else sentence/paragraph split with 80-char overlap
  - DOCX (`## / ###` + paragraphs + tables): 350-600 chars with section heading context
  - XLSX (`### 表[Sheet]` + `- **第 N 行**：...`): row-intact chunks preserving exact sheet & row locator
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from app.doc_preprocess import parse_frontmatter
from app.knowledge import _line_spans, clean_source

_SENTENCE_END = re.compile(r"[。！？；!?;]")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_XLSX_ROW_RE = re.compile(r"^-\s+\*\*第\s*(\d+)\s*行\*\*[：:]\s*(.+)$")


def _split_long_paragraph(text: str, max_chars: int = 550, overlap: int = 80) -> List[str]:
    clean = text.strip()
    if len(clean) <= max_chars:
        return [clean] if clean else []
    out: List[str] = []
    start = 0
    size = len(clean)
    while start < size:
        end = min(start + max_chars, size)
        if end < size:
            matches = list(_SENTENCE_END.finditer(clean[start:end]))
            if matches and matches[-1].end() >= max(120, max_chars // 3):
                end = start + matches[-1].end()
        seg = clean[start:end].strip()
        if seg:
            out.append(seg)
        if end >= size:
            break
        start = max(start + 1, end - overlap)
    return out


def _aggregate_paragraphs(
    paragraphs: List[str],
    *,
    max_chars: int = 560,
    min_chars: int = 25,
    overlap: int = 80,
) -> List[str]:
    chunks: List[str] = []
    buf: List[str] = []
    buf_len = 0

    def flush() -> None:
        nonlocal buf, buf_len
        joined = "\n".join(buf).strip()
        if len(joined) >= min_chars:
            chunks.append(joined)
        buf = []
        buf_len = 0

    for raw in paragraphs:
        p = raw.strip()
        if not p:
            continue
        if len(p) > max_chars:
            flush()
            for sub in _split_long_paragraph(p, max_chars=max_chars, overlap=overlap):
                if len(sub) >= min_chars:
                    chunks.append(sub)
            continue
        if buf and buf_len + len(p) + 1 > max_chars:
            prev_tail = buf[-1]
            flush()
            if overlap > 0 and len(prev_tail) <= overlap + 40 and len(prev_tail) + len(p) + 1 <= max_chars:
                buf.append(prev_tail)
                buf_len = len(prev_tail)
        buf.append(p)
        buf_len += len(p) + 1

    flush()
    return chunks


def _parse_sections(body: str) -> List[Tuple[str, List[str]]]:
    """Split Markdown body into ordered `(heading_path, paragraphs)` sections."""
    sections: List[Tuple[str, List[str]]] = []
    h2 = ""
    current_heading = ""
    current_lines: List[str] = []

    def push() -> None:
        nonlocal current_lines
        if current_lines:
            paras = [p.strip() for p in "\n".join(current_lines).split("\n\n") if p.strip()]
            if paras:
                sections.append((current_heading or h2 or "正文", paras))
            current_lines = []

    for line in body.splitlines():
        m = _HEADING_RE.match(line)
        if m:
            lvl = len(m.group(1))
            title = m.group(2).strip()
            if lvl == 1:
                continue  # Skip top document title H1
            push()
            if lvl == 2:
                h2 = title
                current_heading = title
            else:
                current_heading = title
        else:
            current_lines.append(line)
    push()
    return sections


def chunk_case_markdown(
    md_text: str,
    *,
    segment_max_chars: int = 620,
    overlap: int = 80,
) -> Dict[str, Any]:
    """Produce two-tier case chunks (`segments` + `passages`) from standardized case Markdown."""
    meta, body = parse_frontmatter(md_text)
    title = str(meta.get("title") or meta.get("doc_id") or "")
    sections = _parse_sections(body)

    segments: List[Dict[str, Any]] = []
    passages: List[Dict[str, Any]] = []

    seg_idx = 0
    for heading, paras in sections:
        field = "intro" if heading == "简介" else "content"
        section_text = "\n\n".join(paras)

        # Tier 1: Coarse semantic segments (400-620 chars) with contextual prefix
        min_seg = 20 if field == "intro" else 40
        for chunk in _aggregate_paragraphs(paras, max_chars=segment_max_chars, min_chars=min_seg, overlap=overlap):
            prefix = f"[{title} > {heading}] " if title else f"[{heading}] "
            segments.append({
                "segment_index": seg_idx,
                "section": heading,
                "field": field,
                "text": chunk,
                "search_text": f"{prefix}{chunk}",
            })
            seg_idx += 1

        # Tier 2: Fine citation-grade passages (<=150 chars with exact character offsets)
        cleaned = clean_source(section_text, field)
        pos = 0
        for line in cleaned.splitlines(keepends=True):
            stripped = line.strip()
            if len(stripped) >= 18:
                lead = len(line) - len(line.lstrip())
                for s_off, e_off in _line_spans(stripped):
                    excerpt = stripped[s_off:e_off].strip()
                    if len(excerpt) >= 18:
                        passages.append({
                            "field": field,
                            "section": heading,
                            "offset": pos + lead + s_off,
                            "text": excerpt,
                        })
            pos += len(line)

    return {"meta": meta, "segments": segments, "passages": passages}


def chunk_material_markdown(
    md_text: str,
    *,
    max_chunks: int = 80,
) -> Tuple[Dict[str, Any], List[Tuple[str, str]]]:
    """Produce locator-preserving `(locator, text)` chunks from standardized material Markdown."""
    meta, body = parse_frontmatter(md_text)
    ext = str(meta.get("ext") or "").lower()
    sections = _parse_sections(body)
    out: List[Tuple[str, str]] = []

    if ext == "xlsx":
        for heading, paras in sections:
            sheet_label = heading if heading.startswith("表[") else f"表[{heading}]"
            for para in paras:
                for line in para.splitlines():
                    m = _XLSX_ROW_RE.match(line.strip())
                    if m:
                        row_no, content = m.group(1), m.group(2).strip()
                        if len(content) >= 16:
                            out.append((f"{sheet_label} 第 {row_no} 行", content[:520]))
                    elif len(line.strip()) >= 20:
                        out.append((sheet_label, line.strip()[:520]))
                    if len(out) >= max_chunks:
                        return meta, out
        return meta, out

    if ext == "pdf":
        for heading, paras in sections:
            page_loc = heading if heading.startswith("第 ") else "正文"
            joined = "\n".join(paras).strip()
            if len(joined) < 25:
                continue
            if len(joined) <= 600:
                out.append((page_loc, joined))
            else:
                for seg in _aggregate_paragraphs(paras, max_chars=520, min_chars=25, overlap=80)[:4]:
                    out.append((page_loc, seg))
                    if len(out) >= max_chunks:
                        return meta, out
            if len(out) >= max_chunks:
                return meta, out
        return meta, out

    # Default (DOCX / MD / TXT): heading-aware aggregation with contextual header
    para_counter = 0
    for heading, paras in sections:
        if heading.startswith("表格 "):
            tbl_text = "\n".join(paras).strip()
            if len(tbl_text) >= 25:
                out.append((heading, tbl_text[:600]))
                if len(out) >= max_chunks:
                    return meta, out
            continue

        segs = _aggregate_paragraphs(paras, max_chars=520, min_chars=25, overlap=60)
        for seg in segs:
            para_counter += 1
            if heading and heading not in ("正文", "附表"):
                loc = f"{heading[:24]} · 第 {para_counter} 段"
                text_out = f"【{heading}】\n{seg}" if not seg.startswith(heading) else seg
            else:
                loc = f"正文第 {para_counter} 段"
                text_out = seg
            out.append((loc, text_out[:600]))
            if len(out) >= max_chunks:
                return meta, out

    return meta, out
