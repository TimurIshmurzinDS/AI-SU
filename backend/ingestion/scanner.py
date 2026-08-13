import hashlib
from pathlib import Path

from backend.core.config import settings
from backend.ingestion.models import SourceFile


SUPPORTED_EXTENSIONS = {
    ".csv",
    ".xlsx",
    ".pdf",
    ".txt",
    ".ttl",
    ".pie",
}


def calculate_sha256(path: Path) -> str:
    hasher = hashlib.sha256()

    with path.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            hasher.update(chunk)

    return hasher.hexdigest()


def scan_directory(
    directory: Path | None = None,
) -> list[SourceFile]:

    directory = directory or settings.source_dir

    if not directory.exists():
        raise FileNotFoundError(
            f"Directory does not exist: {directory}"
        )

    result: list[SourceFile] = []

    for path in sorted(directory.rglob("*")):

        if not path.is_file():
            continue

        extension = path.suffix.lower()

        if extension not in SUPPORTED_EXTENSIONS:
            continue

        result.append(
            SourceFile(
                name=path.name,
                path=path.resolve(),   # ← вот так
                extension=extension,
                size_bytes=path.stat().st_size,
                sha256=calculate_sha256(path),
            )
        )

    return result