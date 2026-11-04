"""Exercise authenticated forecast tiles concurrently against a running app."""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from sqlalchemy import select

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.auth.models import User
from backend.auth.security import create_access_token
from backend.database.db import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--workers", type=int, default=24)
    args = parser.parse_args()

    with SessionLocal() as session:
        user_id = session.execute(
            select(User.id).where(User.is_active.is_(True)).limit(1)
        ).scalar_one()

    client = httpx.Client(
        base_url=args.base_url,
        headers={"Authorization": f"Bearer {create_access_token(user_id)}"},
        timeout=60,
    )
    capabilities = client.get("/api/weather/capabilities").raise_for_status().json()
    model = next(item for item in capabilities["models"] if item["model_id"] == "gfs")
    run = model["runs"][0]
    valid_time = run["variable_valid_times"]["precipitation_accumulation"][12]
    urls = [
        (
            f"/api/weather/tiles/{run['run_id']}/precipitation_accumulation/"
            f"{valid_time}/6/{x}/{y}.png"
        )
        for x in range(40, 48)
        for y in range(20, 23)
    ]

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        responses = list(pool.map(client.get, urls))
    elapsed = time.perf_counter() - started
    statuses = sorted({response.status_code for response in responses})
    png = all(response.headers.get("content-type") == "image/png" for response in responses)
    print(
        {
            "requests": len(responses),
            "statuses": statuses,
            "all_png": png,
            "seconds": round(elapsed, 2),
            "run_id": run["run_id"],
            "artifact_count": run["artifact_count"],
        }
    )
    if statuses != [200] or not png:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
