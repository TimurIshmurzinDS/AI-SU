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


class ExcelParser(BaseParser):

    def parse_file(
        self,
        path: str | Path,
    ) -> ParsedPayload:

        path = Path(path)

        excel = pd.ExcelFile(
            path
        )

        tables = []

        for sheet_name in (
            excel.sheet_names
        ):

            dataframe = pd.read_excel(
                path,
                sheet_name=sheet_name,
            )

            dataframe = (
                dataframe.where(
                    dataframe.notna(),
                    None,
                )
            )

            tables.append(
                TableData(
                    name=sheet_name,

                    columns=[
                        str(column)
                        for column
                        in dataframe.columns
                    ],

                    rows=(
                        dataframe
                        .to_dict(
                            orient="records"
                        )
                    ),
                )
            )

        return ParsedPayload(
            source=SourceMetadata(
                source_type=SourceType.XLSX,
                filename=path.name,
                origin="file_upload",
            ),

            event_type=(
                KnowledgeEventType.TABLE
            ),

            tables=tables,

            structured_data={
                "sheet_count":
                    len(
                        excel.sheet_names
                    ),

                "sheet_names":
                    excel.sheet_names,
            },
        )
