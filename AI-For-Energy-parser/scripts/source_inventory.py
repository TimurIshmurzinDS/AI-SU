from __future__ import annotations

import argparse
import csv
import hashlib
import json
import zipfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook


SUPPORTED = {".xlsx", ".xls", ".csv", ".json", ".jsonl", ".parquet", ".geojson", ".zip", ".pdf"}
GENERATED = {"aiforenergy_data_export.zip", "source_metrics.csv"}


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def classify(path: Path) -> tuple[str, str, str]:
    if path.name in GENERATED:
        return "GENERATED_EXPORT", "none", "generated platform export/metrics"
    if path.name == "HydroPosts_IBB.zip":
        return "ARCHIVE_WITH_SOURCE_DATA", "python -m src.cli import-hydroposts-ibb", "Ile-Balkhash hydrology"
    if path.suffix.casefold() == ".pdf":
        return "SOURCE_DOCUMENT", "src.importers.datainfoparse", "hydrology/hydropower document evidence"
    if path.name == "Выгрузка-02.2026.xlsx":
        return "SOURCE_DATA", "src.importers.datainfoparse (restricted PII projection)", "restricted application records"
    if path.suffix.casefold() in {".xlsx", ".xls", ".csv", ".json", ".jsonl", ".parquet", ".geojson"}:
        return "SOURCE_DATA", "src.importers.datainfoparse", "energy/hydropower source data"
    return "UNKNOWN", "none", "unknown"


def profile_csv(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    encoding = "utf-8-sig"
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError:
        encoding = "cp1251"
        text = raw.decode(encoding)
    sample = text[:65536]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    rows = list(csv.reader(text.splitlines(), delimiter=delimiter))
    header = rows[0] if rows else []
    data = rows[1:] if rows else []
    missing = {
        str(name): sum(index >= len(row) or not row[index].strip() for row in data)
        for index, name in enumerate(header)
    }
    duplicates = len(data) - len({tuple(row) for row in data})
    return {
        "encoding": encoding,
        "delimiter": delimiter,
        "header": header,
        "rows": len(data),
        "columns": len(header),
        "missing_by_column": missing,
        "duplicate_rows": duplicates,
    }


def profile_excel(path: Path) -> dict[str, Any]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    sheets: list[dict[str, Any]] = []
    for sheet in workbook.worksheets:
        iterator = sheet.iter_rows(values_only=True)
        header: list[Any] = []
        header_row = None
        data_rows = 0
        duplicate_rows = 0
        seen: set[tuple[str, ...]] = set()
        missing: Counter[int] = Counter()
        numeric: Counter[int] = Counter()
        dates: Counter[int] = Counter()
        for row_number, row in enumerate(iterator, start=1):
            if not any(value not in (None, "") for value in row):
                continue
            if header_row is None:
                header_row = row_number
                header = [json_value(value) for value in row]
                continue
            data_rows += 1
            normalized = tuple("" if value is None else str(json_value(value)) for value in row)
            if normalized in seen:
                duplicate_rows += 1
            else:
                seen.add(normalized)
            for index in range(len(header)):
                value = row[index] if index < len(row) else None
                if value in (None, ""):
                    missing[index] += 1
                elif isinstance(value, bool):
                    pass
                elif isinstance(value, (int, float)):
                    numeric[index] += 1
                elif isinstance(value, (datetime, date)):
                    dates[index] += 1
        names = [str(value) if value not in (None, "") else f"column_{index + 1}" for index, value in enumerate(header)]
        sheets.append(
            {
                "name": sheet.title,
                "meaningful": data_rows > 0 and bool(header),
                "header_row": header_row,
                "rows": data_rows,
                "columns": names,
                "numeric_columns": [names[i] for i, count in numeric.items() if count > 0],
                "date_columns": [names[i] for i, count in dates.items() if count > 0],
                "missing_by_column": {names[i]: missing[i] for i in range(len(names))},
                "duplicate_rows": duplicate_rows,
            }
        )
    workbook.close()
    return {"sheets": sheets, "sheet_count": len(sheets), "rows": sum(item["rows"] for item in sheets)}


def profile_pdf(path: Path) -> dict[str, Any]:
    try:
        import pymupdf

        document = pymupdf.open(path)
        pages_with_text = 0
        text_characters = 0
        for page in document:
            text = page.get_text() or ""
            text_characters += len(text)
            pages_with_text += bool(text.strip())
        result = {
            "pages": document.page_count,
            "pages_with_text": pages_with_text,
            "text_characters": text_characters,
            "metadata": {str(key): str(value) for key, value in (document.metadata or {}).items()},
        }
        document.close()
        return result
    except Exception as exc:
        return {"inspection_error": f"{type(exc).__name__}: {exc}"}


def profile_zip(path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(path) as archive:
        members = [item for item in archive.infolist() if not item.is_dir()]
        return {
            "members": [{"name": item.filename, "size": item.file_size} for item in members],
            "member_count": len(members),
            "uncompressed_bytes": sum(item.file_size for item in members),
        }


def load_manifest_index(repo: Path) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    root = repo / "storage" / "bronze" / "manifests"
    for path in root.rglob("*.json") if root.exists() else []:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            sha = payload.get("sha256")
            if sha:
                result.setdefault(sha, []).append(str(path.relative_to(repo)))
        except (OSError, json.JSONDecodeError):
            continue
    return result


def build(repo: Path) -> dict[str, Any]:
    manifests = load_manifest_index(repo)
    files = sorted(
        (path for path in repo.iterdir() if path.is_file() and path.suffix.casefold() in SUPPORTED),
        key=lambda path: path.name.casefold(),
    )
    items = []
    for path in files:
        sha = checksum(path)
        role, importer, domain = classify(path)
        bronze_candidates = list((repo / "storage" / "bronze" / "objects" / sha[:2] / sha).glob("original.*"))
        detail: dict[str, Any] = {}
        if path.suffix.casefold() in {".xlsx", ".xls"}:
            detail = profile_excel(path)
        elif path.suffix.casefold() == ".csv":
            detail = profile_csv(path)
        elif path.suffix.casefold() == ".pdf":
            detail = profile_pdf(path)
        elif path.suffix.casefold() == ".zip":
            detail = profile_zip(path)
        items.append(
            {
                "path": str(path.resolve()),
                "format": path.suffix.casefold().lstrip("."),
                "size": path.stat().st_size,
                "checksum": sha,
                "role": role,
                "already_ingested": bool(manifests.get(sha)),
                "existing_bronze_object": str(bronze_candidates[0].relative_to(repo)) if bronze_candidates else None,
                "existing_import_manifests": manifests.get(sha, []),
                "importer_connector": importer,
                "expected_domain": domain,
                "profile": detail,
            }
        )
    return {
        "generated_at": datetime.now().astimezone().isoformat(),
        "root": str(repo),
        "file_count_by_type": dict(sorted(Counter(item["format"] for item in items).items())),
        "role_counts": dict(sorted(Counter(item["role"] for item in items).items())),
        "files": items,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("repo", nargs="?", default=".")
    args = parser.parse_args()
    repo = Path(args.repo).resolve()
    report = build(repo)
    root = repo / "storage" / "orchestration" / "source_inventory"
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = root / f"source_inventory_{stamp}.json"
    content = json.dumps(report, ensure_ascii=False, indent=2)
    path.write_text(content, encoding="utf-8")
    (root / "latest.json").write_text(content, encoding="utf-8")
    print(path)
    print(json.dumps({"file_count_by_type": report["file_count_by_type"], "role_counts": report["role_counts"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
