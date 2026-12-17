"""Run the API and built UI on one loopback port."""
import argparse
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles

from app.main import app
from app.database import get_db_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5173)
    args = parser.parse_args()
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if not (dist / "index.html").exists():
        raise SystemExit("Build the UI first: npm --prefix frontend run build")
    if not Path(get_db_path()).exists():
        raise SystemExit("No database found. Prepare the local data or use the sample database.")
    app.mount("/", StaticFiles(directory=dist, html=True), name="desk")
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()

