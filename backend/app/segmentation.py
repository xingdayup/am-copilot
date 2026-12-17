import json
import re
from typing import List, Literal


def classify_doc_type(title: str, content: str, article_title: str = "") -> str:
    """Classify a case row into document type."""
    if not title:
        title = ""
    if not content:
        content = ""
    if not article_title:
        article_title = ""
    if "社群top30问题视频集合" in article_title or "社群top30问题视频集合" in title:
        return "video_qa"
    if "[第1页]" in content:
        return "ppt"
    if "AM赋能案例" in title or "AM赋能案例" in article_title:
        return "am_report"
    if "ABO最佳实践案例" in title or "ABO最佳实践案例" in article_title:
        return "abo_report"
    if content.startswith("#") or "方案简介" in content:
        return "catalog"
    if not content or len(content) < 50:
        return "intro_only"
    return "other"


def split_report_by_sections(content: str) -> List[dict]:
    """Split AM/ABO report by numbered section headers like '01 ...', '02 ...'."""
    # Dot after the number is optional: real reports use both "01 领导人情况介绍"
    # and "1. 市场洞察". Require the number at line start to avoid mid-text hits.
    pattern = re.compile(r"(?:^|\n)\s*(0?\d)\s*[.．、]?\s*([一-龥A-Za-z][^\n]{1,38})\n")
    matches = list(pattern.finditer(content))
    if len(matches) < 2:
        return [{"index": "1", "title": "全文", "text": content}]
    sections = []
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
        sections.append({
            "index": m.group(1),
            "title": m.group(2).strip().replace("**", "").replace("*", ""),
            "text": content[start:end].strip()
        })
    return sections


def split_video_qa(title: str, intro: str, content: str) -> List[dict]:
    """Video QA: intro is the problem, content is the answer."""
    problem = intro.strip() or title.strip()
    return [{"index": "1", "title": problem, "text": f"问题：{problem}\n\n{content}"}]


def split_case(case: dict) -> List[dict]:
    """Split a cleaned case into one or more segments."""
    dt = case["doc_type"]
    content = case.get("content", "")
    intro = case.get("intro", "")
    if not content:
        # Intro-only cases still carry citable facts (e.g. "四张表：流程表…").
        # They enter the index as fact segments without experience extraction.
        if intro and len(intro) >= 40:
            return [{"index": "1", "title": case.get("title", ""), "text": intro}]
        return []
    if dt in ("am_report", "abo_report"):
        return split_report_by_sections(content)
    if dt == "video_qa":
        return split_video_qa(case["title"], intro, content)
    return []
