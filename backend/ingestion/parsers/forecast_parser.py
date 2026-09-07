from typing import Any

from ..enums import (
    KnowledgeEventType,
    SourceType,
)

from ..schemas import (
    ForecastPayload,
    ParsedPayload,
    SourceMetadata,
)

from .base import BaseParser


class ForecastParser(BaseParser):

    def parse_file(self, path):
        raise NotImplementedError


    def parse_payload(
        self,
        payload: Any,
    ) -> ParsedPayload:

        prediction = (
            ForecastPayload
            .model_validate(
                payload
            )
        )

        return ParsedPayload(
            source=SourceMetadata(
                source_type=(
                    SourceType.FORECAST
                ),

                source_id=(
                    prediction.model_name
                ),

                origin="ml_model",
            ),

            event_type=(
                KnowledgeEventType
                .FORECAST
            ),

            structured_data=(
                prediction.model_dump(
                    mode="json"
                )
            ),
        )
