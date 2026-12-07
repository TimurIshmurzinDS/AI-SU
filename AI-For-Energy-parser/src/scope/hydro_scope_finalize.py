from __future__ import annotations

import sys

from src.dwh.energy_assets import (
    sync_energy_assets,
)
from src.scope.hydro_dwh_prune import (
    prune_dwh_to_scope,
)
from src.scope.hydro_scope_cleanup import (
    cleanup_scope,
)


def finalize_scope(*, apply: bool = False) -> dict:
    cleanup = cleanup_scope(apply=apply)

    if not apply:
        return {"cleanup": cleanup}

    sync = sync_energy_assets()

    prune = prune_dwh_to_scope(
        cleanup[
            "legacy_visible_entity_ids"
        ]
    )

    return {
        "cleanup":
            cleanup,
        "dwh_sync":
            sync,
        "dwh_prune":
            prune,
    }


def main() -> None:
    import argparse

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    result = finalize_scope(apply=args.apply)

    print(
        "Ili-Balkhash Kazakhstan finalization"
    )

    for section, payload in result.items():
        print()
        print(
            f"[{section}]"
        )

        for key, value in payload.items():
            if key == "visible_entity_ids":
                continue
            print(
                f"{key}: {value}"
            )


if __name__ == "__main__":
    main()
