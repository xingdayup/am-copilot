import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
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

CREATE TABLE IF NOT EXISTS index_meta (
    key TEXT PRIMARY KEY,
    value TEXT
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

CREATE TABLE IF NOT EXISTS case_media (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    page_no INTEGER NOT NULL DEFAULT 0,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    caption TEXT NOT NULL DEFAULT '',
    source_kind TEXT NOT NULL DEFAULT 'image',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_case_media_case ON case_media(case_id);
CREATE TABLE IF NOT EXISTS material_doc_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id TEXT NOT NULL,
    article_title TEXT NOT NULL,
    asset_name TEXT NOT NULL,
    filename TEXT NOT NULL,
    ext TEXT NOT NULL,
    locator TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mdc_article ON material_doc_chunks(article_id);
CREATE INDEX IF NOT EXISTS idx_mdc_ext ON material_doc_chunks(ext);
CREATE TABLE IF NOT EXISTS material_posters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id TEXT NOT NULL,
    article_title TEXT NOT NULL,
    asset_name TEXT NOT NULL,
    filename TEXT NOT NULL UNIQUE,
    thumb_filename TEXT NOT NULL,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    is_long_image INTEGER NOT NULL DEFAULT 0,
    visual_sig TEXT NOT NULL DEFAULT '[]',
    caption TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_mp_article ON material_posters(article_id);
"""


def ensure_case_media_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS case_media (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            page_no INTEGER NOT NULL DEFAULT 0,
            width INTEGER NOT NULL DEFAULT 0,
            height INTEGER NOT NULL DEFAULT 0,
            caption TEXT NOT NULL DEFAULT '',
            source_kind TEXT NOT NULL DEFAULT 'image',
            created_at TEXT NOT NULL
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_case_media_case ON case_media(case_id)")


def ensure_index_meta(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS index_meta (key TEXT PRIMARY KEY, value TEXT)")


def get_index_meta(conn: sqlite3.Connection) -> dict:
    try:
        rows = conn.execute("SELECT key, value FROM index_meta").fetchall()
    except sqlite3.OperationalError:
        return {}
    return {row[0]: (row[1] or "") for row in rows}


def set_embedding_meta(conn: sqlite3.Connection, model: str, dim: int) -> None:
    ensure_index_meta(conn)
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entries = [
        ("embedding_model", (model or "").strip()),
        ("embedding_dim", str(int(dim))),
        ("embedding_updated_at", updated_at),
    ]
    conn.executemany(
        "INSERT INTO index_meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        entries,
    )


def inspect_embedding_status(conn: sqlite3.Connection, gateway=None) -> dict:
    """Inspect stored segment vectors against the active embedding gateway without network calls."""
    if gateway is None:
        gateway = get_settings().embedding_gateway
    try:
        counts = conn.execute(
            "SELECT COUNT(*), SUM(CASE WHEN embedding IS NOT NULL AND embedding != '' THEN 1 ELSE 0 END) "
            "FROM segments"
        ).fetchone()
    except sqlite3.OperationalError:
        counts = (0, 0)
    total_segments = int(counts[0] or 0)
    embedded_segments = int(counts[1] or 0)

    meta = get_index_meta(conn)
    stored_model = meta.get("embedding_model", "").strip()
    stored_dim = 0
    if meta.get("embedding_dim", "").isdigit():
        stored_dim = int(meta["embedding_dim"])
    if not stored_dim and embedded_segments:
        sample = conn.execute(
            "SELECT embedding FROM segments WHERE embedding IS NOT NULL AND embedding != '' LIMIT 1"
        ).fetchone()
        if sample and sample[0]:
            try:
                stored_dim = len(json.loads(sample[0]))
            except Exception:
                stored_dim = 0

    configured_model = (gateway.model or "").strip() if gateway.enabled else ""
    if embedded_segments == 0:
        status = "empty"
    elif not gateway.enabled:
        status = "offline"
    elif not stored_model:
        status = "unrecorded"
    elif stored_model == configured_model:
        status = "matched"
    else:
        status = "mismatch"

    return {
        "status": status,
        "compatible": status == "matched",
        "total_segments": total_segments,
        "embedded_segments": embedded_segments,
        "stored_model": stored_model,
        "stored_dim": stored_dim,
        "configured_model": configured_model,
        "updated_at": meta.get("embedding_updated_at", ""),
    }


def format_embedding_status(info: dict, rebuild_hint: str = "prepare_data.py --reindex-embeddings") -> str:
    """Format a concise, credential-free status line for CLI/launcher output."""
    status = info["status"]
    embedded, total = info["embedded_segments"], info["total_segments"]
    stored_model = info["stored_model"]
    stored_dim = info["stored_dim"]
    configured_model = info["configured_model"]
    dim_part = f", dim {stored_dim}" if stored_dim else ""
    if status == "matched":
        return f"ready ({embedded}/{total}, model {stored_model}{dim_part})"
    if status == "mismatch":
        return (
            f"mismatch (archive uses {stored_model}{dim_part}, config uses {configured_model}; "
            f"dense search paused, run {rebuild_hint})"
        )
    if status == "unrecorded":
        return (
            f"model unrecorded ({embedded}/{total}{dim_part}; "
            f"dense search paused, run {rebuild_hint} to align with {configured_model})"
        )
    if status == "empty":
        if configured_model:
            return f"empty (0/{total}; run {rebuild_hint} to build vectors for {configured_model})"
        return f"empty (0/{total})"
    model_part = f"model {stored_model}" if stored_model else "model unrecorded"
    return f"stored ({embedded}/{total}, {model_part}{dim_part})"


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
