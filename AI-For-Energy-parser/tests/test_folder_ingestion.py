from pathlib import Path

from src.sources.manual.folder import FolderIngestionService


def test_iter_files_recursive(tmp_path: Path):
    (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "b.json").write_text('{"x": 1}', encoding="utf-8")

    service = FolderIngestionService()

    names = {
        path.name
        for path in service.iter_files(tmp_path, recursive=True)
    }

    assert names == {"a.txt", "b.json"}
