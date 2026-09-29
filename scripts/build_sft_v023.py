"""Build QLoRA v0.2.3 deterministic-envelope data from immutable v0.2.2 rows."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent_hub.deterministic_envelope import (  # noqa: E402
    assemble_external_response,
    build_aliases,
    contains_opaque_identifier,
    replace_known_ids,
)
from research.qlora_data import training_sequence  # noqa: E402
from research.v023_response_contract import (  # noqa: E402
    canonical_internal_response,
    parse_internal_response,
    serialize_internal_response,
)


SOURCE = ROOT / "research/datasets/sft-v0.2.2"
DEFAULT_OUTPUT = ROOT / "research/datasets/sft-v0.2.3"
AUDIT_OUTPUT = ROOT / "research/training/v0.2.3/dataset_audit.json"
CONTRACT = ROOT / "research/training/v0.2.3/response_contract.json"
MODEL_ID = "Qwen/Qwen3-8B"
MODEL_REVISION = "b968826d9c46dd6066d109eabc6255188de91218"
EVIDENCE_BLOCK_RE = re.compile(
    r"^\[([^\]]+)\]\s+stores=([^\n]*)\n(.*?)(?=\n\n\[[^\]]+\]\s+stores=|\nReturn exactly six keys:|\Z)",
    re.M | re.S,
)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


def evidence_from_prompt(row: dict[str, Any]) -> list[dict[str, Any]]:
    user = row["messages"][-2]["content"]
    old_response = row["response"]
    resolved = [str(value) for value in old_response.get("resolved_entity_ids") or []]
    source_assets = [str(value) for value in (row.get("lineage") or {}).get("source_asset_ids") or []]
    items = []
    for index, match in enumerate(EVIDENCE_BLOCK_RE.finditer(user)):
        evidence_id, stores, content = match.groups()
        items.append(
            {
                "evidence_id": evidence_id.strip(),
                "stores": [value.strip() for value in stores.split(",") if value.strip()],
                "canonical_entity_ids": resolved if index == 0 else [],
                "source_asset_id": source_assets[0] if index == 0 and source_assets else None,
                "content": content.strip(),
            }
        )
    return items


def entity_aliases(row: dict[str, Any]) -> dict[str, str]:
    ids = []
    for source in (
        row.get("response", {}).get("resolved_entity_ids") or [],
        row.get("lineage", {}).get("canonical_entity_ids") or [],
    ):
        for value in source:
            text = str(value)
            if text not in ids:
                ids.append(text)
    return {value: f"ENTITY_{index}" for index, value in enumerate(ids, start=1)}


def convert(row: dict[str, Any]) -> dict[str, Any]:
    items = evidence_from_prompt(row)
    aliases = build_aliases(items)
    evidence_to_alias = {item.evidence_id: item.alias for item in aliases}
    old = row["response"]
    refs = []
    for citation in old.get("citations") or []:
        alias = evidence_to_alias.get(str(citation))
        if alias is None:
            raise ValueError(f"UNKNOWN_SOURCE_CITATION:{row['example_id']}:{citation}")
        if alias not in refs:
            refs.append(alias)
    entities = entity_aliases(row)
    safe_answer = replace_known_ids(str(old.get("answer") or ""), aliases, entities)
    internal = canonical_internal_response(
        decision=str(old["decision"]),
        answer=safe_answer,
        evidence_refs=refs,
        unsupported_claims=[str(value) for value in old.get("unsupported_claims") or []],
    )

    messages: list[dict[str, str]] = []
    for message in row["messages"][:-1]:
        content = replace_known_ids(str(message["content"]), aliases, entities)
        if message["role"] == "system":
            content = content.replace(
                "Each factual claim must cite supplied evidence.",
                "Each factual claim must select only supplied short evidence aliases.",
            )
        elif message["role"] == "user":
            content = re.sub(
                r"Return exactly six keys:.*\Z",
                (
                    "Return exactly four keys: decision, answer, evidence_refs, unsupported_claims. "
                    "evidence_refs may contain only supplied E aliases. answer <=35 words. "
                    "Do not emit canonical IDs, evidence IDs, asset IDs, UUIDs, hashes, tools, stores, "
                    "citations, provenance IDs, or hidden reasoning."
                ),
                content,
                flags=re.S,
            )
        messages.append({"role": message["role"], "content": content})
    messages.append({"role": "assistant", "content": serialize_internal_response(internal)})

    resolver_ids = [str(value) for value in old.get("resolved_entity_ids") or []]
    rebuilt = assemble_external_response(internal, aliases, resolver_entity_ids=resolver_ids)
    # For evidence-free insufficient examples, v0.2.3 intentionally emits no
    # model-guessed tools. All other deterministic fields must reconstruct.
    expected = dict(old)
    if not refs and old.get("decision") in {"INSUFFICIENT", "NOT_APPLICABLE"}:
        expected["tools"] = []
    if rebuilt.response != expected:
        raise ValueError(f"ENVELOPE_RECONSTRUCTION_MISMATCH:{row['example_id']}")

    result = dict(row)
    result["example_id"] = str(row["example_id"]).replace("v022-", "v023-", 1)
    result["messages"] = messages
    result["response"] = internal
    result["generation_rule"] = "v0.2.3-deterministic-envelope-from-v0.2.2"
    result["deterministic_envelope"] = {
        "aliases": {
            alias.alias: {
                "evidence_id": alias.evidence_id,
                "stores": list(alias.stores),
                "canonical_entity_ids": list(alias.canonical_entity_ids),
                "source_asset_id": alias.source_asset_id,
            }
            for alias in aliases
        },
        "resolver_entity_ids": resolver_ids,
        "expected_external_response": expected,
    }
    return result


def percentile(values: list[int], percentage: float) -> int:
    ordered = sorted(values)
    if not ordered:
        return 0
    index = max(0, min(len(ordered) - 1, int((len(ordered) - 1) * percentage + 0.999999)))
    return ordered[index]


def length_summary(values: list[int]) -> dict[str, int]:
    return {
        "p50": percentile(values, 0.50),
        "p95": percentile(values, 0.95),
        "p99": percentile(values, 0.99),
        "max": max(values, default=0),
    }


def token_lengths(tokenizer: Any, rows: list[dict[str, Any]]) -> dict[str, Any]:
    sequence, inputs, targets = [], [], []
    for row in rows:
        encoded = training_sequence(tokenizer, row["messages"])
        sequence.append(len(encoded["input_ids"]))
        target_count = sum(value != -100 for value in encoded["labels"])
        targets.append(target_count)
        inputs.append(len(encoded["input_ids"]) - target_count)
    return {
        "sequence": length_summary(sequence),
        "input": length_summary(inputs),
        "target": length_summary(targets),
        "sequence_over_512": sum(value > 512 for value in sequence),
        "target_over_192": sum(value > 192 for value in targets),
    }


def identifiers(rows: list[dict[str, Any]], key: str) -> set[str]:
    values: set[str] = set()
    for row in rows:
        lineage = row.get("lineage") or {}
        current = lineage.get(key)
        if current:
            values.update(map(str, current if isinstance(current, list) else [current]))
    return values


def audit_rows(
    before_train: list[dict[str, Any]],
    train: list[dict[str, Any]],
    validation: list[dict[str, Any]],
    tokenizer: Any,
) -> dict[str, Any]:
    schema_errors = unknown_aliases = duplicate_aliases = 0
    target_opaque = prompt_opaque = lineage_errors = envelope_errors = 0
    for row in [*train, *validation]:
        try:
            parsed = parse_internal_response(row["messages"][-1]["content"])
        except (ValueError, json.JSONDecodeError):
            schema_errors += 1
            continue
        mappings = (row.get("deterministic_envelope") or {}).get("aliases") or {}
        refs = parsed["evidence_refs"]
        unknown_aliases += sum(ref not in mappings for ref in refs)
        duplicate_aliases += len(refs) - len(set(refs))
        target_opaque += int(contains_opaque_identifier(row["messages"][-1]["content"]))
        prompt_opaque += int(any(contains_opaque_identifier(item["content"]) for item in row["messages"][:-1]))
        lineage_ids = set(map(str, (row.get("lineage") or {}).get("evidence_ids") or []))
        lineage_assets = set(map(str, (row.get("lineage") or {}).get("source_asset_ids") or []))
        for mapping in mappings.values():
            if mapping["evidence_id"] not in lineage_ids:
                lineage_errors += 1
            asset = mapping.get("source_asset_id")
            if asset and asset not in lineage_assets:
                lineage_errors += 1
        try:
            aliases = build_aliases([
                {
                    "evidence_id": value["evidence_id"],
                    "stores": value["stores"],
                    "canonical_entity_ids": value["canonical_entity_ids"],
                    "source_asset_id": value.get("source_asset_id"),
                }
                for value in mappings.values()
            ])
            rebuilt = assemble_external_response(
                parsed,
                aliases,
                resolver_entity_ids=(row.get("deterministic_envelope") or {}).get("resolver_entity_ids") or [],
            ).response
            if rebuilt != row["deterministic_envelope"]["expected_external_response"]:
                envelope_errors += 1
        except (ValueError, KeyError):
            envelope_errors += 1

    overlap = {}
    for key in ("canonical_entity_ids", "source_asset_ids", "evidence_ids", "base_example_sha256"):
        overlap[key] = len(identifiers(train, key) & identifiers(validation, key))
    before_lengths = token_lengths(tokenizer, before_train)
    after_lengths = token_lengths(tokenizer, train)
    gates = {
        "schema": schema_errors == 0,
        "unknown_aliases": unknown_aliases == 0,
        "duplicate_aliases": duplicate_aliases == 0,
        "target_opaque_identifiers": target_opaque == 0,
        "prompt_opaque_identifiers": prompt_opaque == 0,
        "lineage": lineage_errors == 0,
        "deterministic_envelope": envelope_errors == 0,
        "leakage": not any(overlap.values()),
        "sequence_truncation": after_lengths["sequence_over_512"] == 0,
        "target_truncation": after_lengths["target_over_192"] == 0,
    }
    return {
        "schema": "ai-energy-v023-dataset-audit/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "PASS" if all(gates.values()) else "FAIL",
        "counts": {"train": len(train), "validation": len(validation)},
        "errors": {
            "schema": schema_errors,
            "unknown_aliases": unknown_aliases,
            "duplicate_aliases": duplicate_aliases,
            "target_opaque_identifiers": target_opaque,
            "prompt_opaque_identifiers": prompt_opaque,
            "lineage": lineage_errors,
            "deterministic_envelope": envelope_errors,
        },
        "leakage_overlap": overlap,
        "lengths": {"v0.2.2_before": before_lengths, "v0.2.3_after": after_lengths},
        "target_token_reduction": {
            key: before_lengths["target"][key] - after_lengths["target"][key]
            for key in ("p50", "p95", "p99", "max")
        },
        "distribution": {
            "decision": dict(sorted(Counter(row["response"]["decision"] for row in train).items())),
            "evidence_ref_count": dict(sorted(Counter(len(row["response"]["evidence_refs"]) for row in train).items())),
        },
        "gates": gates,
        "hard_gate_pass": all(gates.values()),
        "before_target": before_train[0]["messages"][-1]["content"],
        "after_target": train[0]["messages"][-1]["content"],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--audit-output", type=Path, default=AUDIT_OUTPUT)
    args = parser.parse_args()

    before_train = read_jsonl(args.source / "train.jsonl")
    before_validation = read_jsonl(args.source / "validation.jsonl")
    train = [convert(row) for row in before_train]
    validation = [convert(row) for row in before_validation]

    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(
        MODEL_ID,
        revision=MODEL_REVISION,
        cache_dir=ROOT / "research/model-cache",
        local_files_only=True,
    )
    audit = audit_rows(before_train, train, validation, tokenizer)
    if audit["status"] != "PASS":
        print(json.dumps(audit, ensure_ascii=False, indent=2))
        return 2

    args.output.mkdir(parents=True, exist_ok=True)
    args.audit_output.parent.mkdir(parents=True, exist_ok=True)
    train_path = args.output / "train.jsonl"
    validation_path = args.output / "validation.jsonl"
    write_jsonl(train_path, train)
    write_jsonl(validation_path, validation)
    args.audit_output.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {
        "schema": "ai-energy-grounded-sft/v3",
        "version": "v0.2.3",
        "architecture": "deterministic-envelope",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_dataset": "research/datasets/sft-v0.2.2",
        "source_train_sha256": file_sha(args.source / "train.jsonl"),
        "source_validation_sha256": file_sha(args.source / "validation.jsonl"),
        "builder": "scripts/build_sft_v023.py",
        "builder_sha256": file_sha(Path(__file__)),
        "response_contract": CONTRACT.relative_to(ROOT).as_posix(),
        "response_contract_sha256": file_sha(CONTRACT),
        "dev_used_for_generation": False,
        "final_test_used": False,
        "factual_rows_added": 0,
        "independent_variable": "remove opaque identifiers and deterministic metadata from model-visible prompt/target",
        "files": {
            "train": {"path": train_path.relative_to(ROOT).as_posix(), "examples": len(train), "sha256": file_sha(train_path)},
            "validation": {"path": validation_path.relative_to(ROOT).as_posix(), "examples": len(validation), "sha256": file_sha(validation_path)},
            "audit": {"path": args.audit_output.relative_to(ROOT).as_posix(), "sha256": file_sha(args.audit_output)},
        },
        "hard_gate_pass": True,
    }
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({"manifest": manifest, "audit": audit}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
