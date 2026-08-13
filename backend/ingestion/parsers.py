from pathlib import Path
from rdflib import Graph, RDF

import pandas as pd
from rdflib import Graph

from backend.ingestion.models import (
    ParsedFile,
    SourceFile,
)


PREVIEW_ROWS = 30
MAX_TEXT_CHARS = 100_000


def truncate(text: str) -> str:
    if len(text) <= MAX_TEXT_CHARS:
        return text

    return text[:MAX_TEXT_CHARS] + "\n...[TRUNCATED]"

def parse_csv(source: SourceFile) -> ParsedFile:
    path = Path(source.path)

    dataframe = None
    last_error = None

    for encoding in (
        "utf-8",
        "utf-8-sig",
        "cp1251",
    ):
        try:
            dataframe = pd.read_csv(
                path,
                encoding=encoding,
                sep=None,
                engine="python",
            )
            break

        except (UnicodeDecodeError, pd.errors.ParserError) as error:
            last_error = error

    if dataframe is None:
        raise ValueError(
            f"Could not parse CSV {source.name}: "
            f"{last_error}"
        )

    preview = dataframe.head(
        PREVIEW_ROWS
    ).to_csv(index=False)

    return ParsedFile(
        source=source,
        content_type="table",
        content=truncate(preview),
        metadata={
            "rows": len(dataframe),
            "columns": len(dataframe.columns),
            "column_names": dataframe.columns.tolist(),
        },
    )


def parse_xlsx(source: SourceFile) -> ParsedFile:
    path = Path(source.path)

    excel = pd.ExcelFile(path)

    sections = []
    sheets_metadata = []

    for sheet_name in excel.sheet_names:

        dataframe = pd.read_excel(
            path,
            sheet_name=sheet_name,
        )

        sheets_metadata.append(
            {
                "sheet": sheet_name,
                "rows": len(dataframe),
                "columns": len(dataframe.columns),
                "column_names": dataframe.columns.tolist(),
            }
        )

        preview = dataframe.head(
            PREVIEW_ROWS
        ).to_csv(index=False)

        sections.append(
            f"""
SHEET: {sheet_name}

{preview}
"""
        )

    return ParsedFile(
        source=source,
        content_type="workbook",
        content=truncate("\n".join(sections)),
        metadata={
            "sheets": sheets_metadata,
        },
    )


def parse_text(source: SourceFile) -> ParsedFile:
    path = Path(source.path)

    text = path.read_text(
        encoding="utf-8",
        errors="replace",
    )

    return ParsedFile(
        source=source,
        content_type="text",
        content=truncate(text),
    )


def parse_ttl(source: SourceFile) -> ParsedFile:
    path = Path(source.path)

    graph = Graph()
    graph.parse(path, format="turtle")

    classes = set()
    predicates = set()

    for subject, predicate, obj in graph:
        predicates.add(str(predicate))

        if predicate == RDF.type:
            classes.add(str(obj))

    return ParsedFile(
        source=source,
        content_type="rdf_turtle",
        content=None,
        metadata={
            "triple_count": len(graph),
            "classes": sorted(classes)[:200],
            "predicates": sorted(predicates)[:200],
        },
    )


def parse_pdf(source: SourceFile) -> ParsedFile:
    # Сам PDF будет передан Claude как document.
    return ParsedFile(
        source=source,
        content_type="pdf",
        metadata={
            "direct_pdf_processing": True,
        },
    )


def parse_file(source: SourceFile) -> ParsedFile:

    match source.extension:

        case ".csv":
            return parse_csv(source)

        case ".xlsx":
            return parse_xlsx(source)

        case ".pdf":
            return parse_pdf(source)

        case ".ttl":
            return parse_ttl(source)

        case ".txt" | ".pie":
            return parse_text(source)

        case _:
            raise ValueError(
                f"Unsupported extension: "
                f"{source.extension}"
            )