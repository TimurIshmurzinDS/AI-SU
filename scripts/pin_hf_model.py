"""Resolve and record an immutable Hugging Face model/tokenizer revision."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from huggingface_hub import HfApi, hf_hub_download


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "research/experiments/v0.2.1/model_pin.json"
FILES = (
    "config.json",
    "generation_config.json",
    "tokenizer_config.json",
    "tokenizer.json",
    "vocab.json",
    "merges.txt",
)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="Qwen/Qwen3-8B")
    parser.add_argument("--revision", default="b968826d9c46dd6066d109eabc6255188de91218")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "research/model-cache")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    info = HfApi().model_info(args.model, revision=args.revision)
    if info.sha != args.revision:
        raise RuntimeError(f"HF_REVISION_MISMATCH:{info.sha}:{args.revision}")
    files = {}
    for filename in FILES:
        path = Path(hf_hub_download(
            repo_id=args.model,
            filename=filename,
            revision=args.revision,
            cache_dir=args.cache_dir,
        ))
        files[filename] = {"sha256": sha(path), "bytes": path.stat().st_size}
    payload = {
        "schema": "ai-energy-hf-model-pin/v1",
        "model_id": args.model,
        "model_revision": args.revision,
        "tokenizer_revision": args.revision,
        "resolved_revision": info.sha,
        "resolved_at": datetime.now(timezone.utc).isoformat(),
        "library_name": info.library_name,
        "pipeline_tag": info.pipeline_tag,
        "files": files,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
