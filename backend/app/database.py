import sqlite3
from contextlib import contextmanager
from pathlib import Path
from app.config import get_settings


INIT_SQL = """
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    title TEXT,
    intro TEXT,
    content TEXT,
    leader TEXT,
    leaders TEXT,
    city TEXT,
    city_tier TEXT,
    rank_current TEXT,
    rank_idx INTEGER,
    doc_type TEXT,
    article_title TEXT,
    has_full_text INTEGER
);

CREATE TABLE IF NOT EXISTS segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT,
    doc_type TEXT,
    segment_index TEXT,
    segment_title TEXT,
    text TEXT,
    embedding BLOB,
    search_text TEXT
);

CREATE TABLE IF NOT EXISTS experiences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    segment_id INTEGER,
    case_id TEXT,
    problem TEXT,
    insight TEXT,
    perspective TEXT,
    evidence_quote TEXT,
    confidence TEXT
);

CREATE TABLE IF NOT EXISTS evidence_topics (
    case_id TEXT, field TEXT, offset INTEGER, topic TEXT, quote TEXT,
    PRIMARY KEY(case_id,field,offset,topic)
);

CREATE TABLE IF NOT EXISTS aliases (
    name TEXT PRIMARY KEY,
    canonical_leader TEXT,
    case_ids TEXT
);

CREATE TABLE IF NOT EXISTS materials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id TEXT,
    title TEXT,
    content TEXT,
    attachments TEXT
);

CREATE TABLE IF NOT EXISTS case_material_links (
    case_id TEXT,
    material_id INTEGER,
    link_reason TEXT
);
"""


@contextmanager
def get_conn():
    path = get_db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def get_db_path() -> str:
    settings = get_settings()
    url = settings.database_url
    if not url:
        return str(settings.data_dir / "am_copilot.sqlite3")
    if url.startswith("sqlite:///"):
        path = url.removeprefix("sqlite:///")
        return path if Path(path).is_absolute() else "/" + path
    return url


def init_db():
    with get_conn() as conn:
        conn.executescript(INIT_SQL)
        conn.commit()
