from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class TailStage:
    name: str
    command: list[str]
    status: str = "PENDING"
    seconds: float = 0.0
    error: str | None = None
    return_code: int | None = None


def resolve_datainfoparse_zip(
    explicit: str | None,
) -> str | None:
    value = (
        explicit
        or os.getenv("DATAINFOPARSE_ZIP")
    )
    if not value:
        return None
    return str(Path(value).expanduser())


def resolve_datainfoparse_input(
    explicit: str | None,
    *,
    search_root: str | Path = ".",
) -> str | None:
    configured = resolve_datainfoparse_zip(explicit)
    if configured:
        return configured
    root = Path(search_root).resolve()
    if (root / "DataAugust.xlsx").is_file():
        return str(root)
    return None


def build_tail_commands(
    zip_path: str | None,
    *,
    apply: bool,
    ocr_scanned: bool = False,
    hydroposts_path: str | None = None,
    hydro_registry_path: str | None = None,
) -> list[TailStage]:
    py = sys.executable

    stages: list[TailStage] = []
    if zip_path:
        importer = [
            py,
            "-m",
            "src.importers.datainfoparse",
            zip_path,
        ]

        if apply:
            importer.append("--apply")
            if ocr_scanned:
                importer.append("--ocr-scanned")

        stages.append(TailStage(name="datainfoparse-bundle", command=importer))

    if not apply:
        if hydroposts_path:
            stages.append(
                TailStage(
                    name="hydroposts-ibb-preview",
                    command=[py, "-m", "src.cli", "inspect-hydroposts-ibb", "--path", hydroposts_path],
                )
            )
        if hydro_registry_path:
            stages.append(
                TailStage(
                    name="kz-hydro-registry-preview",
                    command=[py, "-m", "src.importers.kz_hydro_registry", hydro_registry_path],
                )
            )
        return stages

    if zip_path:
        stages.append(
            TailStage(
                name="datainfoparse-reconcile",
                command=[py, "-m", "src.importers.datainfoparse_reconcile"],
            )
        )
    if hydroposts_path:
        stages.append(
            TailStage(
                name="hydroposts-ibb-import",
                command=[py, "-m", "src.cli", "import-hydroposts-ibb", "--path", hydroposts_path],
            )
        )
    if hydro_registry_path:
        stages.append(
            TailStage(
                name="kz-hydro-registry-import",
                command=[py, "-m", "src.importers.kz_hydro_registry", hydro_registry_path, "--apply"],
            )
        )
    stages.append(
        TailStage(
            name="temporal-views-refresh",
            command=[py, "-m", "src.dwh.temporal_views"],
        )
    )
    stages.extend([
        TailStage(
            name="energy-dwh-sync",
            command=[
                py,
                "-m",
                "src.dwh.energy_assets",
                "sync",
            ],
        ),
        TailStage(
            name="graph-build-final",
            command=[
                py,
                "-m",
                "src.cli",
                "graph-build",
            ],
        ),
        TailStage(
            name="graph-load-final",
            command=[
                py,
                "-m",
                "src.cli",
                "graph-load",
            ],
        ),
        TailStage(
            name="production-check-final",
            command=[
                py,
                "-m",
                "src.cli",
                "production-check",
                "--strict",
            ],
        ),
    ])

    return stages


def execute_tail(
    zip_path: str | None,
    *,
    apply: bool,
    ocr_scanned: bool = False,
    hydroposts_path: str | None = None,
    hydro_registry_path: str | None = None,
    executor=None,
) -> list[TailStage]:
    stages = build_tail_commands(
        zip_path,
        apply=apply,
        ocr_scanned=ocr_scanned,
        hydroposts_path=hydroposts_path,
        hydro_registry_path=hydro_registry_path,
    )

    for index, stage in enumerate(stages):
        started = time.perf_counter()

        try:
            if executor is not None:
                code, error = executor(stage)
            else:
                completed = subprocess.run(
                    stage.command,
                    check=False,
                )
                code = completed.returncode
                error = None

            stage.return_code = int(code)

            if code == 0:
                stage.status = "SUCCESS"
            else:
                stage.status = "FAILED"
                stage.error = (
                    error
                    or f"exit_code={code}"
                )

        except Exception as exc:
            stage.status = "FAILED"
            stage.return_code = -1
            stage.error = str(exc)

        stage.seconds = round(
            time.perf_counter() - started,
            3,
        )

        if stage.status == "FAILED":
            for remaining in stages[index + 1:]:
                remaining.status = "SKIPPED"
                remaining.error = (
                    f"blocked_by={stage.name}"
                )
            break

    return stages
