"""Create an isolated evaluation database or migrate the local DB with a SQLite backup."""
import argparse
import asyncio
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from app.config import get_settings
from app.database import format_embedding_status, get_db_path, inspect_embedding_status
from app.ingestion import rebuild_embeddings
from app.material_index import build_material_index, index_sections
from app.knowledge import compile_evidence


def reindex_embeddings(target=None, batch_size: int = 10):
    path = Path(get_db_path()).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    gateway = get_settings().embedding_gateway
    if not gateway.enabled:
        raise RuntimeError(
            "Embedding gateway is not configured or offline. "
            "Set OFFLINE=false and EMBEDDING_BASE_URL / EMBEDDING_API_KEY / EMBEDDING_MODEL first."
        )
    copy = Path(target).resolve() if target else path.with_name(
        path.stem + datetime.now().strftime(".%Y%m%d-%H%M%S.backup.sqlite3"))
    if copy.exists():
        raise FileExistsError(copy)
    with sqlite3.connect(path) as src, sqlite3.connect(copy) as dest:
        src.backup(dest)

    work_db = copy if target else path
    with sqlite3.connect(work_db) as conn:
        before = inspect_embedding_status(conn, gateway)
    print("Before:", format_embedding_status(before), flush=True)

    prev_db_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = str(work_db)
    get_settings.cache_clear()
    try:
        def _progress(batch_idx, total_batches, done, total):
            print(f"[{batch_idx}/{total_batches}] embedded {done}/{total} segments", flush=True)

        result = asyncio.run(rebuild_embeddings(batch_size=batch_size, on_progress=_progress))
    finally:
        if prev_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = prev_db_url
        get_settings.cache_clear()

    with sqlite3.connect(work_db) as conn:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Failed integrity check")
        after = inspect_embedding_status(conn, gateway)
    print("After:", format_embedding_status(after), flush=True)
    print("backup" if not target else "copy", copy, flush=True)
    return result


def prepare(target=None, cms_only=False):
    path = Path(get_db_path()).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    copy = Path(target).resolve() if target else path.with_name(
        path.stem + datetime.now().strftime(".%Y%m%d-%H%M%S.backup.sqlite3"))
    if copy.exists():
        raise FileExistsError(copy)
    with sqlite3.connect(path) as src, sqlite3.connect(copy) as dest:
        src.backup(dest)
    with sqlite3.connect(copy if target else path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        workbook = get_settings().data_dir / "other.xlsx"
        if cms_only or (workbook.exists() and conn.execute("SELECT 1 FROM materials LIMIT 1").fetchone()):
            print("CMS source rows", index_sections(conn, build_material_index(workbook)))
        if not cms_only:
            print("new extractive cards", compile_evidence(conn))
        for sql in [
            "SELECT count(*),count(distinct case_id) FROM segments",
            "SELECT count(*),count(distinct case_id) FROM experiences",
            "SELECT count(*),count(distinct topic) FROM evidence_topics",
            """SELECT count(*) FROM experiences e JOIN cases c ON c.id=e.case_id
                WHERE c.has_full_text=0 OR instr(c.content,e.evidence_quote)=0""",
        ]:
            print(sql, tuple(conn.execute(sql).fetchone()))
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Failed integrity check")
    print("copy", copy)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--copy", type=Path, help="migrate an isolated copy instead")
    parser.add_argument("--cms-only", action="store_true", help="preserve case evidence and refresh CMS row locations")
    parser.add_argument("--reindex-embeddings", action="store_true",
                        help="recompute all segment vectors with the configured embedding model")
    parser.add_argument("--batch-size", type=int, default=10, help="batch size for --reindex-embeddings")
    args = parser.parse_args()
    if args.reindex_embeddings:
        reindex_embeddings(args.copy, batch_size=args.batch_size)
    else:
        prepare(args.copy, args.cms_only)

