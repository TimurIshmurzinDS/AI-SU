from pathlib import Path
import zipfile

from src.web_assets.zip_safety import (
    SafeZipExtractor,
)


def test_safe_zip_extracts_normal_member(tmp_path):
    archive = (
        tmp_path
        / "safe.zip"
    )

    with zipfile.ZipFile(
        archive,
        "w",
    ) as zf:
        zf.writestr(
            "data/file.csv",
            "a,b\n1,2\n",
        )

    output = (
        tmp_path
        / "out"
    )

    result = (
        SafeZipExtractor()
        .inspect_and_extract(
            zip_path=archive,
            output_root=output,
        )
    )

    assert (
        result[
            "members_extracted"
        ]
        == 1
    )

    assert (
        output
        / "data"
        / "file.csv"
    ).exists()


def test_zip_path_traversal_is_rejected(tmp_path):
    archive = (
        tmp_path
        / "unsafe.zip"
    )

    with zipfile.ZipFile(
        archive,
        "w",
    ) as zf:
        zf.writestr(
            "../evil.txt",
            "evil",
        )

    output = (
        tmp_path
        / "out"
    )

    result = (
        SafeZipExtractor()
        .inspect_and_extract(
            zip_path=archive,
            output_root=output,
        )
    )

    assert (
        result[
            "members_rejected"
        ]
        == 1
    )

    assert not (
        tmp_path
        / "evil.txt"
    ).exists()
