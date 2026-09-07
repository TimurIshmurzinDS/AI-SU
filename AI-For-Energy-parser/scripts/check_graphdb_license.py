from __future__ import annotations

from pathlib import Path
import sys


def main():
    path = Path("secrets/graphdb.license")

    print(f"License path: {path.resolve()}")

    if not path.exists():
        print("[ERROR] License path does not exist.")
        print(
            "Create the file with: "
            r'notepad secrets\graphdb.license'
        )
        raise SystemExit(2)

    if path.is_dir():
        print("[ERROR] graphdb.license is a DIRECTORY, not a file.")
        print(
            "Stop GraphDB and remove only this mistaken directory:"
        )
        print(
            r'  rmdir /s /q "secrets\graphdb.license"'
        )
        print(
            "Then create the real file:"
        )
        print(
            r'  notepad "secrets\graphdb.license"'
        )
        raise SystemExit(3)

    size = path.stat().st_size

    if size <= 0:
        print("[ERROR] License file is empty.")
        raise SystemExit(4)

    print("[OK] License is a regular file.")
    print(f"[OK] Size: {size} bytes")
    print(
        "[OK] Content was not printed."
    )


if __name__ == "__main__":
    main()
