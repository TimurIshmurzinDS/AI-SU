"""Export the latest locally persisted Agent Hub report matching a query fragment."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import text


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent_hub.db import get_engine  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("fragment")
    parser.add_argument("output", type=Path)
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    with get_engine().connect() as connection:
        row = connection.execute(
            text(
                "SELECT id, generated_at, status, title, content_markdown, content_json, "
                "source_refs_json, metrics_json FROM agent_reports "
                "WHERE content_json::text ILIKE :query OR title ILIKE :query "
                "ORDER BY generated_at DESC, id DESC LIMIT 1 OFFSET :offset"
            ),
            {"query": f"%{args.fragment}%", "offset": max(0, args.offset)},
        ).mappings().first()
    if row is None:
        print("NO_MATCH")
        return 1
    payload = dict(row)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(json.dumps({
        "report_id": payload["id"],
        "generated_at": payload["generated_at"],
        "status": payload["status"],
        "output": args.output.as_posix(),
    }, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
