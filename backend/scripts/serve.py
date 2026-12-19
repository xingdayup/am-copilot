"""Run the API and built UI on one loopback port."""
import argparse
import sqlite3
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import format_embedding_status, get_db_path, inspect_embedding_status
from app.main import app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5173)
    args = parser.parse_args()
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if not (dist / "index.html").exists():
        raise SystemExit("Build the UI first: npm --prefix frontend run build")
    db_path = Path(get_db_path())
    if not db_path.exists():
        raise SystemExit("No database found. Prepare the local data or use the sample database.")
    cfg = get_settings()
    if cfg.embedding_gateway.enabled:
        with sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True) as conn:
            info = inspect_embedding_status(conn, cfg.embedding_gateway)
        if info["status"] in ("mismatch", "unrecorded", "empty"):
            print("Vectors: " + format_embedding_status(info), flush=True)
    app.mount("/", StaticFiles(directory=dist, html=True), name="desk")
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()

