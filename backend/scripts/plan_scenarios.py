"""Exercise the 16 examples in section 6.2 of the supplied proposal. No live public search."""
import argparse
import asyncio
import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from docx import Document

from app import industry
from app.llm_client import model_session
from scripts.eval_run import run_one


def scenarios(plan):
    table, = [t for t in Document(plan).tables if len(t.rows) == 17 and "代表性业务提问" in t.cell(0,2).text]
    for n, row in enumerate(table.rows[1:], 1):
        assert int(row.cells[0].text) == n
        question = re.sub(r"^（模拟博查 API 超时）", "", row.cells[2].text)
        yield dict(group="plan", id=f"plan-{n:02d}", query=question, expected=row.cells[3].text,
                   public_fixture={11:"success",16:"timeout"}.get(n, "disabled"))


async def check(item):
    async def fake(query, key):
        if item["public_fixture"] == "timeout":
            raise asyncio.TimeoutError
        if item["public_fixture"] != "success":
            raise AssertionError("Unexpected external search")
        return {"webPages":{"value":[{"url":"https://example.org/demo", "name":"模拟公开资料（仅用于链路测试）"}]}}

    cfg = SimpleNamespace(enable_web_search=item["public_fixture"] != "disabled", offline=False,
                          bocha_api_key="fixture")
    with patch.object(industry, "_request", fake), patch.object(industry, "get_settings", lambda: cfg):
        return await run_one(item)


async def main(args):
    if args.out.exists():
        raise FileExistsError(args.out)
    rows = []
    signature = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(
        (Path(__file__).resolve().parents[1] / "app").rglob("*.py")))).hexdigest()
    async with model_session():
        for item in scenarios(args.plan):
            r = await check(item)
            rows.append(dict(r, version=signature))
            print(r["id"], r.get("error") or r["diagnosis"]["intent"], flush=True)
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
    if any(r.get("error") for r in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("plan", type=Path)
    p.add_argument("--out", required=True, type=Path)
    asyncio.run(main(p.parse_args()))
