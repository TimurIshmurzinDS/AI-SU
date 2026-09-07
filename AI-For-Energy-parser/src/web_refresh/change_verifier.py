from __future__ import annotations

from dataclasses import dataclass

from src.web_refresh.change_detector import WebChangeDetector
from src.web_refresh.identity import fact_identity_key
from src.web_refresh.incremental_projection import PROJECTABLE_EVENTS


@dataclass
class ChangedFlowVerification:
    first_event: str
    second_event: str
    same_identity: bool
    old_status: str
    new_status: str
    new_version: int
    supersedes: str | None
    projectable: bool
    passed: bool


class ChangedFlowVerifier:
    def _fact(self, *, value: float, canonical_fact_id: str) -> dict:
        return {
            "canonical_fact_id": canonical_fact_id,
            "global_entity_id": "verification-entity",
            "resolved_canonical_name": "Verification Energy System",
            "subject_name": "Verification Energy System",
            "subject_type": "electricity_system",
            "parameter": "installed_generation_capacity",
            "value": value,
            "value_text": None,
            "unit": "MW",
            "observed_date": "2026-01-01",
            "period_year": None,
            "comparator": None,
            "source_name": "verification-source",
            "source_url": "https://example.invalid/verification",
            "metadata": {},
        }

    def run(self) -> ChangedFlowVerification:
        detector = WebChangeDetector()

        first = self._fact(
            value=26807.0,
            canonical_fact_id="verification-fact-v1",
        )
        second = self._fact(
            value=27000.0,
            canonical_fact_id="verification-fact-v2",
        )

        same_identity = (
            fact_identity_key(first)
            == fact_identity_key(second)
        )

        first_events, first_state = detector.compare(
            current_facts=[first],
            prior_state={"facts": {}, "sources": {}},
            snapshot_by_source={
                "verification-source": "raw-v1",
            },
        )

        second_events, second_state = detector.compare(
            current_facts=[second],
            prior_state=first_state,
            snapshot_by_source={
                "verification-source": "raw-v2",
            },
        )

        identity_key = fact_identity_key(second)
        current = second_state["facts"][identity_key]
        history = current.get("history", [])

        old_status = (
            history[-1].get("status")
            if history
            else ""
        )

        second_event = second_events[0]["event"]
        projectable = second_event in PROJECTABLE_EVENTS

        passed = all([
            first_events[0]["event"] == "NEW",
            second_event == "CHANGED",
            same_identity,
            old_status == "SUPERSEDED",
            current.get("status") == "CURRENT",
            current.get("version") == 2,
            current.get("supersedes") == "verification-fact-v1",
            second_events[0].get("old_canonical_fact_id")
                == "verification-fact-v1",
            second_events[0].get("new_canonical_fact_id")
                == "verification-fact-v2",
            projectable,
        ])

        return ChangedFlowVerification(
            first_event=first_events[0]["event"],
            second_event=second_event,
            same_identity=same_identity,
            old_status=old_status,
            new_status=current.get("status", ""),
            new_version=int(current.get("version", 0)),
            supersedes=current.get("supersedes"),
            projectable=projectable,
            passed=passed,
        )
