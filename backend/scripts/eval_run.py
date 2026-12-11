import asyncio
import argparse
import json
from pathlib import Path

import pandas as pd

from app.config import get_settings
from app.pipeline import run_chat
from app.models import ChatRequest


async def run_one(query: str, retries: int = 2):
    last_error = None
    for attempt in range(retries + 1):
        try:
            res = await run_chat(ChatRequest(message=query))
            return {
                "query": query,
                "answer": res.answer,
                "diagnosis": res.diagnosis.model_dump(),
                "trace": res.trace,
            }
        except Exception as e:
            last_error = e
            if attempt < retries:
                await asyncio.sleep(3 * (attempt + 1))
    return {"query": query, "error": str(last_error), "answer": "", "diagnosis": {}, "trace": {"steps": []}}


async def main(out_path: Path, limit: int | None = None, start: int = 0):
    settings = get_settings()
    df = pd.read_excel(settings.data_dir / "eval.xlsx", sheet_name="评测问题_case方向")
    queries = [q for q in df["Query"].dropna() if str(q).strip()]
    if limit:
        queries = queries[start:start + limit]

    results = []
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for i, q in enumerate(queries, start + 1):
        item = await run_one(q)
        results.append(item)
        status = "ok" if not item.get("error") else "FAIL"
        print(f"[{i}/{start + len(queries)}] {status} | {q[:40]} | chars={len(item.get('answer', ''))}", flush=True)
        # persist incrementally so a crash doesn't lose everything
        out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    ok = sum(1 for r in results if not r.get("error") and r.get("answer"))
    print(f"done: {len(results)} run, {ok} ok, {len(results) - ok} failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/app/data/eval/output.json")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--start", type=int, default=0)
    args = parser.parse_args()
    asyncio.run(main(Path(args.out), args.limit, args.start))
