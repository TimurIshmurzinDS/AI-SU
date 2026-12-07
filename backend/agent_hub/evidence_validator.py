from __future__ import annotations

import re
from typing import Any

from .evidence_contract import validate_water_evidence_bundle
from .retrieval import run_readonly_sql


def _water_envelopes(value: Any):
    if isinstance(value, dict):
        if "evidence_kind" in value and "data" in value:
            yield value
            return
        for child in value.values():
            yield from _water_envelopes(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _water_envelopes(child)


class EvidenceValidator:
    """
    Deterministic grounding between retrieval and final synthesis.

    Core rules:
    - preserve raw source semantics;
    - use normalized generation only for cross-period trend analysis;
    - never invent physical units;
    - treat registry workforce columns as JOBS / WORKPLACES, not verified
      employee headcount;
    - use deterministic database correlations instead of qualitative guesses.
    """

    GENERATION_TOKENS = (
        "generation",
        "hydroelectric",
        "выработка",
        "гидроэнерг",
        "гэс",
        "production",
    )

    REGISTRY_TOKENS = (
        "tariff",
        "тариф",
        "price",
        "цена",
        "workforce",
        "employee",
        "staff",
        "personnel",
        "персонал",
        "сотруд",
        "работник",
        "рабоч",
        "женщ",
        "мужч",
        "gender",
        "пол ",
    )

    ECOLOGY_TOKENS = (
        "ecology",
        "environment",
        "environmental",
        "эколог",
        "окружающей сред",
        "биоразнообраз",
        "качество воды",
        "ecosystem",
    )

    @classmethod
    def _combined_text(
        cls,
        question: str,
        demand: dict[str, Any],
    ) -> str:
        def text_items(value: Any) -> list[str]:
            if value is None:
                return []
            if isinstance(value, (list, tuple, set)):
                return [str(item) for item in value]
            return [str(value)]

        return " ".join(
            [
                str(question or ""),
                " ".join(text_items(demand.get("domain"))),
                " ".join(text_items(demand.get("metrics"))),
                " ".join(text_items(demand.get("analysis_tasks"))),
            ]
        ).lower()

    @classmethod
    def _is_generation_question(
        cls,
        question: str,
        demand: dict[str, Any],
    ) -> bool:
        text_value = cls._combined_text(
            question,
            demand,
        )

        return any(
            token in text_value
            for token in cls.GENERATION_TOKENS
        )

    @classmethod
    def _is_registry_question(
        cls,
        question: str,
        demand: dict[str, Any],
    ) -> bool:
        text_value = cls._combined_text(
            question,
            demand,
        )

        return any(
            token in text_value
            for token in cls.REGISTRY_TOKENS
        )

    @classmethod
    def _is_ecology_question(
        cls,
        question: str,
        demand: dict[str, Any],
    ) -> bool:
        text_value = cls._combined_text(
            question,
            demand,
        )

        return any(
            token in text_value
            for token in cls.ECOLOGY_TOKENS
        )

    @staticmethod
    def _rows(
        result: dict[str, Any],
    ) -> list[dict[str, Any]]:
        rows = result.get(
            "rows",
            [],
        )
        return (
            rows
            if isinstance(
                rows,
                list,
            )
            else []
        )

    def _validate_generation(
        self,
        validation: dict[str, Any],
    ) -> None:
        scale_audit = run_readonly_sql(
            """
            SELECT
                year,
                quarter,
                row_count,
                median_raw_value,
                matched_station_count,
                median_log10_ratio,
                p25_log10_ratio,
                p75_log10_ratio,
                detected_scale_shift_log10,
                cumulative_raw_scale_log10,
                normalization_factor,
                scale_shift_confidence,
                normalization_status
            FROM vw_hydropower_generation_scale_audit
            ORDER BY year, quarter
            """,
            limit=100,
        )

        annual = run_readonly_sql(
            """
            SELECT
                year,
                COUNT(*) AS row_count,
                COUNT(DISTINCT station_entity_id)
                    AS station_count,
                COUNT(DISTINCT quarter)
                    AS quarter_count,
                SUM(generation_value)
                    AS raw_generation_sum,
                SUM(generation_value_normalized)
                    AS normalized_generation_sum,
                MIN(generation_value_normalized)
                    AS min_normalized_value,
                MAX(generation_value_normalized)
                    AS max_normalized_value,
                COUNT(*) FILTER (
                    WHERE generation_normalization_status
                        = 'INFERRED_SCALE_CORRECTION'
                ) AS corrected_row_count
            FROM vw_hydropower_generation_normalized
            GROUP BY year
            ORDER BY year
            """,
            limit=100,
        )

        quarterly = run_readonly_sql(
            """
            SELECT
                year,
                quarter,
                COUNT(*) AS row_count,
                COUNT(DISTINCT station_entity_id)
                    AS station_count,
                SUM(generation_value)
                    AS raw_generation_sum,
                SUM(generation_value_normalized)
                    AS normalized_generation_sum,
                MIN(generation_normalization_factor)
                    AS normalization_factor,
                MAX(generation_normalization_confidence)
                    AS normalization_confidence
            FROM vw_hydropower_generation_normalized
            GROUP BY year, quarter
            ORDER BY year, quarter
            """,
            limit=100,
        )

        unit_status = run_readonly_sql(
            """
            SELECT
                generation_unit,
                unit_status,
                COUNT(*) AS row_count
            FROM fact_hydropower_generation_quarterly
            GROUP BY
                generation_unit,
                unit_status
            ORDER BY row_count DESC
            """,
            limit=100,
        )

        join_check = run_readonly_sql(
            """
            SELECT
                COUNT(*) AS joined_rows,
                COUNT(DISTINCT g.station_entity_id)
                    AS matched_generation_facilities,
                COUNT(DISTINCT f.entity_id)
                    AS matched_dimension_facilities
            FROM fact_hydropower_generation_quarterly g
            JOIN dim_energy_facility f
              ON g.station_entity_id = f.entity_id
            """,
            limit=10,
        )

        validation["scale_audit"] = (
            scale_audit
        )
        validation["annual_normalized"] = (
            annual
        )
        validation["quarterly_normalized"] = (
            quarterly
        )
        validation["unit_status"] = (
            unit_status
        )
        validation[
            "generation_facility_join_check"
        ] = join_check

        detected_shifts = [
            row
            for row in self._rows(
                scale_audit
            )
            if abs(
                float(
                    row.get(
                        "detected_scale_shift_log10"
                    )
                    or 0.0
                )
            )
            >= 2.5
        ]

        unknown_units = any(
            (
                row.get(
                    "generation_unit"
                )
                is None
                or str(
                    row.get(
                        "unit_status"
                    )
                    or ""
                ).upper()
                == "UNSPECIFIED_IN_SOURCE"
            )
            for row in self._rows(
                unit_status
            )
        )

        validation[
            "detected_scale_shift_periods"
        ] = detected_shifts

        if unknown_units:
            validation[
                "warnings"
            ].append(
                {
                    "code": (
                        "PHYSICAL_UNIT_UNKNOWN"
                    ),
                    "message": (
                        "generation_value has no source-backed "
                        "physical unit. Never label raw or "
                        "normalized values as kWh/MWh/GWh."
                    ),
                }
            )

        if detected_shifts:
            validation[
                "warnings"
            ].append(
                {
                    "code": (
                        "CROSS_PERIOD_SCALE_SHIFT_DETECTED"
                    ),
                    "message": (
                        "A synchronized ~10^3 scale shift was "
                        "detected across matched stations. Use "
                        "generation_value_normalized for trends; "
                        "the correction is inferred, not a "
                        "verified unit conversion."
                    ),
                }
            )

        validation[
            "rules"
        ].extend(
            [
                {
                    "code": (
                        "USE_NORMALIZED_FOR_TREND"
                    ),
                    "rule": (
                        "For hydropower trend/comparison, use "
                        "normalized_generation_sum or "
                        "generation_value_normalized."
                    ),
                },
                {
                    "code": (
                        "NO_PHYSICAL_UNIT_LABEL"
                    ),
                    "rule": (
                        "Until the source unit is verified, "
                        "describe generation as normalized "
                        "source-scale/reference-scale values; "
                        "never GWh/MWh/kWh."
                    ),
                },
                {
                    "code": (
                        "NO_FULL_YEAR_YOY_FOR_PARTIAL_YEAR"
                    ),
                    "rule": (
                        "Do not compare a year with "
                        "quarter_count < 4 against a complete "
                        "prior year as annual YoY growth."
                    ),
                },
                {
                    "code": (
                        "JOIN_BY_CANONICAL_ENTITY_ID"
                    ),
                    "rule": (
                        "Join generation to facility data by "
                        "station_entity_id = entity_id."
                    ),
                },
                {
                    "code": (
                        "NO_CAPACITY_FACTOR_WITH_UNKNOWN_UNIT"
                    ),
                    "rule": (
                        "Do not calculate capacity factor or "
                        "physical impossibility while the "
                        "generation energy unit is unknown."
                    ),
                },
            ]
        )

    def _validate_registry(
        self,
        validation: dict[str, Any],
    ) -> None:
        summary = run_readonly_sql(
            """
            SELECT *
            FROM vw_hydropower_registry_correlation_summary
            """,
            limit=10,
        )

        stations = run_readonly_sql(
            """
            SELECT
                station_entity_id,
                station_name,
                female_job_count,
                male_job_count,
                total_job_count,
                female_job_share,
                tariff_value_raw,
                tariff_source_unit,
                tariff_source_unit_status,
                tariff_market_context_unit,
                tariff_market_context_status,
                avg_generation_normalized,
                generation_observations,
                workforce_quality_flags
            FROM vw_hydropower_registry_station_analysis
            ORDER BY station_name
            """,
            limit=100,
        )

        validation[
            "registry_analysis_summary"
        ] = summary
        validation[
            "registry_station_analysis"
        ] = stations

        summary_rows = self._rows(
            summary
        )
        row = (
            summary_rows[0]
            if summary_rows
            else {}
        )

        validation[
            "registry_semantics"
        ] = {
            "workforce_source_columns": [
                "Женские рабочие места",
                "Мужские рабочие места",
            ],
            "workforce_meaning": (
                "jobs/workplaces in source; NOT verified "
                "current employee headcount"
            ),
            "tariff_source_column": (
                "Тариф"
            ),
            "tariff_source_unit": None,
            "tariff_market_context_unit": (
                "KZT/kWh"
            ),
            "tariff_market_context_status": (
                "EXTERNAL_OFFICIAL_MARKET_CONTEXT_"
                "NOT_SOURCE_HEADER"
            ),
        }

        validation[
            "warnings"
        ].extend(
            [
                {
                    "code": (
                        "TARIFF_SOURCE_UNIT_UNSPECIFIED"
                    ),
                    "message": (
                        "The workbook column is only 'Тариф'. "
                        "The source header does not specify "
                        "currency/unit. Kazakhstan official RES "
                        "market materials publish tariff/auction "
                        "prices in KZT/kWh, so KZT/kWh may be "
                        "reported only as external market context, "
                        "not as a source-verified workbook unit."
                    ),
                },
                {
                    "code": (
                        "WORKFORCE_IS_JOBS_NOT_EMPLOYEE_HEADCOUNT"
                    ),
                    "message": (
                        "Source columns are 'Женские рабочие места' "
                        "and 'Мужские рабочие места'. Treat them as "
                        "female/male jobs or workplaces, not as a "
                        "verified count of current employees."
                    ),
                },
            ]
        )

        validation[
            "rules"
        ].extend(
            [
                {
                    "code": (
                        "NO_TARIFF_RUBLES_OR_THOUSANDS"
                    ),
                    "rule": (
                        "Never describe registry tariff values as "
                        "rubles or thousands. Raw values are about "
                        "13-45 in the workbook. If unit context is "
                        "needed, say official Kazakhstan RES market "
                        "tariffs are expressed in KZT/kWh while this "
                        "workbook header itself omits the unit."
                    ),
                },
                {
                    "code": (
                        "WORKFORCE_SOURCE_SEMANTICS"
                    ),
                    "rule": (
                        "Use 'рабочие места' / jobs / workplaces. "
                        "Do not rewrite these source fields as "
                        "'employees', 'staff headcount' or a proven "
                        "gender composition of actual employees."
                    ),
                },
                {
                    "code": (
                        "USE_DETERMINISTIC_CORRELATION"
                    ),
                    "rule": (
                        "For tariff/workforce correlation claims, "
                        "use only the coefficients from "
                        "vw_hydropower_registry_correlation_summary. "
                        "Do not infer correlation direction by "
                        "looking at a few rows."
                    ),
                },
                {
                    "code": (
                        "PREVIEW_IS_NOT_DATA_COVERAGE"
                    ),
                    "rule": (
                        "A five-row preview is not evidence that "
                        "only five stations have data. Use the "
                        "deterministic row counts in validation."
                    ),
                },
                {
                    "code": (
                        "NO_CAUSALITY_FROM_CORRELATION"
                    ),
                    "rule": (
                        "Correlation does not establish that tariff, "
                        "job count or gender composition causes "
                        "generation changes."
                    ),
                },
            ]
        )

        # Put the key numbers in a compact deterministic object so the final
        # model cannot confuse a preview with complete coverage.
        validation[
            "registry_verified_counts"
        ] = {
            "workforce_station_count": (
                row.get(
                    "workforce_station_count"
                )
            ),
            "total_job_count": (
                row.get(
                    "total_job_count"
                )
            ),
            "female_job_count": (
                row.get(
                    "female_job_count"
                )
            ),
            "male_job_count": (
                row.get(
                    "male_job_count"
                )
            ),
            "min_job_count_per_station": (
                row.get(
                    "min_job_count_per_station"
                )
            ),
            "max_job_count_per_station": (
                row.get(
                    "max_job_count_per_station"
                )
            ),
            "tariff_generation_pearson": (
                row.get(
                    "tariff_generation_pearson"
                )
            ),
            "tariff_generation_spearman": (
                row.get(
                    "tariff_generation_spearman"
                )
            ),
            "jobs_generation_pearson": (
                row.get(
                    "jobs_generation_pearson"
                )
            ),
            "female_share_generation_pearson": (
                row.get(
                    "female_share_generation_pearson"
                )
            ),
        }

    def validate(
        self,
        *,
        question: str,
        demand: dict[str, Any],
        evidence: dict[str, Any],
    ) -> dict[str, Any]:
        validation: dict[str, Any] = {
            "status": "ok",
            "rules": [],
            "warnings": [],
        }

        needs_generation = (
            self._is_generation_question(
                question,
                demand,
            )
        )
        needs_registry = (
            self._is_registry_question(
                question,
                demand,
            )
        )
        needs_ecology = (
            self._is_ecology_question(
                question,
                demand,
            )
        )

        scopes = []

        if needs_generation:
            scopes.append(
                "hydropower_generation"
            )
            try:
                self._validate_generation(
                    validation
                )
            except Exception as exc:
                # Validation enriches already retrieved evidence. A missing or
                # temporarily unavailable analytical view must not discard the
                # complete Decision report.
                validation["status"] = "degraded"
                validation["warnings"].append(
                    {
                        "code": "GENERATION_VALIDATION_UNAVAILABLE",
                        "message": (
                            "Deterministic generation validation was unavailable; "
                            "the report must use only successfully retrieved evidence."
                        ),
                        "error_type": type(exc).__name__,
                    }
                )

        if needs_registry:
            scopes.append(
                "hydropower_registry"
            )
            try:
                self._validate_registry(
                    validation
                )
            except Exception as exc:
                validation["status"] = "degraded"
                validation["warnings"].append(
                    {
                        "code": "REGISTRY_VALIDATION_UNAVAILABLE",
                        "message": (
                            "Deterministic registry validation was unavailable; "
                            "the report must use only successfully retrieved evidence."
                        ),
                        "error_type": type(exc).__name__,
                    }
                )

        if needs_ecology:
            scopes.append(
                "ecology"
            )
            validation[
                "rules"
            ].append(
                {
                    "code": (
                        "ECOLOGY_EVIDENCE_BOUNDARY"
                    ),
                    "rule": (
                        "If direct ecology/environment observations "
                        "or document evidence are absent, say that "
                        "the PLATFORM lacks direct ecological "
                        "evidence. Do not present generic literature "
                        "knowledge as if it came from DWH/GraphDB."
                    ),
                }
            )

        validation[
            "scope"
        ] = (
            "+".join(
                scopes
            )
            if scopes
            else "not_applicable"
        )

        water_envelopes = list(_water_envelopes(evidence))
        if water_envelopes:
            water_policy = validate_water_evidence_bundle(water_envelopes)
            validation["water_evidence"] = water_policy
            validation["crag_route"] = evaluate_crag_route(water_envelopes)
            validation["rules"].extend(
                {"code": code, "rule": code.replace("_", " ").title()}
                for code in water_policy["rules"]
            )
            validation["warnings"].extend(
                {"code": code, "message": code.replace("_", " ").title()}
                for code in (*water_policy["warnings"], *water_policy["blockers"])
            )
            if water_policy["status"] == "ABSTAIN":
                validation["status"] = "blocked"

        return validation


# =============================================================================
# DETERMINISTIC NUMERIC FIREWALL & CRAG 3-WAY ROUTING (Yan et al., 2024)
# =============================================================================
_NUMERIC_CLAIM_RE = re.compile(
    r"(?<![A-Za-zА-Яа-яЁё0-9_/-])"
    r"([+-]?\d{1,3}(?:[\s\u00a0]\d{3})*(?:[.,]\d+)?|[+-]?\d+(?:[.,]\d+)?)"
    r"\s*(%|°C|°С|м³/с|m3/s|МВт·ч|ГВт·ч|ТВт·ч|МВт|кВт·ч|млн\s*м³|млн|тыс\.\s*т|USD/кВт·ч|\$/кВт·ч|гПа|м/с|мм|км²|км|м\b|MW|GWh|TWh|MCM|hPa|m/s|mm|km2)",
    re.UNICODE,
)


_EMBEDDED_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])([+-]?\d+(?:[.,]\d+)?)(?![A-Za-z0-9_])")


