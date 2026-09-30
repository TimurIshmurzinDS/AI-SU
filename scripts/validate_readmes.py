"""Validate public README files without changing repository state."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "release" / "readme_validation.json"
READMES = {
    "ROOT_README": ROOT / "README.md",
    "PARSER_README": ROOT / "AI-For-Energy-parser" / "README.md",
}
EXPECTED_URLS = (
    "https://github.com/TimurIshmurzinDS/AI-For-Energy",
    "https://huggingface.co/TimurIshmurzinDS/AI-Su-model-8b",
    "https://huggingface.co/datasets/TimurIshmurzinDS/AI-Su-dataset",
)
WINDOWS_USER_PATH = re.compile(r"(?i)[A-Z]:[/\\]Users[/\\]")
MARKDOWN_LINK = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def check_readme(name: str, path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    findings: list[dict] = []
    if WINDOWS_USER_PATH.search(text):
        findings.append({"code": "WINDOWS_ABSOLUTE_PATH", "severity": "FAIL"})
    if re.search(r"(?i)(?:sk-ant-|ghp_|hf_[A-Za-z0-9]{12,})", text):
        findings.append({"code": "SECRET_LIKE_TOKEN", "severity": "FAIL"})
    if name == "ROOT_README":
        for url in EXPECTED_URLS:
            if url not in text:
                findings.append({"code": "MISSING_CANONICAL_URL", "value": url, "severity": "FAIL"})
        required = (
            "Evidence pipeline", "LLM provider", "Installation", "Services and ports",
            "Research model and dataset", "Limitations", "Source and security policy",
            "Public-domain deployment",
        )
        for section in required:
            if section.casefold() not in text.casefold():
                findings.append({"code": "MISSING_SECTION", "value": section, "severity": "FAIL"})
        if "v0.2.1" in text and "histor" not in text.casefold():
            findings.append({"code": "STALE_CURRENT_MODEL_REFERENCE", "severity": "FAIL"})
    else:
        required = (
            "Source registry", "Supported inputs", "Water-resource facts", "Water quality",
            "Entity resolution", "Spatial rules", "Source safety policy", "Testing",
        )
        for section in required:
            if section.casefold() not in text.casefold():
                findings.append({"code": "MISSING_SECTION", "value": section, "severity": "FAIL"})

    for target in MARKDOWN_LINK.findall(text):
        target = target.strip()
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        clean = target.split("#", 1)[0]
        if not clean:
            continue
        resolved = (path.parent / clean).resolve()
        if not resolved.exists():
            findings.append({"code": "BROKEN_RELATIVE_LINK", "value": target, "severity": "FAIL"})

    commands = {
        "requirements-all.txt": ROOT / "requirements-all.txt",
        "frontend/package.json": ROOT / "frontend" / "package.json",
        "AI-For-Energy-parser/docker-compose.dwh.yml": ROOT / "AI-For-Energy-parser" / "docker-compose.dwh.yml",
        "AI-For-Energy-parser/docker-compose.graphdb.yml": ROOT / "AI-For-Energy-parser" / "docker-compose.graphdb.yml",
        "docker-compose.qgis.yml": ROOT / "docker-compose.qgis.yml",
        "src.cli": ROOT / "AI-For-Energy-parser" / "src" / "cli.py",
    }
    for label, required_path in commands.items():
        if label in text and not required_path.exists():
            findings.append({"code": "REFERENCED_COMMAND_FILE_MISSING", "value": label, "severity": "FAIL"})

    return {
        "path": path.relative_to(ROOT).as_posix(),
        "status": "PASS" if not any(x["severity"] == "FAIL" for x in findings) else "FAIL",
        "findings": findings,
    }


def main() -> None:
    result = {
        "schema": "ai-energy-readme-validation/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "checks": {name: check_readme(name, path) for name, path in READMES.items()},
    }
    result["status"] = "PASS" if all(x["status"] == "PASS" for x in result["checks"].values()) else "FAIL"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
