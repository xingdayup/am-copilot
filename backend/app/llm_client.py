import asyncio
import json
import ssl
from contextlib import asynccontextmanager
from typing import List
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener, getproxies_environment

from app.config import Gateway, get_settings


RETRY_ATTEMPTS = 2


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
    """Yield the complete answer as one delta; current UI buffers the validated answer anyway."""
    answer = await chat_completion(messages, temperature=temperature)
    if answer:
        yield answer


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
