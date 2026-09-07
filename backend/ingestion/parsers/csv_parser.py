from pathlib import Path

import pandas as pd

from ..enums import (
    KnowledgeEventType,
    SourceType,
)

from ..schemas import (
    ParsedPayload,
    SourceMetadata,
    TableData,
)

from .base import BaseParser


class CSVParser(BaseParser):

    def parse_file(
        self,
        path: str | Path,
    ) -> ParsedPayload:

        path = Path(path)

        dataframe = pd.read_csv(
            path
        )

        dataframe = dataframe.replace(
            {
                float("nan"): None
            }
        )

        table = TableData(
            name=path.stem,
            columns=[
                str(column)
                for column
                in dataframe.columns
            ],
            rows=dataframe.to_dict(
                orient="records"
            ),
        )

        return ParsedPayload(
            source=SourceMetadata(
                source_type=SourceType.CSV,
                filename=path.name,
                origin="file_upload",
            ),
            event_type=(
                KnowledgeEventType.TABLE
            ),
            tables=[
                table
            ],
            structured_data={
                "row_count":
                    len(dataframe),

                "column_count":
                    len(
                        dataframe.columns
                    ),
            },
        )
