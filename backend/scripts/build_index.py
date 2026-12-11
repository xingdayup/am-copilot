import asyncio
from pathlib import Path

from app.config import get_settings
from app.ingestion import build_index


if __name__ == "__main__":
    asyncio.run(build_index())
