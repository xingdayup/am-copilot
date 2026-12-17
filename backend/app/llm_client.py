import asyncio
import json
import ssl
from contextlib import asynccontextmanager
from typing import List
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener, getproxies_environment

from app.config import get_settings


RETRY_ATTEMPTS = 2


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _gateway_request(path, payload, timeout=35):
    """Send one JSON request over a certificate-verified HTTPS connection."""
    settings = get_settings()
    if not settings.online:
        raise RuntimeError("model_offline")
    base = urlsplit(settings.deepseek_base_url)
    if base.scheme != "https" or not base.hostname or base.username is not None or base.query or base.fragment:
        raise ValueError("模型网关地址必须是不含凭证的 HTTPS URL")
    request = Request(
        settings.deepseek_base_url.rstrip("/") + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {settings.deepseek_api_key}", "Content-Type": "application/json"},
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
    settings = get_settings()
    if not settings.online:
        raise RuntimeError("model_offline")
    payload = {"model": settings.llm_model, "messages": messages, "temperature": temperature}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    last_error = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            data = await asyncio.to_thread(_gateway_request, "/chat/completions", payload, 35)
            return data["choices"][0]["message"]["content"]
        except Exception as exc:
            last_error = exc
            if attempt < RETRY_ATTEMPTS - 1:
                await asyncio.sleep(0.8 * (attempt + 1))
    raise last_error


async def chat_completion_stream(messages: List[dict], temperature: float = 0.3):
    """Yield the complete answer as one delta; current UI buffers the validated answer anyway."""
    answer = await chat_completion(messages, temperature=temperature)
    if answer:
        yield answer


async def get_embedding(texts: List[str], timeout_seconds: float = 8.0) -> List[List[float]]:
    settings = get_settings()
    if not settings.online:
        raise RuntimeError("model_offline")
    payload = {"model": settings.embedding_model, "input": texts}
    data = await asyncio.to_thread(_gateway_request, "/embeddings", payload, timeout_seconds)
    rows = sorted(data["data"], key=lambda x: x["index"])
    return [row["embedding"] for row in rows]
