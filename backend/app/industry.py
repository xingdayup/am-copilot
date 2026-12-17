"""Optional public references. No free-form question or internal evidence leaves this gate."""
import asyncio
import re
from urllib.parse import urlsplit

import httpx

from app.config import get_settings

REQUEST = re.compile("外网|外搜|网上搜|互联网搜索|联网|外部行业|公开行业|行业趋势|最新玩法")
BLOCK = re.compile(r"(?:不|别|禁止|无需|避免|勿).{0,5}(?:联网|外搜|外网|外部|行业|公开)|仅限内部|只查内部|安利|老师|领导人|职级|制度|市场编号|"
                   r"健康焕龄|纽崔莱|雅姿|长客会|CASE|ABO|PF\d|[0-9]{5,}|@", re.I)
# The request is always a constant chosen locally, with no interpolation or model-written text.
TOPICS = (
    ("企微|企业微信", "企业微信 社群运营 用户留存 行业实践"),
    ("年轻人|青年|90后", "青年消费行为 行业研究"),
    ("读书会", "读书会 社群参与 组织方法"),
    ("社群", "社群运营 用户留存 行业实践"),
)


async def _request(query, key):
    async with httpx.AsyncClient(timeout=5, follow_redirects=False) as client:
        response = await client.post("https://api.bochaai.com/v1/web-search",
                                     headers={"Authorization": "Bearer " + key},
                                     json={"query": query, "freshness": "oneYear", "summary": False, "count": 3})
        response.raise_for_status()
        return response.json()


def references(raw):
    if not isinstance(raw, dict):
        return []
    data = raw.get("data", raw)
    pages = data.get("webPages") if isinstance(data, dict) else None
    values = pages.get("value") if isinstance(pages, dict) else None
    if not isinstance(values, list):
        return []
    result = []
    for page in values[:3]:
        if not isinstance(page, dict):
            continue
        url, title = page.get("url"), page.get("name")
        if not isinstance(title, str) or not isinstance(url, str) or not re.fullmatch(
                r"https://[a-zA-Z0-9.-]+\.[A-Za-z]{2,}(?:/[^\s\[\]<>\\]*)?", url):
            continue
        if re.search(r"CASE\d|\[CMS|原文依据|[\x00-\x1f<>#*\[\]]", title, re.I) or not title.strip():
            continue
        date = str(page.get("datePublished") or "")[:10]
        result.append({"url": url, "site": urlsplit(url).hostname, "title": title.strip()[:90],
                       "date": date if re.fullmatch(r"\d{4}-\d\d-\d\d", date) else "发布日期待核"})
    return result


async def industry_section(plan, calls):
    """Return a standalone section after the internal answer, never as a model input."""
    query, hf = plan["query"], plan["hard_filters"]
    if not REQUEST.search(query):
        return ""
    public = next((text for pattern, text in TOPICS if re.search(pattern, query)), "")
    cfg = get_settings()
    if (not public or plan["intent"] not in ("topic", "advise") or BLOCK.search(query)
            or any(hf.get(k) for k in ("person_name", "people", "case_ids", "city", "city_tier", "rank", "cross_source"))
            or cfg.offline or not cfg.bocha_api_key or not cfg.enable_web_search):
        return "本次只检索内部资料，未核实外部信息。"
    call = {"tool": "web_search", "params": {"query": public, "timeout_seconds": 5}}
    calls.append(call)
    try:
        pages = references(await asyncio.wait_for(_request(public, cfg.bocha_api_key), timeout=5))
    except (asyncio.TimeoutError, TimeoutError, httpx.HTTPError, ValueError, OSError) as exc:
        call["error"] = type(exc).__name__
        return "外部检索超时或不可用，已停止外搜。本次只检索内部资料。"
    call["result"] = pages
    if not pages:
        return "外部检索没有可核实的网页，已停止外搜。"
    return "\n\n".join(["## 外部行业参考", "公开网页仅供拓展思路，不能证明内部案例或公司政策。请核对原页及日期。"] +
                       [f"{i}. {p['title']}（{p['site']}，{p['date']}）\n{p['url']}"
                        for i, p in enumerate(pages, 1)])
