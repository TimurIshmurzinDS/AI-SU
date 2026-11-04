"""Evidence aliases and deterministic response-envelope assembly.

The model owns semantic fields only. Opaque identifiers and store routing stay
in backend memory and are projected into the external contract after parsing.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence


INTERNAL_KEYS = ("decision", "answer", "evidence_refs", "unsupported_claims")
EXTERNAL_KEYS = (
    "decision", "answer", "citations", "tools", "resolved_entity_ids", "unsupported_claims"
)
DECISIONS = frozenset({"SATISFIED", "INSUFFICIENT", "CONFLICTING", "NOT_APPLICABLE"})
EVIDENCE_ALIAS_RE = re.compile(r"^E[1-9][0-9]*$")
ENTITY_ID_RE = re.compile(r"\bent_[0-9a-f]{16,}\b", re.I)
EVIDENCE_ID_RE = re.compile(r"\b(?:ev|asset|fact|prov|source_asset)_[0-9a-f]{16,}\b", re.I)
UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\b", re.I)
LONG_HASH_RE = re.compile(r"\b[0-9a-f]{32,}\b", re.I)


@dataclass(frozen=True)
class EvidenceAlias:
    alias: str
    evidence_id: str
    stores: tuple[str, ...]
    canonical_entity_ids: tuple[str, ...] = ()
    source_asset_id: str | None = None
    evidence_type: str | None = None
    entity_name: str | None = None
    content: str = ""

    def prompt_view(self) -> dict[str, Any]:
        result: dict[str, Any] = {"alias": self.alias, "stores": list(self.stores)}
        if self.evidence_type:
            result["type"] = self.evidence_type
        if self.entity_name:
            result["entity"] = self.entity_name
        result["content"] = self.content
        return result


@dataclass(frozen=True)
class AliasValidation:
    accepted: tuple[str, ...]
    violations: tuple[str, ...]


@dataclass(frozen=True)
class EnvelopeResult:
    response: dict[str, Any]
    validated_evidence_refs: tuple[str, ...]
    violations: tuple[str, ...]


def _unique_strings(values: Iterable[Any]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return tuple(result)


def build_aliases(items: Sequence[Mapping[str, Any]]) -> tuple[EvidenceAlias, ...]:
    """Assign stable local aliases in supplied evidence order."""
    result: list[EvidenceAlias] = []
    seen_ids: set[str] = set()
    for item in items:
        evidence_id = str(
            item.get("evidence_id")
            or item.get("fact_id")
            or item.get("asset_id")
            or ""
        ).strip()
        if not evidence_id or evidence_id in seen_ids:
            continue
        seen_ids.add(evidence_id)
        raw_stores = item.get("stores")
        if not isinstance(raw_stores, (list, tuple)):
            raw_stores = [item.get("store")]
        raw_entities = (
            item.get("canonical_entity_ids")
            or item.get("resolved_entity_ids")
            or item.get("canonical_entity_id")
            or []
        )
        if isinstance(raw_entities, str):
            raw_entities = [raw_entities]
        result.append(
            EvidenceAlias(
                alias=f"E{len(result) + 1}",
                evidence_id=evidence_id,
                stores=_unique_strings(raw_stores),
                canonical_entity_ids=_unique_strings(raw_entities),
                source_asset_id=(str(item.get("source_asset_id") or item.get("asset_id") or "").strip() or None),
                evidence_type=(str(item.get("evidence_type") or item.get("type") or "").strip() or None),
                entity_name=(str(item.get("entity_name") or item.get("entity") or "").strip() or None),
                content=str(item.get("content") or item.get("claim_text") or "").strip(),
            )
        )
    return tuple(result)


def alias_mapping(aliases: Sequence[EvidenceAlias]) -> dict[str, EvidenceAlias]:
    return {item.alias: item for item in aliases}


def validate_internal_response(value: Any, *, max_answer_words: int | None = 35) -> dict[str, Any]:
    if not isinstance(value, dict) or tuple(value) != INTERNAL_KEYS:
        raise ValueError("INTERNAL_RESPONSE_KEYS_MISMATCH")
    if value["decision"] not in DECISIONS:
        raise ValueError("INVALID_DECISION")
    if not isinstance(value["answer"], str):
        raise ValueError("INVALID_ANSWER")
    if max_answer_words is not None and len(value["answer"].split()) > max_answer_words:
        raise ValueError("ANSWER_TOO_LONG")
    for key in ("evidence_refs", "unsupported_claims"):
        if not isinstance(value[key], list) or not all(isinstance(item, str) for item in value[key]):
            raise ValueError(f"INVALID_{key.upper()}")
    return value


def parse_internal_response(raw: str, *, max_answer_words: int | None = 35) -> dict[str, Any]:
    value = json.loads(raw)
    return validate_internal_response(value, max_answer_words=max_answer_words)


def serialize_internal_response(value: dict[str, Any], *, max_answer_words: int | None = 35) -> str:
    validate_internal_response(value, max_answer_words=max_answer_words)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def validate_evidence_refs(
    refs: Sequence[str], aliases: Sequence[EvidenceAlias], *, maximum: int = 5
) -> AliasValidation:
    allowed = alias_mapping(aliases)
    accepted: list[str] = []
    violations: list[str] = []
    for raw in refs:
        ref = str(raw).strip()
        if not EVIDENCE_ALIAS_RE.fullmatch(ref) or ref not in allowed:
            violations.append(f"UNKNOWN_EVIDENCE_ALIAS:{ref}")
            continue
        if ref in accepted:
            violations.append(f"DUPLICATE_EVIDENCE_ALIAS:{ref}")
            continue
        if len(accepted) >= maximum:
            violations.append(f"EVIDENCE_ALIAS_LIMIT_EXCEEDED:{ref}")
            continue
        accepted.append(ref)
    return AliasValidation(tuple(accepted), tuple(violations))


def assemble_external_response(
    internal: Mapping[str, Any],
    aliases: Sequence[EvidenceAlias],
    *,
    resolver_entity_ids: Sequence[str] = (),
    maximum_evidence_refs: int = 5,
    max_answer_words: int | None = 35,
) -> EnvelopeResult:
    validated = validate_internal_response(dict(internal), max_answer_words=max_answer_words)
    checked = validate_evidence_refs(
        validated["evidence_refs"], aliases, maximum=maximum_evidence_refs
    )
    mapping = alias_mapping(aliases)
    selected = [mapping[ref] for ref in checked.accepted]
    citations = _unique_strings(item.evidence_id for item in selected)
    tools = _unique_strings(store for item in selected for store in item.stores)
    resolved = _unique_strings(
        [*resolver_entity_ids, *(entity for item in selected for entity in item.canonical_entity_ids)]
    )
    response = {
        "decision": validated["decision"],
        "answer": validated["answer"].strip(),
        "citations": list(citations),
        "tools": list(tools),
        "resolved_entity_ids": list(resolved),
        "unsupported_claims": list(_unique_strings(validated["unsupported_claims"])),
    }
    if tuple(response) != EXTERNAL_KEYS:
        raise AssertionError("EXTERNAL_RESPONSE_KEYS_MISMATCH")
    return EnvelopeResult(response, checked.accepted, checked.violations)


def contains_opaque_identifier(value: str) -> bool:
    return any(pattern.search(value) for pattern in (ENTITY_ID_RE, EVIDENCE_ID_RE, UUID_RE, LONG_HASH_RE))


def redact_unknown_opaque_identifiers(value: str) -> str:
    """Last-resort prompt safety; known identifiers should be replaced by aliases first."""
    result = value
    for pattern in (ENTITY_ID_RE, EVIDENCE_ID_RE, UUID_RE, LONG_HASH_RE):
        result = pattern.sub("<OPAQUE_ID_REDACTED>", result)
    return result


def replace_known_ids(
    value: str,
    aliases: Sequence[EvidenceAlias],
    entity_aliases: Mapping[str, str] | None = None,
) -> str:
    """Replace known IDs longest-first, then redact any unregistered opaque IDs."""
    replacements: dict[str, str] = {
        item.evidence_id: item.alias for item in aliases if item.evidence_id
    }
    for item in aliases:
        if item.source_asset_id:
            replacements[item.source_asset_id] = item.alias
    replacements.update(entity_aliases or {})
    result = str(value)
    for source, target in sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True):
        result = result.replace(source, target)
    return redact_unknown_opaque_identifiers(result)


def _bounded_model_value(
    value: Any,
    aliases: Sequence[EvidenceAlias],
    entity_aliases: Mapping[str, str],
    *,
    depth: int = 0,
) -> Any:
    """Bound arbitrary structured evidence without changing scalar facts."""
    if depth > 7:
        return "<NESTING_LIMIT>"
    if isinstance(value, str):
        return replace_known_ids(value[:4000], aliases, entity_aliases)
    if isinstance(value, dict):
        return {
            replace_known_ids(str(key), aliases, entity_aliases): _bounded_model_value(
                child, aliases, entity_aliases, depth=depth + 1
            )
            for key, child in list(value.items())[:80]
            if str(key).casefold() not in {
                "source_record_id", "source_asset_id", "canonical_entity_id",
                "canonical_entity_ids", "resolved_entity_ids",
            }
        }
    if isinstance(value, (list, tuple)):
        bounded = [
            _bounded_model_value(child, aliases, entity_aliases, depth=depth + 1)
            for child in value[:30]
        ]
        if len(value) > 30:
            bounded.append({"truncated_items": len(value) - 30})
        return bounded
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return replace_known_ids(str(value)[:4000], aliases, entity_aliases)


def build_anthropic_synthesis_view(
    evidence: Mapping[str, Any],
    *,
    maximum_items: int = 16,
) -> tuple[dict[str, Any], tuple[EvidenceAlias, ...], dict[str, str]]:
    """Create the bounded, alias-only evidence view visible to Claude.

    Full evidence remains in backend memory and in the report trace. Claude sees
    only facts needed for synthesis; identifiers are resolved after generation.
    """
    adaptive = evidence.get("adaptive_evidence") or {}
    raw_items = [item for item in adaptive.get("evidence_items") or [] if isinstance(item, dict)]
    raw_items = raw_items[:maximum_items]
    alias_inputs: list[dict[str, Any]] = []
    entity_ids: list[str] = []
    for item in raw_items:
        canonical = item.get("canonical_entity_id")
        if canonical:
            entity_ids.append(str(canonical))
        alias_inputs.append(
            {
                **item,
                "content": "",
                "stores": [item.get("store")],
                "canonical_entity_ids": [canonical] if canonical else [],
            }
        )
    aliases = build_aliases(alias_inputs)
    entity_aliases = {
        entity_id: f"ENTITY_{index}"
        for index, entity_id in enumerate(_unique_strings(entity_ids), start=1)
    }
    model_items: list[dict[str, Any]] = []
    for item, alias in zip(raw_items, aliases, strict=False):
        model_items.append(
            {
                "evidence_ref": alias.alias,
                "store": item.get("store"),
                "evidence_type": item.get("evidence_type"),
                "epistemic_type": item.get("epistemic_type"),
                "entity": entity_aliases.get(str(item.get("canonical_entity_id") or "")),
                "value": _bounded_model_value(item.get("value"), aliases, entity_aliases),
                "unit": item.get("unit"),
                "time_range": _bounded_model_value(item.get("time_range"), aliases, entity_aliases),
                "source": _bounded_model_value(item.get("source_id"), aliases, entity_aliases),
                "confidence": item.get("confidence"),
            }
        )

    computation_aliases: dict[str, str] = {}
    model_computations: list[Any] = []
    for index, computation in enumerate(adaptive.get("computations") or [], start=1):
        if not isinstance(computation, dict):
            continue
        real_id = str(computation.get("computation_id") or "")
        local_id = f"C{index}"
        if real_id:
            computation_aliases[local_id] = real_id
        projected = dict(computation)
        projected["computation_ref"] = local_id
        projected.pop("computation_id", None)
        model_computations.append(
            _bounded_model_value(projected, aliases, entity_aliases)
        )

    view = {
        "contract": {
            "evidence_refs": [item.alias for item in aliases],
            "computation_refs": list(computation_aliases),
            "opaque_identifiers_visible": False,
        },
        "evidence_items": model_items,
        "requirements": _bounded_model_value(adaptive.get("requirements") or [], aliases, entity_aliases),
        "coverage": _bounded_model_value(adaptive.get("coverage") or {}, aliases, entity_aliases),
        "computations": model_computations,
        "conflicts": _bounded_model_value(adaptive.get("conflicts") or [], aliases, entity_aliases),
        "quality_profiles": _bounded_model_value(adaptive.get("quality_profiles") or [], aliases, entity_aliases),
        "validation": _bounded_model_value(evidence.get("validation") or {}, aliases, entity_aliases),
        "earth_observation": _bounded_model_value(evidence.get("earth_observation") or {}, aliases, entity_aliases),
    }
    serialized = json.dumps(view, ensure_ascii=False, default=str)
    if contains_opaque_identifier(serialized):
        raise ValueError("OPAQUE_IDENTIFIER_IN_MODEL_EVIDENCE_VIEW")
    return view, aliases, computation_aliases
