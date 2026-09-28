"""Run frozen base / ordinary-RAG / evidence-pipeline baselines via Ollama.

The runner is resumable and stores the unmodified model response for every
task/arm.  Expected answers are used only by the scorer and are never placed
in a model prompt or retrieval corpus.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
HPP_CLOSURE = (
    ROOT / "AI-For-Energy-parser" / "storage" / "orchestration" / "audit"
    / "hpp_hydrology_closure_matrix.json"
)
ARMS = (
    "A_BASE_NO_EVIDENCE",
    "B_BASE_ORDINARY_RETRIEVAL",
    "C_BASE_EVIDENCE_PIPELINE",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _tokens(value: str) -> set[str]:
    return {
        token for token in re.findall(r"[0-9a-zа-яё_]{3,}", value.casefold())
        if token not in {"the", "and", "for", "with", "report", "return"}
    }


def _evidence_corpus(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []
    for source in snapshot.get("source_registry") or []:
        documents.append({
            "evidence_id": f"source:{source.get('source_id')}",
            "stores": ["source_registry", "raw_bronze"],
            "content": json.dumps(source, ensure_ascii=False, default=str),
        })
    for store, payload in (snapshot.get("stores") or {}).items():
        documents.append({
            "evidence_id": f"snapshot-store:{store}", "stores": [store],
            "content": json.dumps(payload, ensure_ascii=False, default=str),
        })
    if HPP_CLOSURE.is_file():
        closure = json.loads(HPP_CLOSURE.read_text(encoding="utf-8"))
        documents.append({
            "evidence_id": "hpp-closure:summary", "stores": ["dwh", "provenance"],
            "content": json.dumps(closure.get("summary"), ensure_ascii=False, default=str),
        })
        for record in closure.get("records") or []:
            documents.append({
                "evidence_id": f"hpp-closure:{record['hpp_entity_id']}",
                "stores": ["dwh", "graphdb", "provenance"],
                "content": json.dumps(record, ensure_ascii=False, default=str),
            })
    return documents


def _ordinary_retrieval(query: str, corpus: list[dict[str, Any]], limit: int = 4) -> list[dict[str, Any]]:
    query_tokens = _tokens(query)
    ranked = []
    for document in corpus:
        document_tokens = _tokens(document["content"])
        overlap = len(query_tokens & document_tokens)
        score = overlap / max(1, len(query_tokens))
        if score:
            ranked.append((score, document["evidence_id"], document))
    return [item[2] for item in sorted(ranked, key=lambda item: (-item[0], item[1]))[:limit]]


def _structured_retrieval(task: dict[str, Any], corpus: list[dict[str, Any]]) -> list[dict[str, Any]]:
    group = task.get("group") or {}
    facility = group.get("facility")
    source = group.get("source")
    if facility:
        exact = [item for item in corpus if item["evidence_id"] == f"hpp-closure:{facility}"]
        if exact:
            return exact
    if source:
        exact = [item for item in corpus if item["evidence_id"] == f"source:{source}"]
        if exact:
            return exact
    return _ordinary_retrieval(task["query"], corpus, limit=6)


def _prompt(task: dict[str, Any], arm: str, evidence: list[dict[str, Any]]) -> list[dict[str, str]]:
    context = "\n".join(
        f"[{item['evidence_id']}] stores={','.join(item['stores'])}\n{item['content']}"
        for item in evidence
    )
    system = (
        "You are evaluated on the frozen AI-For-Energy Ile-Balkhash evidence snapshot. "
        "Return JSON only. Do not reveal chain-of-thought. Do not infer identity from proximity "
        "or name similarity. If evidence is insufficient, set decision=INSUFFICIENT. "
        "Allowed decisions: SATISFIED, INSUFFICIENT, CONFLICTING, NOT_APPLICABLE."
    )
    user = (
        f"Question: {task['query']}\n"
        f"Evidence mode: {arm}\n"
        f"Evidence:\n{context if context else '[none supplied]'}\n"
        "Return keys: decision, answer, citations (evidence IDs), tools (store names), "
        "resolved_entity_ids, unsupported_claims."
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _call_ollama(endpoint: str, model: str, messages: list[dict[str, str]]) -> tuple[str, dict]:
    schema = {
        "type": "object",
        "properties": {
            "decision": {"type": "string"},
            "answer": {"type": "string"},
            "citations": {"type": "array", "items": {"type": "string"}},
            "tools": {"type": "array", "items": {"type": "string"}},
            "resolved_entity_ids": {"type": "array", "items": {"type": "string"}},
            "unsupported_claims": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "decision", "answer", "citations", "tools",
            "resolved_entity_ids", "unsupported_claims",
        ],
    }
    response = httpx.post(
        endpoint.rstrip("/") + "/api/chat",
        json={
            "model": model, "messages": messages, "stream": False, "think": False,
            "format": schema,
            "options": {"temperature": 0, "seed": 20260928, "num_predict": 512},
        },
        timeout=180,
    )
    response.raise_for_status()
    body = response.json()
    raw = str((body.get("message") or {}).get("content") or "")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = {
            "decision": "INSUFFICIENT", "answer": raw, "citations": [], "tools": [],
            "resolved_entity_ids": [], "unsupported_claims": ["NON_JSON_MODEL_OUTPUT"],
        }
    return raw, parsed


def _expected_decision(task: dict[str, Any]) -> str:
    return str((task.get("expected") or {}).get("decision") or "SATISFIED")


def _score(task: dict[str, Any], prediction: dict[str, Any], evidence: list[dict[str, Any]]) -> dict:
    expected = task.get("expected") or {}
    expected_ids = set(expected.get("river_entity_ids") or [])
    expected_ids |= set(expected.get("reservoir_entity_ids") or [])
    expected_ids |= set(expected.get("station_entity_ids") or [])
    resolved = set(prediction.get("resolved_entity_ids") or [])
    citations = set(prediction.get("citations") or [])
    supplied_ids = {item["evidence_id"] for item in evidence}
    required_stores = set(task.get("required_stores") or [])
    tools = set(prediction.get("tools") or [])
    decision_ok = str(prediction.get("decision")) == _expected_decision(task)
    entity_ok = not expected_ids or expected_ids == resolved
    citation_ok = not required_stores or bool(citations & supplied_ids)
    store_ok = tools == required_stores
    unsupported = len(prediction.get("unsupported_claims") or [])
    if (
        prediction.get("decision") == "SATISFIED"
        and required_stores
        and not citation_ok
    ):
        unsupported += 1
    return {
        "decision_accuracy": int(decision_ok),
        "entity_resolution_accuracy": int(entity_ok),
        "required_store_accuracy": int(store_ok),
        "provenance_precision": int(citation_ok),
        "abstention_accuracy": int(
            _expected_decision(task) != "INSUFFICIENT" or prediction.get("decision") == "INSUFFICIENT"
        ),
        "unsupported_assertion_count": unsupported,
    }


def run(args: argparse.Namespace) -> dict:
    benchmark = args.benchmark.resolve()
    snapshot_path = args.snapshot.resolve()
    output = args.output.resolve()
    tasks = _read_jsonl(benchmark)
    if args.split != "all":
        tasks = [task for task in tasks if task.get("evaluation_split") == args.split]
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    corpus = _evidence_corpus(snapshot)
    output.mkdir(parents=True, exist_ok=True)
    predictions_path = output / f"raw_predictions_{args.split}.jsonl"
    existing = _read_jsonl(predictions_path) if predictions_path.is_file() else []
    completed = {(row["task_id"], row["arm"]) for row in existing}
    rows = list(existing)
    total = len(tasks) * len(ARMS)
    for task in tasks:
        for arm in ARMS:
            if (task["task_id"], arm) in completed:
                continue
            evidence = (
                [] if arm == "A_BASE_NO_EVIDENCE"
                else _ordinary_retrieval(task["query"], corpus)
                if arm == "B_BASE_ORDINARY_RETRIEVAL"
                else _structured_retrieval(task, corpus)
            )
            raw, prediction = _call_ollama(args.endpoint, args.model, _prompt(task, arm, evidence))
            row = {
                "task_id": task["task_id"], "snapshot_id": task["snapshot_id"],
                "evaluation_split": task.get("evaluation_split"), "arm": arm,
                "model": args.model, "retrieved_evidence_ids": [
                    item["evidence_id"] for item in evidence
                ],
                "raw_response": raw, "prediction": prediction,
                "score": _score(task, prediction, evidence),
            }
            rows.append(row)
            with predictions_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            if len(rows) % 10 == 0 or len(rows) == total:
                print(f"baseline progress {len(rows)}/{total}", flush=True)

    task_by_id = {task["task_id"]: task for task in tasks}
    for row in rows:
        task = task_by_id.get(row["task_id"])
        if task is not None:
            row["score"] = _score(
                task,
                row["prediction"],
                [{"evidence_id": item} for item in row.get("retrieved_evidence_ids") or []],
            )
    by_arm: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_arm[row["arm"]].append(row)
    metrics = {}
    for arm, arm_rows in by_arm.items():
        keys = [key for key in arm_rows[0]["score"] if key != "unsupported_assertion_count"]
        metrics[arm] = {
            "tasks": len(arm_rows),
            **{key: sum(row["score"][key] for row in arm_rows) / len(arm_rows) for key in keys},
            "unsupported_assertion_rate": sum(
                row["score"]["unsupported_assertion_count"] > 0 for row in arm_rows
            ) / len(arm_rows),
        }
    summary = {
        "schema": "ai-energy-baseline-results/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "snapshot_id": snapshot["snapshot_id"],
        "benchmark_path": str(benchmark.relative_to(ROOT)),
        "benchmark_sha256": _sha256(benchmark),
        "benchmark_frozen": True,
        "split": args.split,
        "model": args.model,
        "raw_predictions": str(predictions_path.relative_to(ROOT)),
        "metrics": metrics,
    }
    (output / f"summary_{args.split}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--split", choices=("dev", "test", "all"), default="dev")
    parser.add_argument("--model", default="qwen3:8b")
    parser.add_argument("--endpoint", default="http://127.0.0.1:11434")
    args = parser.parse_args()
    print(json.dumps(run(args), ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
