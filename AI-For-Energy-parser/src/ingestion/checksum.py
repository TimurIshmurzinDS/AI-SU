import hashlib
from pathlib import Path


BUFFER_SIZE = 1024 * 1024


def calculate_sha256(path: str | Path) -> str:
    file_path = Path(path)

    sha256 = hashlib.sha256()

    with file_path.open("rb") as file:
        while chunk := file.read(BUFFER_SIZE):
            sha256.update(chunk)

    return sha256.hexdigest()