from typing import Any

from ..enums import (
    KnowledgeEventType,
    SourceType,
)

from ..schemas import (
    AnomalyPayload,
    ParsedPayload,
    SourceMetadata,
)

from .base import BaseParser


class AnomalyParser(BaseParser):

    def parse_file(self, path):
        raise NotImplementedError


    def parse_payload(
        self,
        payload: Any,
    ) -> ParsedPayload:

        anomaly = (
            AnomalyPayload
            .model_validate(
                payload
            )
        )

        return ParsedPayload(
            source=SourceMetadata(
                source_type=(
                    SourceType.ANOMALY
                ),

                source_id=(
                    anomaly.model_name
                ),

                origin="ml_model",
            ),

            event_type=(
                KnowledgeEventType
                .ANOMALY
            ),

            structured_data=(
                anomaly.model_dump(
                    mode="json"
                )
            ),
        )
