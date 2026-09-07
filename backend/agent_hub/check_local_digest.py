from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

base = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
model = os.getenv("OLLAMA_MODEL", "qwen3:8b").strip()

print("Data Digest local model check")
print("base_url:", base)
print("model:", model)

for endpoint in ("/api/tags", "/v1/models"):
    try:
        response = httpx.get(base + endpoint, timeout=4.0)
        print(endpoint, "HTTP", response.status_code)
        if response.is_success:
            print(response.text[:1200])
    except Exception as exc:
        print(endpoint, type(exc).__name__, str(exc)[:300])

exe = shutil.which("ollama")
print("ollama_cli:", exe or "not found")

if exe:
    try:
        result = subprocess.run(
            [exe, "list"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        print("ollama list exit:", result.returncode)
        print((result.stdout or result.stderr or "")[:1600])
    except Exception as exc:
        print("ollama list:", type(exc).__name__, str(exc)[:300])
