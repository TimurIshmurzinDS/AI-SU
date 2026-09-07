from pathlib import Path
import json
from typing import Any

from ..enums import (
    KnowledgeEventType,
    SourceType,
)

from ..schemas import (
    ParsedPayload,
    SourceMetadata,
)

from .base import BaseParser


class JSONParser(BaseParser):

    def parse_file(
        self,
        path: str | Path,
    ) -> ParsedPayload:

        path = Path(path)

        payload = json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )

        return ParsedPayload(
            source=SourceMetadata(
                source_type=SourceType.JSON,
                filename=path.name,
                origin="file_upload",
            ),

            event_type=(
                KnowledgeEventType.UNKNOWN
            ),

            structured_data={
                "payload": payload
            },
        )


    def parse_payload(
        self,
        payload: Any,
    ) -> ParsedPayload:

        return ParsedPayload(
            source=SourceMetadata(
                source_type=SourceType.JSON,
                origin="api",
            ),

            event_type=(
                KnowledgeEventType.UNKNOWN
            ),

            structured_data={
                "payload": payload
            },
        )
