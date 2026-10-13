"""Run one non-persistent Claude research-agent smoke query."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent_hub.decision_pipeline import AnthropicRuntime  # noqa: E402
from backend.agent_hub.research_agent import run_claude_research  # noqa: E402
from backend.llm.service import project_anthropic_key, project_claude_model  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--question",
        default="Какие есть реки в Иле-Балхашском бассейне?",
    )
    args = parser.parse_args()
    runtime = AnthropicRuntime(
        model=project_claude_model() or "",
        api_key=project_anthropic_key(),
    )
    result = run_claude_research(args.question, user_id=None, runtime=runtime)
    print(result["report"])
    print(
        json.dumps(
            {
                "decision_state": result["decision_state"],
                "metadata": result["metadata"],
                "evidence": [
                    {
                        "evidence_id": item.get("evidence_id"),
                        "tool": item.get("tool"),
                        "status": item.get("status"),
                        "result_count": item.get("result_count"),
                    }
                    for item in result["evidence"]["agentic_tools"]
                ],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
