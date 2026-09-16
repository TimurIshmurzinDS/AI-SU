from __future__ import annotations

from src.web_pipeline.candidate_builder import WebCandidateBuilder
from src.web_pipeline.canonical_builder import WebCanonicalBuilder
from src.web_pipeline.models import WebPipelineRun
from src.web_pipeline.store import WebPipelineStore
from src.web_pipeline.validator import WebCandidateValidator
from src.web_semantics.service import WebSemanticPreviewService


class WebCanonicalPipelineService:
    def __init__(self):
        self.preview_service = WebSemanticPreviewService()
        self.candidate_builder = WebCandidateBuilder()
        self.validator = WebCandidateValidator()
        self.canonical_builder = WebCanonicalBuilder()
        self.store = WebPipelineStore()

    def run(
        self,
        source_name: str,
        *,
        offline: bool = False,
    ):
        (
            _adapter,
            preview,
            _preview_path,
        ) = self.preview_service.preview(
            source_name, offline=offline
        )

        candidates = self.candidate_builder.build(
            preview
        )

        validation = self.validator.validate_many(
            candidates
        )

        canonical_facts = self.canonical_builder.build(
            candidates,
            validation,
        )

        run = WebPipelineRun(
            source_name=source_name,
            candidates=candidates,
            validation=validation,
            canonical_facts=canonical_facts,
        )

        path = self.store.save(
            run
        )

        return run, path
