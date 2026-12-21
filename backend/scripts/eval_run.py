"""Exercise the same request path as the UI. Each completed row is checkpointed."""
import argparse
import asyncio
import hashlib
import json
import time
from pathlib import Path

from openpyxl import load_workbook

from app.config import get_settings
from app.llm_client import model_session
from app.models import ChatRequest
from app.pipeline import run_chat_stream


def questions(path):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        for key in ("case", "other"):
            sheet = book[f"评测问题_{key}方向"]
            rows = iter(sheet.values)
            col = next(rows).index("Query")
            for row, cells in enumerate(rows, 2):
                if cells[col] and str(cells[col]).strip():
                    yield {"id": f"{key}-{row:02d}", "group": key, "query": str(cells[col]).strip()}
    finally:
        book.close()


async def run_one(item):
    started = time.perf_counter()
    result = dict(item, answer="", trace={"steps": []})
    try:
        async for event, payload in run_chat_stream(ChatRequest(message=item["query"])):
            if event == "step":
                result["trace"]["steps"].append(payload)
            elif event == "token":
                result["answer"] += payload["text"]
            elif event == "done":
                result.update(payload)
        if not result["answer"].strip() or "answer_length" not in result:
            result["error"] = "incomplete_response"
    except Exception as exc:
        result["error"] = type(exc).__name__
    result["seconds"] = round(time.perf_counter() - started, 2)
    return result


async def main(args):
    data = get_settings().data_dir
    rows = list(questions(data / "eval.xlsx"))
    if args.group != "all":
        rows = [q for q in rows if q["group"] == args.group]
    rows = rows[args.start:][:args.limit]
    out = args.out or data / "eval" / "output.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    results = {}
    if out.exists():
        if not args.resume:
            raise SystemExit("Output exists. Choose another --out or use --resume.")
        results = {r["id"]: r for r in json.loads(out.read_text(encoding="utf8"))}
        if any(r["id"] not in {q["id"] for q in rows} for r in results.values()):
            raise SystemExit("Checkpoint contains rows outside this run.")
    signature = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(
        (Path(__file__).resolve().parents[1] / "app").rglob("*.py")
    ))).hexdigest()
    gate = asyncio.Semaphore(args.workers)

    async def worker(q):
        async with gate:
            old = results.get(q["id"])
            if old and (old["query"] != q["query"] or old["version"] != signature):
                raise ValueError("Questions or code changed. Start a new run.")
            if old and not old.get("error"):
                return
            r = await run_one(q)
            results[q["id"]] = dict(r, version=signature)
            tmp = out.with_suffix(".part")
            tmp.write_text(json.dumps([results[it["id"]] for it in rows if it["id"] in results],
                                      ensure_ascii=False, indent=2), encoding="utf8")
            tmp.replace(out)
            print(f"{len(results)}/{len(rows)} {q['id']} {r.get('error', 'ok')} {r['seconds']}s", flush=True)

    async with model_session():
        await asyncio.gather(*(worker(q) for q in rows))
    if not rows or any(r.get("error") for r in results.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--group", choices=["all", "case", "other"], default="all")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=3)
    parser.add_argument("--resume", action="store_true")
    asyncio.run(main(parser.parse_args()))