def _collect_numeric_values(obj: Any, out: set[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        if not (obj != obj):  # skip NaN
            v = float(obj)
            out.add(v)
            out.add(abs(v))
            # Allow exact SI scaling (0..1 <-> 0..100%, MWh <-> GWh, m3 <-> MCM)
            if -1.0 <= v <= 1.0:
                out.add(abs(v) * 100.0)
            if abs(v) >= 100.0:
                out.add(abs(v) / 1000.0)
            if abs(v) >= 1e5:
                out.add(abs(v) / 1e6)
        return
    if isinstance(obj, str):
        for m in _EMBEDDED_NUM_RE.finditer(obj):
            try:
                v = float(m.group(1).replace(",", "."))
                out.add(v)
                out.add(abs(v))
            except ValueError:
                pass
        return
    if isinstance(obj, dict):
        for val in obj.values():
            _collect_numeric_values(val, out)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _collect_numeric_values(item, out)


def audit_numeric_claims(
    response_text: str,
    tool_outputs: list[Any],
    *,
    rel_tol: float = 0.025,
    abs_tol: float = 0.15,
) -> dict[str, Any]:
    """Deterministic post-audit firewall verifying every quantitative claim with units
    in synthesized LLM text against the exact numbers returned by tool JSON outputs."""
    grounded_pool: set[float] = set()
    _collect_numeric_values(tool_outputs, grounded_pool)

    # Ignore well-known physical/horizon constants (24h, 48h, 72h, 90%, 20%, 30%, years)
    benign_constants = {0.0, 1.0, 10.0, 20.0, 24.0, 30.0, 48.0, 50.0, 72.0, 80.0, 90.0, 100.0}

    checked_claims: list[dict[str, Any]] = []
    ungrounded: list[dict[str, Any]] = []
    for match in _NUMERIC_CLAIM_RE.finditer(response_text or ""):
        raw_num = match.group(1)
        unit = match.group(2).strip()
        try:
            val = float(raw_num.replace("\u00a0", "").replace(" ", "").replace(",", "."))
        except ValueError:
            continue
        if abs(val) in benign_constants and unit in {"%", "ч"}:
            continue
        matched = any(
            abs(val - g) <= max(abs_tol, rel_tol * max(abs(val), abs(g)))
            or abs(abs(val) - g) <= max(abs_tol, rel_tol * max(abs(val), abs(g)))
            for g in grounded_pool
        )
        entry = {"raw": match.group(0).strip(), "value": val, "unit": unit, "grounded": matched}
        checked_claims.append(entry)
        if not matched:
            ungrounded.append(entry)

    total = len(checked_claims)
    hallucination_rate = round(len(ungrounded) / total, 4) if total > 0 else 0.0
    return {
        "schema_version": "numeric-firewall/v1",
        "total_numeric_claims": total,
        "verified_count": total - len(ungrounded),
        "ungrounded_count": len(ungrounded),
        "numeric_hallucination_rate": hallucination_rate,
        "passed": len(ungrounded) == 0,
        "ungrounded_claims": ungrounded[:20],
    }


def evaluate_crag_route(tool_envelopes: list[dict[str, Any]]) -> dict[str, Any]:
    """CRAG 3-way Corrective Retrieval Routing (Yan et al., 2024):
      - CORRECT: sufficient grounded evidence without blocking gaps -> synthesize directly
      - AMBIGUOUS: partial/stale/empty primary gauge observations -> recommend fallback tool
        (satellite EO surface area or ML weather forecast) tagged with FALLBACK_SOURCE
      - INCORRECT: all tools failed/blocked with zero grounded rows -> strict abstention.
    """
    if not tool_envelopes:
        return {
            "route": "INCORRECT",
            "fallback_recommended": False,
            "recommended_fallback_tools": [],
            "reasons": ["NO_TOOL_EVIDENCE_RETRIEVED"],
        }

    blockers: list[str] = []
    warnings: list[str] = []
    empty_obs = False
    stale_fcst = False
    usable_count = 0

    for env in tool_envelopes:
        if not isinstance(env, dict):
            continue
        b = [str(x) for x in (env.get("blockers") or []) if x]
        w = [str(x) for x in (env.get("warnings") or []) if x]
        blockers.extend(b)
        warnings.extend(w)
        kind = str(env.get("evidence_kind") or "").upper()
        data = env.get("data") if isinstance(env.get("data"), dict) else {}
        if kind == "OBSERVATION" and not (data.get("observations") or []):
            empty_obs = True
        if "FORECAST_RUN_STALE" in w:
            stale_fcst = True
        if not b and data:
            usable_count += 1

    fallback_tools: list[str] = []
    if empty_obs:
        fallback_tools.extend(["analyze_surface_water_area", "get_ml_weather_forecast"])
    if stale_fcst:
        fallback_tools.append("get_ml_weather_forecast")
    fallback_tools = list(dict.fromkeys(fallback_tools))

    if usable_count == 0 and blockers:
        return {
            "route": "INCORRECT",
            "fallback_recommended": bool(fallback_tools),
            "recommended_fallback_tools": fallback_tools,
            "reasons": list(dict.fromkeys(blockers)),
            "action": "ABSTAIN_AND_REPORT_GAPS",
        }
    if empty_obs or stale_fcst or blockers:
        return {
            "route": "AMBIGUOUS",
            "fallback_recommended": bool(fallback_tools),
            "recommended_fallback_tools": fallback_tools,
            "fallback_flag": "FALLBACK_SOURCE" if fallback_tools else None,
            "reasons": list(dict.fromkeys(blockers + warnings)),
            "action": "TRIGGER_FALLBACK_AND_DISCLOSE_UNCERTAINTY",
        }
    return {
        "route": "CORRECT",
        "fallback_recommended": False,
        "recommended_fallback_tools": [],
        "reasons": [],
        "action": "SYNTHESIZE_WITH_NUMERIC_FIREWALL",
    }
