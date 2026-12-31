"""CLI for compiling and linting the AM Copilot LLM Wiki.

Usage:
    python backend/scripts/build_wiki.py                 # compile missing/stale pages (uses LLM if online, else extractive)
    python backend/scripts/build_wiki.py --offline       # force deterministic offline compilation
    python backend/scripts/build_wiki.py --force         # recompile all pages
    python backend/scripts/build_wiki.py --only 读书会   # compile a single topic/leader/page_id
    python backend/scripts/build_wiki.py --lint          # run deterministic Lint audit only
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.database import init_db
from app.wiki_compiler import compile_wiki, lint_wiki
from app.wiki_store import get_wiki_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Compile and lint AM Copilot LLM Wiki pages.")
    parser.add_argument("--offline", action="store_true", help="Compile deterministically without LLM calls.")
    parser.add_argument("--force", action="store_true", help="Recompile pages even if source_hash is unchanged.")
    parser.add_argument("--only", default="", help="Compile only one topic, leader name, or page ID.")
    parser.add_argument("--max-leaders", type=int, default=40, help="Maximum leader profile pages to discover.")
    parser.add_argument("--concurrency", type=int, default=4, help="Concurrent LLM compilation requests.")
    parser.add_argument("--lint", action="store_true", help="Run Lint audit only without compiling.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON output.")
    args = parser.parse_args()

    init_db()
    if args.lint:
        report = lint_wiki(write_back=True)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(
                f"Wiki dir: {get_wiki_dir()}\n"
                f"Pages: {report['total_pages']} | Verified: {report['verified_count']} | "
                f"Needs review: {report['needs_review_count']} | Stale: {report['stale_count']} | "
                f"Errors: {report['error_count']} | Warnings: {report['warning_count']}"
            )
            for page in report["pages"]:
                if page["issues"]:
                    print(f"  - [{page['status']}] {page['id']} ({page['title']}):")
                    for iss in page["issues"]:
                        print(f"      * ({iss['severity']}) {iss['code']}: {iss['message']}")
        return 1 if report["error_count"] > 0 else 0

    def _progress(done, total, pid, title, mode, status):
        if not args.json:
            print(f"[{done}/{total}] {pid} ({mode}/{status}) - {title}", flush=True)

    result = asyncio.run(
        compile_wiki(
            use_llm=not args.offline,
            force=args.force,
            only_id=args.only or None,
            max_leaders=args.max_leaders,
            concurrency=args.concurrency,
            on_progress=_progress,
        )
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        lint = result["lint"]
        print(
            f"Wiki dir: {get_wiki_dir()}\n"
            f"Compiled: {len(result['compiled'])} (LLM: {result['llm_count']}, Extractive: {result['extractive_count']}) | "
            f"Skipped unchanged: {len(result['skipped'])}\n"
            f"Lint: {lint['verified_count']}/{lint['total_pages']} verified, "
            f"{lint['error_count']} errors, {lint['warning_count']} warnings"
        )
    return 1 if result["lint"]["error_count"] > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
