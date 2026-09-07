from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from src.canonical.relations import (
    CanonicalAssertion,
    CanonicalRelation,
)


SEMANTIC_RELATIONS = Path(
    "storage/canonical/semantic/relations.jsonl"
)

SEMANTIC_ASSERTIONS = Path(
    "storage/canonical/semantic/assertions.jsonl"
)

ROOT_RELATIONS = Path(
    "storage/canonical/relations.jsonl"
)

ROOT_ASSERTIONS = Path(
    "storage/canonical/assertions.jsonl"
)


def _load(
    path: Path,
    model_cls,
    id_field: str,
):
    result = {}

    if not path.exists():
        return result

    for line_number, line in enumerate(
        path.read_text(
            encoding="utf-8"
        ).splitlines(),
        start=1,
    ):
        if not line.strip():
            continue

        payload = json.loads(
            line
        )

        try:
            model = model_cls.model_validate(
                payload
            )
        except Exception as exc:
            raise RuntimeError(
                f"Invalid record in {path} "
                f"line {line_number}: {exc}"
            ) from exc

        result[
            getattr(
                model,
                id_field,
            )
        ] = model

    return result


def _backup(
    path: Path,
):
    if not path.exists():
        return None

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    backup = path.with_name(
        path.stem
        + "_before_v13_6b_1_"
        + timestamp
        + path.suffix
    )

    shutil.copy2(
        path,
        backup,
    )

    return backup


def _dump_model(
    model,
):
    return model.model_dump(
        mode="json"
    )


def _merge(
    primary: dict,
    secondary: dict,
    *,
    kind: str,
):
    merged = dict(
        primary
    )

    inserted = 0
    reused = 0

    for key, model in secondary.items():
        existing = merged.get(
            key
        )

        if existing is None:
            merged[
                key
            ] = model

            inserted += 1
            continue

        if (
            _dump_model(
                existing
            )
            != _dump_model(
                model
            )
        ):
            raise RuntimeError(
                f"Conflicting {kind} with ID {key}. "
                "Reconciliation aborted."
            )

        reused += 1

    return (
        merged,
        inserted,
        reused,
    )


def _write(
    path: Path,
    models: dict,
):
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temp = path.with_suffix(
        path.suffix
        + ".tmp"
    )

    with temp.open(
        "w",
        encoding="utf-8",
    ) as handle:
        for model in models.values():
            handle.write(
                json.dumps(
                    model.model_dump(
                        mode="json"
                    ),
                    ensure_ascii=False,
                )
                + "\n"
            )

    temp.replace(
        path
    )


def reconcile(
    *,
    apply: bool,
):
    semantic_relations = _load(
        SEMANTIC_RELATIONS,
        CanonicalRelation,
        "relation_id",
    )

    semantic_assertions = _load(
        SEMANTIC_ASSERTIONS,
        CanonicalAssertion,
        "assertion_id",
    )

    root_relations = _load(
        ROOT_RELATIONS,
        CanonicalRelation,
        "relation_id",
    )

    root_assertions = _load(
        ROOT_ASSERTIONS,
        CanonicalAssertion,
        "assertion_id",
    )

    merged_relations, rel_inserted, rel_reused = (
        _merge(
            semantic_relations,
            root_relations,
            kind="relation",
        )
    )

    merged_assertions, ass_inserted, ass_reused = (
        _merge(
            semantic_assertions,
            root_assertions,
            kind="assertion",
        )
    )

    # Every assertion must point to an existing merged relation.
    missing_relation_refs = [
        assertion.assertion_id
        for assertion
        in merged_assertions.values()
        if assertion.relation_id
        not in merged_relations
    ]

    if missing_relation_refs:
        raise RuntimeError(
            "Assertions reference missing relations: "
            + ", ".join(
                missing_relation_refs
            )
        )

    backups = {
        "semantic_relations":
        None,

        "semantic_assertions":
        None,

        "root_relations":
        None,

        "root_assertions":
        None,
    }

    if apply:
        backups = {
            "semantic_relations":
            _backup(
                SEMANTIC_RELATIONS
            ),

            "semantic_assertions":
            _backup(
                SEMANTIC_ASSERTIONS
            ),

            "root_relations":
            _backup(
                ROOT_RELATIONS
            ),

            "root_assertions":
            _backup(
                ROOT_ASSERTIONS
            ),
        }

        _write(
            SEMANTIC_RELATIONS,
            merged_relations,
        )

        _write(
            SEMANTIC_ASSERTIONS,
            merged_assertions,
        )

        # Validate merged semantic files from disk.
        disk_relations = _load(
            SEMANTIC_RELATIONS,
            CanonicalRelation,
            "relation_id",
        )

        disk_assertions = _load(
            SEMANTIC_ASSERTIONS,
            CanonicalAssertion,
            "assertion_id",
        )

        if (
            len(
                disk_relations
            )
            != len(
                merged_relations
            )
        ):
            raise RuntimeError(
                "Semantic relation count mismatch after write."
            )

        if (
            len(
                disk_assertions
            )
            != len(
                merged_assertions
            )
        ):
            raise RuntimeError(
                "Semantic assertion count mismatch after write."
            )

    return {
        "mode":
        (
            "APPLY"
            if apply
            else "DRY_RUN"
        ),

        "semantic_before":
        {
            "relations":
            len(
                semantic_relations
            ),

            "assertions":
            len(
                semantic_assertions
            ),
        },

        "root_before":
        {
            "relations":
            len(
                root_relations
            ),

            "assertions":
            len(
                root_assertions
            ),
        },

        "merge":
        {
            "relations_inserted":
            rel_inserted,

            "relations_reused":
            rel_reused,

            "assertions_inserted":
            ass_inserted,

            "assertions_reused":
            ass_reused,
        },

        "semantic_after":
        {
            "relations":
            len(
                merged_relations
            ),

            "assertions":
            len(
                merged_assertions
            ),
        },

        "root_files_deleted":
        False,

        "backups":
        {
            key:
            str(
                value
            )
            if value
            else None
            for key, value
            in backups.items()
        },
    }
