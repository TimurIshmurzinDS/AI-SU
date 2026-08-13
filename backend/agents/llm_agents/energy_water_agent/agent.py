from backend.core.claude_client import ClaudeClient
from backend.ingestion.models import SourceFile
from backend.ingestion.parsers import parse_file

from .prompts import (
    ANALYSIS_SYSTEM_PROMPT,
    build_analysis_prompt,
)

from .schemas import FileAnalysis


class EnergyWaterAgent:
    def __init__(self):
        self.claude = ClaudeClient()

    def analyze_file(
        self,
        source: SourceFile,
    ) -> FileAnalysis:

        parsed = parse_file(source)

        if parsed.content_type == "pdf":
            raise NotImplementedError(
                "PDF processing will be added later"
            )

        prompt = build_analysis_prompt(
            file_name=source.name,
            content_type=parsed.content_type,
            metadata=parsed.metadata,
            content=parsed.content,
        )

        return self.claude.parse_text(
            system=ANALYSIS_SYSTEM_PROMPT,
            prompt=prompt,
            output_format=FileAnalysis,
        )