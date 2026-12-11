import asyncio
import json
import os
from typing import List

import httpx
from app.config import get_settings


RETRY_ATTEMPTS = 3


async def chat_completion(messages: List[dict], json_mode: bool = False, temperature: float = 0.3) -> str:
    settings = get_settings()
    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": temperature,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    last_error = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            async with httpx.AsyncClient(timeout=180) as client:
                r = await client.post(
                    f"{settings.deepseek_base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {settings.deepseek_api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
        except Exception as e:
            last_error = e
            if attempt < RETRY_ATTEMPTS - 1:
                await asyncio.sleep(2 * (attempt + 1))
    raise last_error


async def chat_completion_stream(messages: List[dict], temperature: float = 0.3):
    """Yield content deltas from a streaming chat completion (SSE from the provider)."""
    settings = get_settings()
    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": temperature,
        "stream": True,
    }
    last_error = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            async with httpx.AsyncClient(timeout=180) as client:
                async with client.stream(
                    "POST",
                    f"{settings.deepseek_base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {settings.deepseek_api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                ) as r:
                    r.raise_for_status()
                    async for line in r.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[len("data:"):].strip()
                        if data == "[DONE]":
                            return
                        try:
                            chunk = json.loads(data)
                        except Exception:
                            continue
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        content = delta.get("content")
                        if content:
                            yield content
                    return
        except Exception as e:
            last_error = e
            if attempt < RETRY_ATTEMPTS - 1:
                await asyncio.sleep(2 * (attempt + 1))
    raise last_error


async def get_embedding(texts: List[str]) -> List[List[float]]:
    settings = get_settings()
    payload = {
        "model": settings.embedding_model,
        "input": texts,
    }

    last_error = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            async with httpx.AsyncClient(timeout=180) as client:
                r = await client.post(
                    f"{settings.deepseek_base_url}/embeddings",
                    headers={
                        "Authorization": f"Bearer {settings.deepseek_api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                r.raise_for_status()
                data = sorted(r.json()["data"], key=lambda x: x["index"])
                return [d["embedding"] for d in data]
        except Exception as e:
            last_error = e
            if attempt < RETRY_ATTEMPTS - 1:
                await asyncio.sleep(2 * (attempt + 1))
    raise last_error
