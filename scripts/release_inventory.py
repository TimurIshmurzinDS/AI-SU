"""Create a non-destructive publication inventory for AI-For-Energy.

This script never deletes, moves, or rewrites source artifacts.  It records
sizes and conservative release classifications so cleanup can be reviewed
before a separate action is authorized.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release"
MANIFESTS = OUT / "manifests"

CATEGORIES = {
    "GITHUB_PUBLIC",
    "HF_MODEL",
    "HF_DATASET",
    "LOCAL_RESEARCH_ARCHIVE",
    "GENERATED_DELETE",
    "SECRET_OR_SENSITIVE",
    "LICENSE_REVIEW",
    "UNKNOWN_REVIEW",
}

ACTIVE_PROTECTED = (
    "research/checkpoints/qwen3-8b-qlora-v0.2.3/full-282",
    "research/runs/calibration-v0.2.3",
    "research/runs/finetuned-dev-v0.2.3",
    "research/training/v0.2.3",
)

TEXT_SUFFIXES = {
    ".cfg", ".css", ".csv", ".env", ".example", ".html", ".ini",
    ".jinja", ".js", ".json", ".jsonl", ".md", ".ps1", ".py",
    ".sh", ".sql", ".toml", ".ts", ".tsx", ".txt", ".yaml", ".yml",
}

SECRET_PATTERNS = {
    "PRIVATE_KEY": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "ANTHROPIC_KEY": re.compile(r"sk-ant-[A-Za-z0-9_-]{12,}"),
    "OPENAI_STYLE_KEY": re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    "AUTH_HEADER": re.compile(r"(?i)authorization\s*[:=]\s*bearer\s+[A-Za-z0-9._-]{12,}"),
    "PASSWORD_ASSIGNMENT": re.compile(r"(?i)(?:password|passwd|pwd)\s*[:=]\s*[^\s${}<]{6,}"),
}
MACHINE_PATH = re.compile(r"(?i)[A-Z]:\\Users\\[^\\\s]+\\")


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix() if path != ROOT else "."


def tree_stats(path: Path) -> tuple[int, int]:
    if path.is_file():
        try:
            return 1, path.stat().st_size
        except OSError:
            return 0, 0
    count = 0
    size = 0
    for base, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            try:
                size += (Path(base) / name).stat().st_size
                count += 1
            except OSError:
                pass
    return count, size


def classify(path: Path) -> tuple[str, str, bool, bool]:
    p = rel(path)
    low = p.lower()
    name = path.name.lower()

    if p == ".git":
        return "UNKNOWN_REVIEW", "Git metadata; never copy into a release staging tree.", False, True
    if any(p == x or p.startswith(x + "/") for x in ACTIVE_PROTECTED):
        return "LOCAL_RESEARCH_ARCHIVE", "Active/frozen model-selection evidence; protected from cleanup.", False, True
    if low in {".env", "ai-for-energy-parser/.env"} or "/secrets" in low or name.endswith(".license"):
        return "SECRET_OR_SENSITIVE", "Credential, environment, or license material; exclude from public release.", False, False
    if name in {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build"}:
        return "GENERATED_DELETE", "Reproducible cache/build output.", True, False
    if name == "node_modules" or ".venv" in name or name == "venv":
        return "GENERATED_DELETE", "Reproducible dependency environment; keep while active development needs it.", False, False
    if low.startswith("research/model-cache"):
        return "GENERATED_DELETE", "Download cache; removable only after model selection/deployment is frozen.", False, False
    if low.startswith("research/checkpoints") or low.startswith("research/runs") or low.startswith("research/experiments"):
        return "LOCAL_RESEARCH_ARCHIVE", "Research/model-selection history; archive locally, do not publish wholesale.", False, True
    if low.startswith("research/datasets/sft-v0.2.3"):
        return "LICENSE_REVIEW", "HF dataset candidate pending source-family redistribution audit.", False, True
    if low.startswith("research/datasets") or low.startswith("research/snapshots"):
        return "LOCAL_RESEARCH_ARCHIVE", "Dataset/snapshot lineage; public subset requires license review.", False, True
    if low.startswith("ai-for-energy-parser/storage") or low in {"storage", "backend/data/source", "graphdb/import"}:
        return "LOCAL_RESEARCH_ARCHIVE", "Raw/derived runtime data; preserve locally and publish only licensed derivatives.", False, True
    if low.startswith("transfer") or low.startswith(".cleanup-backups"):
        return "LOCAL_RESEARCH_ARCHIVE", "Local hand-off/backup material; manual retention review required.", False, True
    if low.startswith("release/hf-model"):
        return "HF_MODEL", "Dedicated PEFT adapter staging area.", False, True
    if low.startswith("release/hf-dataset"):
        return "HF_DATASET", "Dedicated dataset staging area; publication remains blocked by license gate.", False, True
    if low.startswith("release"):
        return "GITHUB_PUBLIC", "Compact release manifests, cards, and validation reports.", False, True
    if p in {"backend", "frontend", "AI-For-Energy-parser", "scripts", "tests", "docs", "qgis", "graphdb", "mapshape"}:
        return "GITHUB_PUBLIC", "Application or reproducibility source tree; generated/data exclusions still apply.", False, True
    if path.is_file() and path.suffix.lower() in {".safetensors", ".pt", ".pth", ".bin"}:
        return "HF_MODEL", "Model artifact; never ordinary GitHub Git.", False, True
    if path.is_file() and (path.suffix.lower() in TEXT_SUFFIXES or name in {"dockerfile", ".gitignore"}):
        return "GITHUB_PUBLIC", "Repository source/config/document candidate; validator must still scan it.", False, True
    return "UNKNOWN_REVIEW", "No safe automatic classification rule.", False, False


def git_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, text=True, capture_output=True, check=True
    )
    return [x for x in result.stdout.splitlines() if x]


def scan_public_risks(tracked: list[str]) -> tuple[list[dict], list[dict]]:
    secrets: list[dict] = []
    machine_paths: list[dict] = []
    for item in tracked:
        path = ROOT / item
        low = item.lower()
        if low.endswith(".license") or (
            "/secrets/" in f"/{low}" and path.name.casefold() != "readme.md"
        ):
            secrets.append({"path": item, "type": "TRACKED_LICENSE_OR_SECRET_FILE", "remediation": "remove from public index; preserve locally"})
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            if path.stat().st_size > 5 * 1024 * 1024:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for kind, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                secrets.append({"path": item, "type": kind, "remediation": "manual review and credential rotation if genuine"})
        if MACHINE_PATH.search(text):
            machine_paths.append({"path": item, "type": "WINDOWS_USER_ABSOLUTE_PATH", "remediation": "replace with project-relative/configured path in public artifact"})
    # Do not duplicate path/type findings.
    unique_secrets = list({(x["path"], x["type"]): x for x in secrets}.values())
    unique_paths = list({(x["path"], x["type"]): x for x in machine_paths}.values())
    return sorted(unique_secrets, key=lambda x: (x["path"], x["type"])), sorted(unique_paths, key=lambda x: x["path"])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    MANIFESTS.mkdir(parents=True, exist_ok=True)
    tracked = git_files()

    targets: list[Path] = sorted(ROOT.iterdir(), key=lambda p: p.name.lower())
    for parent_rel in ("research", "research/checkpoints", "research/runs", "research/experiments", "AI-For-Energy-parser/storage"):
        parent = ROOT / parent_rel
        if parent.is_dir():
            targets.extend(sorted(parent.iterdir(), key=lambda p: p.name.lower()))

    seen: set[str] = set()
    items: list[dict] = []
    for path in targets:
        p = rel(path)
        if p in seen:
            continue
        seen.add(p)
        category, reason, deletable, reproducibility = classify(path)
        assert category in CATEGORIES
        count, size = tree_stats(path)
        items.append({
            "path": p,
            "bytes": size,
            "file_count": count,
            "category": category,
            "reason": reason,
            "delete_candidate_now": deletable,
            "needed_for_reproducibility": reproducibility,
        })

    total_files, total_bytes = tree_stats(ROOT)
    tracked_sizes = []
    for item in tracked:
        path = ROOT / item
        if path.is_file():
            try:
                tracked_sizes.append({"path": item, "bytes": path.stat().st_size})
            except OSError:
                pass
    tracked_sizes.sort(key=lambda x: x["bytes"], reverse=True)
    secrets, machine_paths = scan_public_risks(tracked)
    category_bytes = Counter()
    category_files = Counter()
    for item in items:
        category_bytes[item["category"]] += item["bytes"]
        category_files[item["category"]] += item["file_count"]

    inventory = {
        "schema": "ai-energy-release-inventory/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "DRY_RUN_ONLY",
        "root": "<PROJECT_ROOT>",
        "project": {"bytes": total_bytes, "file_count": total_files},
        "active_protected_paths": list(ACTIVE_PROTECTED),
        "classifications": items,
        "category_totals_note": "Nested inventory rows overlap; totals are descriptive and must not be summed into project size.",
        "category_totals": {
            key: {"bytes": category_bytes[key], "file_count": category_files[key]}
            for key in sorted(CATEGORIES)
        },
        "git": {
            "tracked_file_count": len(tracked),
            "tracked_over_10mb": [x for x in tracked_sizes if x["bytes"] > 10 * 1024 * 1024],
            "tracked_over_50mb": [x for x in tracked_sizes if x["bytes"] > 50 * 1024 * 1024],
            "tracked_over_100mb": [x for x in tracked_sizes if x["bytes"] > 100 * 1024 * 1024],
        },
        "security": {
            "findings": secrets,
            "git_history_secret_risk": any(x["type"] == "TRACKED_LICENSE_OR_SECRET_FILE" for x in secrets),
            "values_redacted": True,
        },
        "machine_paths": {"findings": machine_paths, "values_redacted": True},
        "pre_inventory_cleanup": {
            "files": [".tmp-entity-auth.json", ".tmp-map-auth.json", ".tmp-openapi.json", "openapi-local.json"],
            "reason": "Untracked root-local auth/OpenAPI diagnostics removed before the detailed contract was received.",
            "estimated_bytes": 270669,
        },
        "portable_container": {
            "schema": "ai-su-portable-container-release/v1",
            "source_revision": subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                capture_output=True, check=True,
            ).stdout.strip(),
            "source_dirty": bool(subprocess.run(
                ["git", "status", "--porcelain"], cwd=ROOT, text=True,
                capture_output=True, check=True,
            ).stdout.strip()),
            "application_image": "ai-su-app:local",
            "base_images": ["node:22-bookworm-slim", "python:3.12-slim-bookworm"],
            "service_images": [
                "postgres:17-bookworm", "postgres:16-bookworm",
                "ontotext/graphdb:11.4.3", "qgis/qgis-server:3.44.14-noble",
                "nginx:1.27-alpine",
            ],
            "profiles": ["core", "full"],
            "dataset_repository": "TimurIshmurzinDS/AI-Su-dataset",
            "model_repository": "TimurIshmurzinDS/AI-Su-model-8b",
            "private_env_in_public_release": False,
        },
    }
    (OUT / "inventory.json").write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def mib(value: int) -> str:
        return f"{value / 1024 / 1024:,.2f} MiB"

    lines = [
        "# AI-For-Energy release inventory (dry run)", "",
        f"Generated: `{inventory['created_at']}`", "",
        "No source artifact was moved or deleted by this inventory run.", "",
        f"Project size: **{mib(total_bytes)}** across **{total_files:,} files** (excluding `.git` contents).", "",
        "## Classification", "",
        "| Path | Size | Files | Category | Delete now | Reproducibility | Reason |",
        "|---|---:|---:|---|---|---|---|",
    ]
    for item in items:
        lines.append(
            f"| `{item['path']}` | {mib(item['bytes'])} | {item['file_count']:,} | "
            f"{item['category']} | {'yes' if item['delete_candidate_now'] else 'no'} | "
            f"{'yes' if item['needed_for_reproducibility'] else 'no'} | {item['reason']} |"
        )
    lines += ["", "## Git large-file audit", ""]
    for threshold in (10, 50, 100):
        rows = inventory["git"][f"tracked_over_{threshold}mb"]
        lines.append(f"- Tracked files >{threshold} MiB: **{len(rows)}**")
        for row in rows[:50]:
            lines.append(f"  - `{row['path']}` — {mib(row['bytes'])}")
    lines += ["", "## Security and portability", ""]
    lines.append(f"- Secret/sensitive findings (values suppressed): **{len(secrets)}**")
    for finding in secrets:
        lines.append(f"  - `{finding['path']}` — {finding['type']} — {finding['remediation']}")
    lines.append(f"- Tracked files containing Windows user paths: **{len(machine_paths)}**")
    for finding in machine_paths[:100]:
        lines.append(f"  - `{finding['path']}` — {finding['remediation']}")
    lines += [
        "", "## Dry-run cleanup decision", "",
        "- Active v0.2.3 training/evaluation artifacts: **PROTECTED**.",
        "- Research history and raw diagnostics: **ARCHIVE, DO NOT DELETE**.",
        "- Dataset publication: **BLOCKED_PENDING_LICENSE_REVIEW**.",
        "- Repository license: **LICENSE_DECISION_REQUIRED** unless a valid license is supplied by the owner.",
        "- Git history: **GIT_HISTORY_SECRET_RISK** because a license/secret-like file is tracked; history is not rewritten automatically.",
        "- UNKNOWN_REVIEW items: never delete automatically.",
    ]
    (OUT / "inventory.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    checkpoint_plan = {
        "schema": "ai-energy-checkpoint-cleanup-plan/v1",
        "created_at": inventory["created_at"],
        "mode": "DRY_RUN_ONLY",
        "model_selection_complete": False,
        "protected": list(ACTIVE_PROTECTED),
        "keep": [
            "selected final adapter (selection pending)",
            "checkpoint/model-selection hashes and manifests",
            "paper/reproducibility evidence checkpoints",
        ],
        "archive": [
            "v0.2.1 failed fine-tuning",
            "v0.2.2 contract/sampler comparisons",
            "structural diagnostics and opaque-ID degeneration evidence",
            "v0.2.3 transition artifacts",
        ],
        "delete_candidates": [],
        "blocker": "FINAL_MODEL_SELECTION_PENDING",
    }
    (MANIFESTS / "checkpoint_cleanup_plan.json").write_text(
        json.dumps(checkpoint_plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(json.dumps({
        "inventory": rel(OUT / "inventory.json"),
        "report": rel(OUT / "inventory.md"),
        "checkpoint_plan": rel(MANIFESTS / "checkpoint_cleanup_plan.json"),
        "project_bytes": total_bytes,
        "project_files": total_files,
        "security_findings": len(secrets),
        "machine_path_files": len(machine_paths),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
