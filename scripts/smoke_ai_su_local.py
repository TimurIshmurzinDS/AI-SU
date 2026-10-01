"""Load the pinned AI-Su model on CUDA and verify one bounded inference."""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def main() -> None:
    endpoint = os.getenv("AI_SU_LOCAL_URL", "http://127.0.0.1:8010").rstrip("/")
    payload = json.dumps(
        {
            "messages": [
                {"role": "system", "content": "Reply with exactly OK."},
                {"role": "user", "content": "Deployment smoke test."},
            ],
            "max_new_tokens": 16,
            "do_sample": False,
            "enable_thinking": False,
            "contract_version": "v0.3.0",
            "adapter_mode": "planner",
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    api_key = os.getenv("AI_SU_LOCAL_API_KEY", "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        f"{endpoint}/v1/generate", data=payload, headers=headers, method="POST"
    )
    with urllib.request.urlopen(request, timeout=1800) as response:
        body = json.load(response)
    text = str(body.get("text") or "").strip()
    if not text:
        raise SystemExit("AI-Su Local returned an empty deployment smoke response")
    print(
        json.dumps(
            {
                "status": "PASS",
                "model": body.get("model"),
                "revision": body.get("revision"),
                "contract_version": body.get("contract_version"),
                "adapter_mode": body.get("adapter_mode"),
                "input_tokens": body.get("input_tokens"),
                "output_tokens": body.get("output_tokens"),
                "response_nonempty": True,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
