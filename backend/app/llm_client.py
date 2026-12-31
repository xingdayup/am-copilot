import asyncio
import json
import re
import ssl
from contextlib import asynccontextmanager
from typing import List, Optional, Tuple
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener, getproxies_environment

import httpx

from app.config import Gateway, get_settings


RETRY_ATTEMPTS = 2


def parse_llm_json(raw: str) -> dict:
    """Parse a JSON object returned by an LLM, stripping optional markdown code fences."""
    s = (raw or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    data = json.loads(s)
    if not isinstance(data, dict):
        raise ValueError("LLM JSON response is not an object")
    return data


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _gateway_request(gateway: Gateway, path, payload, timeout=35):
    """Send one JSON request over a certificate-verified HTTPS connection."""
    if not gateway.enabled:
        raise RuntimeError("model_offline")
    request = Request(
        gateway.base_url + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {gateway.api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    handlers = [HTTPSHandler(context=ssl.create_default_context()), _NoRedirect()]
    if not getproxies_environment().get("https"):
        # Windows 注册表中残留的本地代理常不可用；没有环境代理时直接连网关。
        handlers.insert(0, ProxyHandler({}))
    opener = build_opener(*handlers)
    with opener.open(request, timeout=timeout) as response:
        return json.load(response)


@asynccontextmanager
async def model_session():
    """Each request opens its own verified HTTPS connection; kept for existing callers."""
    yield


async def chat_completion(messages: List[dict], json_mode: bool = False, temperature: float = 0.3) -> str:
    gateway = get_settings().chat_gateway
    if not gateway.enabled:
        raise RuntimeError("model_offline")
    payload = {"model": gateway.model, "messages": messages, "temperature": temperature}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    last_error = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            data = await asyncio.to_thread(_gateway_request, gateway, "/chat/completions", payload, 35)
            return data["choices"][0]["message"]["content"]
        except Exception as exc:
            last_error = exc
            if attempt < RETRY_ATTEMPTS - 1:
                await asyncio.sleep(0.8 * (attempt + 1))
    raise last_error


async def chat_completion_stream(messages: List[dict], temperature: float = 0.3):
    """Stream chat completion deltas over a verified HTTPS SSE connection."""
    gateway = get_settings().chat_gateway
    if not gateway.enabled:
        raise RuntimeError("model_offline")
    payload = {"model": gateway.model, "messages": messages, "temperature": temperature, "stream": True}
    proxy = getproxies_environment().get("https") or None
    timeout = httpx.Timeout(connect=10.0, read=35.0, write=10.0, pool=10.0)
    async with httpx.AsyncClient(
        timeout=timeout,
        follow_redirects=False,
        proxy=proxy,
        trust_env=bool(proxy),
    ) as client:
        async with client.stream(
            "POST",
            gateway.base_url + "/chat/completions",
            headers={"Authorization": f"Bearer {gateway.api_key}", "Content-Type": "application/json"},
            json=payload,
        ) as response:
            response.raise_for_status()
            async for raw_line in response.aiter_lines():
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except ValueError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = (choices[0].get("delta") or {}).get("content")
                if delta:
                    yield delta


async def get_embedding(texts: List[str], timeout_seconds: float = 8.0) -> List[List[float]]:
    gateway = get_settings().embedding_gateway
    if not gateway.enabled:
        raise RuntimeError("model_offline")
    payload = {"model": gateway.model, "input": texts}
    data = await asyncio.to_thread(_gateway_request, gateway, "/embeddings", payload, timeout_seconds)
    rows = sorted(data["data"], key=lambda x: x["index"])
    if [r["index"] for r in rows] != list(range(len(texts))):
        raise ValueError("Embedding response does not match the inputs")
    vectors = [row["embedding"] for row in rows]
    if any(not isinstance(v, list) or not v or len(v) != len(vectors[0]) for v in vectors):
        raise ValueError("Invalid embedding dimensions")
    return vectors


async def vision_completion(
    image_bytes: bytes,
    mime_type: str,
    prompt: str,
    *,
    temperature: float = 0.2,
    timeout_seconds: float = 45.0,
) -> str:
    """Analyze a PPT slide image or poster using the optional VLM gateway (OpenAI-compatible vision API)."""
    import base64

    gateway = get_settings().vlm_gateway
    if not gateway.enabled:
        raise RuntimeError("vlm_offline")
    b64 = base64.b64encode(image_bytes).decode("ascii")
    payload = {
        "model": gateway.model,
        "temperature": temperature,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                ],
            }
        ],
    }
    data = await asyncio.to_thread(_gateway_request, gateway, "/chat/completions", payload, timeout_seconds)
    return (data["choices"][0]["message"]["content"] or "").strip()


async def rerank_documents(
    query: str,
    documents: List[str],
    *,
    top_n: Optional[int] = None,
    timeout_seconds: float = 10.0,
) -> List[Tuple[int, float]]:
    """Score candidate documents against query via dedicated /rerank cross-encoder API."""
    gateway = get_settings().rerank_gateway
    if not gateway.enabled or not documents:
        raise RuntimeError("rerank_offline")
    payload = {"model": gateway.model, "query": query, "documents": documents}
    if top_n is not None:
        payload["top_n"] = int(top_n)
    data = await asyncio.to_thread(_gateway_request, gateway, "/rerank", payload, timeout_seconds)
    results = data.get("results") or []
    ranked: List[Tuple[int, float]] = []
    for item in results:
        idx = item.get("index")
        score = item.get("relevance_score")
        if isinstance(idx, int) and 0 <= idx < len(documents) and isinstance(score, (int, float)):
            ranked.append((idx, float(score)))
    ranked.sort(key=lambda x: -x[1])
    return ranked
