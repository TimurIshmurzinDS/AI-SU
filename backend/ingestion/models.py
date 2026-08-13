from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class SourceFile(BaseModel):
    name: str
    path: Path
    extension: str
    size_bytes: int
    sha256: str


class ParsedFile(BaseModel):
    source: SourceFile
    content_type: str

    content: str | None = None

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )