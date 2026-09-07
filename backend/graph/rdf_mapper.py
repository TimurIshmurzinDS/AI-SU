from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

from .ontology import (
    AE_RESOURCE,
    class_uri,
    predicate_uri,
)


class RDFMapper:
    """
    Converts internal application concepts into
    concrete RDF URIs.
    """

    @staticmethod
    def slugify(
        value: str,
    ) -> str:
        """
        Create a stable ASCII-readable slug where possible.

        Important:
        Cyrillic/Kazakh labels must not collapse into
        the generic string "resource".
        """

        value = value.strip()

        # Transliterate where Unicode decomposition allows it.
        normalized = unicodedata.normalize(
            "NFKD",
            value,
        )

        ascii_value = normalized.encode(
            "ascii",
            "ignore",
        ).decode(
            "ascii"
        )

        ascii_value = re.sub(
            r"[^a-zA-Z0-9_-]+",
            "-",
            ascii_value,
        )

        ascii_value = re.sub(
            r"-+",
            "-",
            ascii_value,
        )

        return ascii_value.strip("-")

    @staticmethod
    def short_hash(
        value: str,
    ) -> str:
        return hashlib.sha256(
            value.encode("utf-8")
        ).hexdigest()[:16]

    def entity_class_uri(
        self,
        entity_type: str,
    ) -> str | None:
        return class_uri(
            entity_type
        )

    def predicate_uri(
        self,
        predicate: str,
    ) -> str | None:
        return predicate_uri(
            predicate
        )

    def resource_uri(
        self,
        entity_type: str,
        temp_id: str,
        external_id: str | None = None,
    ) -> str:
        identifier = (
            external_id
            or temp_id
        )

        entity_slug = (
            self.slugify(
                entity_type
            ).lower()
            or "entity"
        )

        readable = self.slugify(
            identifier
        ).lower()

        digest = self.short_hash(
            identifier
        )

        # Always include hash to guarantee uniqueness.
        if readable:
            id_slug = (
                f"{readable}-{digest}"
            )
        else:
            id_slug = digest

        if len(id_slug) > 100:
            id_slug = digest

        return (
            f"{AE_RESOURCE}"
            f"{entity_slug}/"
            f"{id_slug}"
        )

    @staticmethod
    def datatype_for_value(
        value: Any,
        declared_datatype: str | None = None,
    ) -> str | None:

        if declared_datatype in {
            "dateTime",
            "datetime",
        }:
            return (
                "http://www.w3.org/"
                "2001/XMLSchema#dateTime"
            )

        if declared_datatype == "date":
            return (
                "http://www.w3.org/"
                "2001/XMLSchema#date"
            )

        if isinstance(value, bool):
            return (
                "http://www.w3.org/"
                "2001/XMLSchema#boolean"
            )

        if isinstance(value, int):
            return (
                "http://www.w3.org/"
                "2001/XMLSchema#integer"
            )

        if isinstance(value, float):
            return (
                "http://www.w3.org/"
                "2001/XMLSchema#double"
            )

        return None
