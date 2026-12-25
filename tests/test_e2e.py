"""Butun platforma boshidan oxirigacha (tests/e2e_run.py) — alohida jarayonda: o'z bazasi, haqiqiy veb-server va hamma routerlar."""
import os
import socket
import subprocess
import sys
from pathlib import Path


def test_whole_platform(tmp_path):
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        port = k.getsockname()[1]
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path}/e2e.db", "BOT_TOKEN": "1:sinov", "PRINT_HOST": "elnur.test",
           "PRINT_API_PORT": str(port), "OWNER_PHONE": "", "PYTHONPATH": str(root)}
    r = subprocess.run([sys.executable, str(root / "tests" / "e2e_run.py")], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=180)
    assert r.returncode == 0 and "TAYYOR" in r.stdout, (r.stdout + r.stderr)[-4000:]
