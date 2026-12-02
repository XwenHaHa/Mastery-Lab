from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
mode = sys.argv[1]
if mode == "api":
    api = ROOT / "apps" / "api"
    python = api / ".venv" / "Scripts" / "python.exe"
    command = [str(python), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "18089"]
    cwd = api
elif mode == "web":
    web = ROOT / "apps" / "web"
    node = os.environ.get("NODE_BINARY", "node")
    command = [node, str(web / "node_modules" / "vite" / "bin" / "vite.js"), "--host", "127.0.0.1", "--port", "15179"]
    cwd = web
else:
    raise SystemExit("mode must be api or web")

raise SystemExit(subprocess.run(command, cwd=cwd, env=os.environ.copy()).returncode)
