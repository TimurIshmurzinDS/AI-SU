# Evidence-linked impact assessment

User authorizes autonomous implementation and agent delegation. Preserve existing dirty checkout and build on current Python/FastAPI/PostgreSQL system. Work in place because the running data and uncommitted application are the intended baseline. Do not commit unrelated changes.

## Design and acceptance

Expose a reproducible entity-centred evidence dossier, explicit relation types and derivation dependencies, and conservative hydropower/social/economic scenario assessment. Existing data must actually feed the dossier. Source assertions, shared-river associations, model assumptions and causal impacts must remain distinct. Missing units, dates, net head, turbine flow or causal baselines must block unsupported results rather than become defaults or zeroes.

## Tasks and ownership

1. Evidence agent: `backend/analytics/assessment_evidence.py` and its tests. `entity_evidence(entity_id: str) -> dict` reads canonical DWH records and source references; `assessment_inventory() -> dict` reports real coverage, missing inputs and relations. Reusable engine injection for isolated tests. Never infer identity from proximity. Bounded queries and parameter binding.
2. Hydropower agent: `backend/analytics/hydropower_assessment.py` and tests. `assess_hydropower(payload: dict) -> dict` is a pure guarded scenario calculator, with explicit units, provenance/assumptions, net head, turbine flow, efficiency and optional duration/capacity. Missing values yield structured gaps; invalid, infinite, negative or contradictory values are rejected. Do not substitute level for head or same-river flow for turbine flow.
3. Impacts agent: `backend/analytics/impact_assessment.py` and tests. `assess_impacts(payload: dict) -> dict` computes only explicitly supported scenario differences, gross energy value with currency/unit matching, and descriptive workforce/exposure outcomes; does not claim causal socioeconomic impact. Validate units, period, baseline, provenance and finite values. Record authoritative additional-source requirements.
4. Root: integrate authenticated API routes and AI-SU read tools, tie scenario outputs to evidence dossiers, and add integration tests. Save reproducible live inventory and example assessment outputs plus Russian usage/limitations documentation.
5. Independent review, fix findings, run focused regression and actual live-data smoke checks.

## Review focus

- Unitless generation/tariff cannot enter money or power calculations.
- Same-river links cannot imply turbine-flow or downstream exposure.
- Undated workforce cannot be annual jobs or jobs caused by a project.
- NaN/infinity, negative values, unknown IDs and malformed payloads fail safely.
- No-data, unavailable-source and zero-value states stay distinct; graph dependencies resolve to actual evidence.

## Validation

Tests first for meaningful calculation, provenance and refusal behavior. Run new modules plus existing analytics and water-tool regressions. Live snapshot is separately labelled and timestamped; fixture test counts are not data coverage claims.
