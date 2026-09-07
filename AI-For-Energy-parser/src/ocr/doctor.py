from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pymupdf

from src.ocr.models import (
    OCRConfig,
    OCRDoctorResult,
)


def _is_ascii_path(path: Path) -> bool:
    try:
        str(path).encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def _public_ascii_tessdata() -> Path:
    public = os.environ.get(
        "PUBLIC",
        r"C:\Users\Public",
    )

    return (
        Path(public)
        / "HydroDataPlatform"
        / "tessdata"
    )


def _mirror_to_ascii_path(
    source: Path,
    requested_languages: list[str],
) -> Path:
    """
    Tesseract/PyMuPDF on Windows can fail when tessdata is located below a
    Unicode user profile path. Mirror only the required traineddata files into
    an ASCII-only shared path.
    """
    target = _public_ascii_tessdata()

    target.mkdir(
        parents=True,
        exist_ok=True,
    )

    languages = set(
        requested_languages
    )

    # OSD is useful for orientation/script detection and cheap to preserve.
    languages.add("osd")

    copied = 0

    for language in languages:
        source_file = (
            source
            / f"{language}.traineddata"
        )

        if not source_file.exists():
            continue

        target_file = (
            target
            / source_file.name
        )

        if (
            not target_file.exists()
            or target_file.stat().st_size
            != source_file.stat().st_size
        ):
            shutil.copy2(
                source_file,
                target_file,
            )

            copied += 1

    if copied:
        print(
            f"[OCR] Mirrored {copied} traineddata file(s) "
            f"to ASCII-safe path: {target}"
        )

    return target


def _candidate_paths(
    configured: str | None,
) -> list[Path]:
    candidates = []

    if configured:
        candidates.append(
            Path(configured)
        )

    env_value = (
        os.environ.get(
            "TESSDATA_PREFIX"
        )
    )

    if env_value:
        candidates.append(
            Path(env_value)
        )

    try:
        detected = (
            pymupdf
            .get_tessdata(
                configured
            )
        )

        if detected:
            candidates.append(
                Path(
                    detected
                )
            )
    except Exception:
        pass

    candidates.extend(
        [
            Path(
                r"C:\Program Files\Tesseract-OCR\tessdata"
            ),
            Path(
                r"C:\Program Files (x86)\Tesseract-OCR\tessdata"
            ),
        ]
    )

    return candidates


def _resolve_tessdata(
    configured: str | None,
    requested_languages: list[str],
) -> Path | None:
    seen = set()

    for candidate in _candidate_paths(
        configured
    ):
        try:
            resolved = (
                candidate
                .expanduser()
                .resolve()
            )
        except Exception:
            continue

        key = str(
            resolved
        ).casefold()

        if key in seen:
            continue

        seen.add(
            key
        )

        if (
            not resolved.exists()
            or not resolved.is_dir()
        ):
            continue

        if (
            os.name == "nt"
            and not _is_ascii_path(
                resolved
            )
        ):
            try:
                mirrored = (
                    _mirror_to_ascii_path(
                        resolved,
                        requested_languages,
                    )
                )

                if (
                    mirrored.exists()
                    and mirrored.is_dir()
                ):
                    return mirrored

            except Exception:
                # Fall through to the original path; doctor will report the
                # real runtime failure below.
                pass

        return resolved

    return None


def available_languages(
    tessdata: Path,
) -> list[str]:
    return sorted(
        path.stem
        for path
        in tessdata.glob(
            "*.traineddata"
        )
    )


def choose_languages(
    requested: list[str],
    available: list[str],
) -> tuple[
    list[str],
    list[str],
]:
    available_set = set(
        available
    )

    selected = [
        language
        for language
        in requested
        if language
        in available_set
    ]

    missing = [
        language
        for language
        in requested
        if language
        not in available_set
    ]

    return (
        selected,
        missing,
    )


def _runtime_language_probe(
    tessdata: Path,
) -> tuple[
    bool,
    list[str],
    str | None,
]:
    """
    Ask the real Tesseract executable to load the directory. This catches
    Windows path/encoding problems that pathlib cannot detect.
    """
    executable = shutil.which(
        "tesseract"
    )

    if not executable:
        return (
            False,
            [],
            (
                "tesseract.exe is not available "
                "on PATH."
            ),
        )

    try:
        result = subprocess.run(
            [
                executable,
                "--tessdata-dir",
                str(tessdata),
                "--list-langs",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except Exception as exc:
        return (
            False,
            [],
            f"Tesseract runtime probe failed: {exc}",
        )

    output = "\n".join(
        [
            result.stdout or "",
            result.stderr or "",
        ]
    )

    if result.returncode != 0:
        return (
            False,
            [],
            output.strip()
            or (
                "Tesseract runtime probe "
                f"returned {result.returncode}."
            ),
        )

    languages = []

    for line in (
        result.stdout
        or ""
    ).splitlines():
        item = line.strip()

        if (
            not item
            or item.casefold().startswith(
                "list of available languages"
            )
        ):
            continue

        languages.append(
            item
        )

    return (
        True,
        sorted(
            set(languages)
        ),
        None,
    )


def doctor(
    config: OCRConfig | None = None,
) -> OCRDoctorResult:
    config = (
        config
        or OCRConfig()
    )

    tessdata = (
        _resolve_tessdata(
            config.tessdata,
            config.languages,
        )
    )

    if tessdata is None:
        return OCRDoctorResult(
            ready=False,
            requested_languages=(
                config.languages
            ),
            warnings=[
                (
                    "Tesseract tessdata directory "
                    "was not found."
                )
            ],
        )

    file_languages = (
        available_languages(
            tessdata
        )
    )

    (
        selected,
        missing,
    ) = choose_languages(
        config.languages,
        file_languages,
    )

    warnings = []

    if missing:
        warnings.append(
            (
                "Missing requested Tesseract "
                "language packs: "
                + ", ".join(
                    missing
                )
            )
        )

    runtime_ok, runtime_languages, runtime_error = (
        _runtime_language_probe(
            tessdata
        )
    )

    if not runtime_ok:
        warnings.append(
            (
                "Tesseract runtime could not "
                "load tessdata: "
                + str(runtime_error)
            )
        )

    # Only claim selected languages if the real engine also sees them.
    if runtime_ok:
        runtime_set = set(
            runtime_languages
        )

        selected = [
            language
            for language
            in selected
            if language
            in runtime_set
        ]

        missing = [
            language
            for language
            in config.languages
            if language
            not in selected
        ]

    language_ready = any(
        language
        in selected
        for language
        in [
            "kaz",
            "rus",
        ]
    )

    if not language_ready:
        warnings.append(
            (
                "Neither kaz nor rus OCR "
                "language data is available "
                "to the real Tesseract runtime."
            )
        )

    # Ensure PyMuPDF OCR receives the safe path in this process.
    os.environ[
        "TESSDATA_PREFIX"
    ] = str(
        tessdata
    )

    return OCRDoctorResult(
        ready=(
            runtime_ok
            and bool(selected)
            and language_ready
        ),
        tessdata=str(
            tessdata
        ),
        requested_languages=(
            config.languages
        ),
        available_languages=(
            runtime_languages
            if runtime_ok
            else file_languages
        ),
        selected_languages=(
            selected
        ),
        missing_languages=(
            missing
        ),
        warnings=warnings,
    )
