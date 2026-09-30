"""Copy the working .env for trusted colleagues without GitHub/HF credentials."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / ".env"
OUTPUT = ROOT / "release" / "staging" / "deployment" / ".env"
REPORT = ROOT / "release" / "shared_env_validation.json"

PUBLISH_CREDENTIAL_NAME = re.compile(
    r"(?i)^(?:gh_token|github_token|github_access_token|github_pat|"
    r"github_acces_toke|"
    r"hf_token|huggingface_token|hugging_face_token|huggingfacehub_api_token|"
    r"huggingface_access_token)$"
)
TOKEN_VALUE = re.compile(
    r"(?i)(?:ghp_[A-Za-z0-9_]+|github_pat_[A-Za-z0-9_]+|hf_[A-Za-z0-9]{12,})"
)
SECRET_NAME = re.compile(
    r"(?i)(token|secret|password|api_key|access_key|credential|private_key)"
)
EXPECTED_RUNTIME = {
    "JWT_SECRET_KEY", "CREDENTIAL_ENCRYPTION_KEY", "APP_DB_PASSWORD",
    "DWH_DB_PASSWORD", "DATABASE_URL", "DWH_DATABASE_URL",
}


def assignment(raw: str) -> tuple[str, str] | None:
    stripped = raw.strip()
    if not stripped or stripped.startswith("#") or "=" not in raw:
        return None
    name, value = raw.split("=", 1)
    return name.strip(), value.strip()


def main() -> None:
    if not SOURCE.is_file():
        raise SystemExit("Working .env is missing.")

    kept: list[str] = []
    excluded: list[str] = []
    retained_secret_names: list[str] = []
    retained_values: dict[str, str] = {}
    for raw in SOURCE.read_text(encoding="utf-8-sig").splitlines():
        item = assignment(raw)
        if item is None:
            kept.append(raw)
            continue
        name, value = item
        if PUBLISH_CREDENTIAL_NAME.fullmatch(name):
            excluded.append(name)
            continue
        kept.append(raw)
        retained_values[name] = value
        if value and SECRET_NAME.search(name):
            retained_secret_names.append(name)

    output_text = "\n".join(kept).rstrip() + "\n"
    forbidden_names_remaining = sorted(
        name for name in retained_values if PUBLISH_CREDENTIAL_NAME.fullmatch(name)
    )
    token_like_value_found = bool(TOKEN_VALUE.search(output_text))
    missing_runtime_secrets = sorted(
        name for name in EXPECTED_RUNTIME if not retained_values.get(name)
    )
    status = (
        "PASS" if not forbidden_names_remaining
        and not token_like_value_found
        and not missing_runtime_secrets else "FAIL"
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(output_text, encoding="utf-8")
    report = {
        "schema": "ai-energy-shared-env-validation/v2",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "output": OUTPUT.relative_to(ROOT).as_posix(),
        "status": status,
        "excluded_publish_credential_names": sorted(set(excluded)),
        "forbidden_publish_names_remaining": forbidden_names_remaining,
        "publish_token_like_value_found": token_like_value_found,
        "missing_runtime_secrets": missing_runtime_secrets,
        "retained_nonempty_secret_field_names": sorted(set(retained_secret_names)),
        "values_printed_or_logged": False,
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if status == "PASS" else 1)


if __name__ == "__main__":
    main()
