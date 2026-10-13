"""Read-only provider-auth probe; never prints or sends a generation request."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.llm.service import list_provider_models


def main() -> None:
    secret = str(dotenv_values(ROOT / ".env").get("ANTHROPIC_API_KEY") or "").strip()
    if not secret:
        result = {"provider": "anthropic", "status": "CREDENTIAL_MISSING"}
    else:
        try:
            models = list_provider_models("anthropic", secret)
            result = {"provider": "anthropic", "status": "READY", "model_count": len(models)}
        except httpx.HTTPStatusError as exc:
            result = {"provider": "anthropic", "status": "LLM_AUTHENTICATION_FAILED"
                      if exc.response.status_code in {401, 403} else "PROVIDER_HTTP_ERROR",
                      "http_status": exc.response.status_code}
        except Exception as exc:
            result = {"provider": "anthropic", "status": "PROVIDER_NETWORK_ERROR",
                      "error_type": type(exc).__name__}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
