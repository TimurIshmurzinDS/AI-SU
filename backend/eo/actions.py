"""Validated action vocabulary; no model-authored executable payloads."""
from __future__ import annotations

import hashlib
from datetime import date

from .geometry import ENTITY_IRI
from .models import ActionStatus, ActionType, GeospatialAction, GeospatialActionPlan


def plan_action(entity_iri: str, action: ActionType | str, periods: tuple[str, ...],
                *, geometry_id: str | None, blocked_reason: str | None = None) -> GeospatialActionPlan:
    if not ENTITY_IRI.fullmatch(entity_iri):
        raise ValueError("INVALID_CANONICAL_ENTITY")
    action = ActionType(action)
    if action == ActionType.COMPARE_WATER_EXTENT and len(periods) != 2:
        raise ValueError("TWO_PERIODS_REQUIRED")
    if action in {ActionType.SHOW_EO_SCENE, ActionType.SHOW_WATER_MASK} and len(periods) != 1:
        raise ValueError("ONE_PERIOD_REQUIRED")
    if len(periods) > 2:
        raise ValueError("TOO_MANY_PERIODS")
    for period in periods:
        date.fromisoformat(period)
    plan_id = "geo-" + hashlib.sha256(f"{entity_iri}|{action}|{periods}".encode()).hexdigest()[:16]
    state = "BLOCKED" if blocked_reason or not geometry_id else "READY"
    reason = blocked_reason or ("MISSING_GEOMETRY" if not geometry_id else None)
    focus = GeospatialAction(f"{plan_id}-focus", ActionType.FOCUS_ENTITY, entity_iri,
                             geometry_id, {}, status=ActionStatus.BLOCKED if reason else ActionStatus.READY,
                             reason=reason)
    operation = GeospatialAction(f"{plan_id}-operation", action, entity_iri, geometry_id,
                                 {f"date_{i+1}": p for i, p in enumerate(periods)},
                                 dependencies=(focus.action_id,),
                                 output_layer_type="GeoJSON" if action != ActionType.SHOW_EO_SCENE else "raster_window",
                                 style_hint="water_extent" if action != ActionType.SHOW_EO_SCENE else "scene",
                                 status=ActionStatus.BLOCKED if reason else ActionStatus.READY,
                                 reason=reason)
    return GeospatialActionPlan(plan_id, (focus, operation), state, reason)
