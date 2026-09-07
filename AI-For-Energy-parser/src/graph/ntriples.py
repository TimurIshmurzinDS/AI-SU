from __future__ import annotations

import json


def iri(
    value: str,
) -> str:
    if not value:
        raise ValueError(
            "IRI cannot be empty."
        )

    if any(
        char in value
        for char in [
            "<",
            ">",
            '"',
            " ",
            "\n",
            "\r",
            "\t",
        ]
    ):
        raise ValueError(
            f"Unsafe IRI: {value!r}"
        )

    return (
        "<"
        + value
        + ">"
    )


def literal(
    value,
    *,
    datatype: str | None = None,
) -> str:
    encoded = json.dumps(
        str(value),
        ensure_ascii=False,
    )

    result = encoded

    if datatype:
        result += (
            "^^"
            + iri(datatype)
        )

    return result


def triple(
    subject: str,
    predicate: str,
    obj: str,
    *,
    object_is_iri: bool = True,
    datatype: str | None = None,
) -> str:
    if object_is_iri:
        object_token = iri(
            obj
        )
    else:
        object_token = literal(
            obj,
            datatype=datatype,
        )

    return (
        f"{iri(subject)} "
        f"{iri(predicate)} "
        f"{object_token} ."
    )
