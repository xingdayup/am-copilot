"""AM Copilot — Windows team launcher."""
from datetime import datetime
from pathlib import Path
import argparse
import asyncio
import hashlib
import json
import os
import socket
import sqlite3
import threading
import time

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "backend" / "data"
DB = DATA / "am_copilot.sqlite3"


def configure(force_offline=False):
    """Use only this installation's model settings, never ambient credentials."""
    from dotenv import dotenv_values
    from app.config import Settings, get_settings
    from app.database import format_embedding_status, inspect_embedding_status

    local = ROOT / ".env"
    defaults = Settings.model_fields
    values = {}
    if local.is_file():
        values = {k.upper(): (v or "") for k, v in
                  dotenv_values(local, encoding="utf-8-sig", interpolate=False).items()}
    for key in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "EMBEDDING_BASE_URL",
                "EMBEDDING_API_KEY", "EMBEDDING_MODEL", "DEEPSEEK_BASE_URL", "DEEPSEEK_API_KEY"):
        os.environ[key] = values.get(key, defaults[key.lower()].default)
    offline = force_offline or values.get("OFFLINE", "false").lower() not in ("false", "0", "no", "off")
    os.environ.update(OFFLINE=str(offline), ENABLE_WEB_SEARCH="false", DATA_DIR=str(DATA), DATABASE_URL=str(DB),
                      BOCHA_API_KEY="", DEMO_USER=values.get("DEMO_USER", ""),
                      DEMO_PASSWORD=values.get("DEMO_PASSWORD", ""),
                      LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false", LANGCHAIN_TRACING="false")
    for key in tuple(os.environ):
        if key.startswith(("LANGCHAIN_", "LANGSMITH_")) and "TRACING" not in key:
            del os.environ[key]
    get_settings.cache_clear()
    cfg = get_settings()
    login = "enabled" if cfg.demo_user else "disabled"
    if bool(cfg.demo_user) != bool(cfg.demo_password):
        login = "incomplete (set both DEMO_USER and DEMO_PASSWORD, then restart)"
    print("Login: " + login, flush=True)
    for label, gateway in (("Chat", cfg.chat_gateway), ("Embedding", cfg.embedding_gateway)):
        state = "configured" if gateway.enabled else "offline"
        if not gateway.offline and not gateway.enabled and (gateway.base_url or gateway.api_key):
            state += " (check URL, key and model)"
        print(label + ": " + state, flush=True)
    if DB.is_file():
        with sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True) as conn:
            vec_info = inspect_embedding_status(conn, cfg.embedding_gateway)
        print("Vectors: " + format_embedding_status(vec_info, rebuild_hint="Rebuild-Vectors.cmd"), flush=True)


def reindex_vectors():
    """Rebuild all segment vectors in place using the configured embedding gateway, with SQLite backup."""
    from app.config import get_settings
    from app.database import format_embedding_status, inspect_embedding_status
    from app.ingestion import rebuild_embeddings

    cfg = get_settings()
    if not cfg.embedding_gateway.enabled:
        raise SystemExit(
            "Embedding gateway is not configured or offline. "
            "Run Configure.cmd to set OFFLINE=false and EMBEDDING_* first."
        )
    if not DB.is_file():
        raise SystemExit("Missing database: " + str(DB))
    backup = DB.with_name(DB.stem + datetime.now().strftime(".%Y%m%d-%H%M%S.backup.sqlite3"))
    with sqlite3.connect(DB) as src, sqlite3.connect(backup) as dest:
        src.backup(dest)
    print("Backup created: " + backup.name, flush=True)

    def _progress(batch_idx, total_batches, done, total):
        print(f"[{batch_idx}/{total_batches}] embedded {done}/{total} segments", flush=True)

    result = asyncio.run(rebuild_embeddings(on_progress=_progress))
    with sqlite3.connect(DB) as conn:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SystemExit("SQLite integrity check failed after vector rebuild.")
        info = inspect_embedding_status(conn, cfg.embedding_gateway)
    print("Vectors: " + format_embedding_status(info, rebuild_hint="Rebuild-Vectors.cmd"), flush=True)
    print(
        f"Done: reindexed {result['segments']}/{result['total_segments']} segments "
        f"with {result['model']} (dim {result['dim']}).",
        flush=True,
    )


def check(verify):
    manifest = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
    print("AM Copilot | " + manifest["commit"][:7] + " | Team v2.1", flush=True)
    for name, digest in manifest["files"].items():
        file = ROOT / name
        if not file.is_file():
            raise SystemExit("Missing file: " + name + ". Please extract the entire archive.")
        if verify and hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            raise SystemExit("Changed since packaging: " + name + ". Check an unmodified copy.")
    if verify:
        with sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True) as c:
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise SystemExit("SQLite integrity check failed")
            for table, expected in manifest["counts"].items():
                count = c.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                print(table, count)
                if expected != count:
                    raise SystemExit("Table count mismatch")
        print("Checksums and database OK.")


def main():
    os.chdir(ROOT)
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--check-config", action="store_true")
    parser.add_argument("--reindex-embeddings", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    check(args.verify)
    if args.verify:
        return
    configure(args.offline)
    if args.check_config:
        return
    if args.reindex_embeddings:
        reindex_vectors()
        return
    import uvicorn
    from fastapi.staticfiles import StaticFiles
    from app.main import app
    app.mount("/", StaticFiles(directory=str(ROOT / "frontend" / "dist"), html=True), name="desk")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        for port in ([args.port] if args.port else [5199, 5200, 5201, 0]):
            try:
                sock.bind(("127.0.0.1", port))
                break
            except OSError:
                continue
        else:
            raise SystemExit("Cannot bind to a loopback port.")
        url = "http://127.0.0.1:" + str(sock.getsockname()[1]) + "/"
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", log_level="warning", access_log=False))
        def ready():
            while not server.started:
                time.sleep(0.1)
            print("Ready: " + url + "    Press Ctrl+C to stop.", flush=True)
            if not args.no_browser:
                try:
                    os.startfile(url)
                except OSError:
                    print("Open the URL above in your browser.")
        threading.Thread(target=ready, daemon=True).start()
        server.run(sockets=[sock])
        if not server.started:
            raise SystemExit("Startup failed.")


if __name__ == "__main__":
    main()
