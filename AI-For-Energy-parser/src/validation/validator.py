from pydantic import BaseModel, Field
from src.extraction.models import ExtractedDocument


class ValidationIssue(BaseModel):
    code: str
    message: str
    severity: str = "warning"


class ValidationResult(BaseModel):
    valid: bool
    issues: list[ValidationIssue] = Field(default_factory=list)


class ExtractionValidator:
    def validate(self, document: ExtractedDocument) -> ValidationResult:
        issues = []
        total = (
            len(document.text_blocks)
            + len(document.tables)
            + len(document.record_groups)
            + len(document.spatial_features)
            + len(document.images)
        )
        if total == 0:
            issues.append(
                ValidationIssue(
                    code="EMPTY_EXTRACTION",
                    message="Parser produced no extractable content.",
                    severity="error",
                )
            )
        return ValidationResult(
            valid=not any(issue.severity == "error" for issue in issues),
            issues=issues,
        )
