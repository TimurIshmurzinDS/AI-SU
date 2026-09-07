from pathlib import Path

from pydantic import BaseModel, Field


class OCRConfig(BaseModel):
    languages: list[str] = Field(
        default_factory=lambda: [
            "kaz",
            "rus",
            "eng",
        ]
    )

    dpi: int = 300

    # Full page OCR is intentional. The current Kazhydromet PDFs contain an
    # existing but broken font-to-Unicode text layer; partial OCR would keep it.
    full: bool = True

    tessdata: str | None = None


class OCRDoctorResult(BaseModel):
    ready: bool

    tessdata: str | None = None

    requested_languages: list[str] = Field(
        default_factory=list
    )

    available_languages: list[str] = Field(
        default_factory=list
    )

    selected_languages: list[str] = Field(
        default_factory=list
    )

    missing_languages: list[str] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )
