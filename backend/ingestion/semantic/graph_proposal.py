from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RDFLiteral(BaseModel):
    value: Any
    datatype_uri: str | None = None
    language: str | None = None


class RDFTripleProposal(BaseModel):
    subject: str
    predicate: str

    object_uri: str | None = None
    object_literal: RDFLiteral | None = None

    source_row: int | None = None
    source_column: str | None = None

    provenance: dict[str, Any] = Field(
        default_factory=dict
    )


class GraphChangeProposal(BaseModel):
    source_filename: str | None = None
    sheet_name: str | None = None

    triples: list[
        RDFTripleProposal
    ] = Field(
        default_factory=list
    )

    new_entities: list[str] = Field(
        default_factory=list
    )

    existing_entities: list[str] = Field(
        default_factory=list
    )

    warnings: list[str] = Field(
        default_factory=list
    )
