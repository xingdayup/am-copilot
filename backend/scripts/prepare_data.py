"""Create an isolated evaluation database or migrate the local DB with a SQLite backup."""
import argparse
import sqlite3
from datetime import datetime
from pathlib import Path

from app.config import get_settings
from app.database import get_db_path
from app.material_index import build_material_index, index_sections
from app.knowledge import compile_evidence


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
    args = parser.parse_args()
    prepare(args.copy, args.cms_only)

