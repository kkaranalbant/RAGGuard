import argparse
import os
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the local RAGGuard lab")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    os.chdir(root)
    if not (root / "frontend/dist/app.js").exists():
        raise SystemExit(
            "Build the UI first: npm --prefix frontend install && npm --prefix frontend run build"
        )
    command.upgrade(Config(str(root / "alembic.ini")), "head")
    uvicorn.run(
        "app.api:create_app", factory=True, host="127.0.0.1", port=args.port, access_log=False
    )
