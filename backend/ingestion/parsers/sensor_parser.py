from typing import Any

from ..enums import (
    KnowledgeEventType,
    SourceType,
)

from ..schemas import (
    ParsedPayload,
    SensorBatch,
    SourceMetadata,
)

from .base import BaseParser


class SensorBatchParser(BaseParser):

    def parse_file(self, path):
        raise NotImplementedError


    def parse_payload(
        self,
        payload: Any,
    ) -> ParsedPayload:

        batch = SensorBatch.model_validate(
            payload
        )

        return ParsedPayload(
            source=SourceMetadata(
                source_type=(
                    SourceType.SENSOR_BATCH
                ),

                source_id=(
                    batch.sensor_id
                ),

                origin="sensor",
            ),

            event_type=(
                KnowledgeEventType
                .MEASUREMENT_BATCH
            ),

            structured_data={
                "sensor_id":
                    batch.sensor_id,

                "asset_id":
                    batch.asset_id,

                "measurements": [
                    item.model_dump(
                        mode="json"
                    )
                    for item
                    in batch.measurements
                ],

                "metadata":
                    batch.metadata,
            },
        )
