# Water Analyst Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let non-technical hydrologists ask operational questions about a selected Kazakhstan water object and receive evidence-backed answers from the new hydrography, forecast, satellite, DWH, and KG contracts.

**Architecture:** Add bounded read-only domain tools to the existing Agent Hub rather than allowing model-authored SQL/SPARQL or network access. The map passes canonical selection/time context explicitly, and the response separates observations, forecasts, derived products, assumptions, blockers, and provenance.

**Tech Stack:** Python, FastAPI, existing Agent Hub/semantic query engine, PostgreSQL, GraphDB, React/TypeScript, pytest

**Spec:** `docs/superpowers/specs/2026-10-20-kazakhstan-water-intelligence-platform-design.md`

## Global Constraints

- The language model is not a source of water, weather, topology, or satellite facts.
- Tools are read-only, parameter-bounded, tenant/auth aware, and backend validated.
- Answers distinguish observation, forecast, satellite-derived result, computed relation, and inference.
- Missing evidence produces a blocker/abstention, not a plausible estimate.
- Flood outputs are experimental analytical risk indicators, not certified public warnings.
- Every numerical claim exposes object, parameter, unit, time, source/provenance, and quality.

## Review Focus

- User asks about a map segment with no canonical river: answer from reference metadata only and explain what cannot be joined.
- Station and river use similar names but lack a proven relation: do not merge their measurements.
- Forecast run becomes stale during a conversation: cite the run/valid time and flag freshness.
- User requests causal explanation from correlation: refuse the causal claim and return the available association evidence.
- A question spans several basins and exceeds tool limits: paginate/summarise coverage and disclose truncation.

---

### Task 1: Bounded water intelligence tools

**Files:**
- Create: `backend/agent_hub/water_tools.py`
- Create: `backend/agent_hub/test_water_tools.py`
- Modify: `backend/agent_hub/semantic_query_engine.py`
- Modify: `backend/agent_hub/semantic_catalog.py`
- Modify: `backend/agent_hub/providers.py`
- Modify: `backend/agent_hub/research_agent.py`

**Interfaces:**
- Consumes: hydro entity/profile/network/observations, forecast capabilities/products, and satellite comparison services.
- Produces: catalogue entries and provider tool schemas for `get_water_object_profile`, `trace_water_flow`, `get_water_observations`, `get_weather_forecast`, `get_satellite_products`, `compare_water_evidence`, plus matching allowlisted dispatch in `research_agent._execute_tool()`.

- [ ] **Step 1: Write failing tool tests** for canonical/reference selections, allowed parameters/date windows, pagination, proven relations, stale forecast, provenance, tenant/auth context, and rejection of arbitrary SQL/SPARQL/paths.
- [ ] **Step 2: Run** `python -m pytest -q -p no:cacheprovider backend/agent_hub/test_water_tools.py` and expect missing tools.
- [ ] **Step 3: Implement thin service adapters and registry schemas**; tools may compose existing services but may not mutate, acquire data, or trigger EO/forecast processing.
- [ ] **Step 4: Run water-tool and existing semantic-query safety tests; expect PASS.**
- [ ] **Step 5: Commit** `feat(agent): add bounded water intelligence tools`.

### Task 2: Evidence contract and hydrology answer policy

**Files:**
- Modify: `backend/agent_hub/evidence_contract.py`
- Modify: `backend/agents/llm_agents/energy_water_agent/prompts.py`
- Create: `backend/agent_hub/test_water_answer_policy.py`
- Modify: `backend/agent_hub/evidence_validator.py`

**Interfaces:**
- Consumes: Task 1 tool results.
- Produces: evidence kinds `OBSERVATION`, `FORECAST`, `SATELLITE_DERIVED`, `TOPOLOGY_DIRECT`, `TOPOLOGY_COMPUTED`, `REFERENCE_ONLY`; deterministic validation/abstention reasons.

- [ ] **Step 1: Write failing policy tests** for units/times/provenance, missing-as-zero, observation-versus-forecast language, correlation-versus-causality, unresolved identity, surface-area-versus-volume, and experimental flood-risk warning.
- [ ] **Step 2: Run the focused tests** and expect missing evidence classifications.
- [ ] **Step 3: Extend the deterministic validator and prompt contract** so factual answer sections can only cite returned evidence IDs and blockers survive synthesis.
- [ ] **Step 4: Run evidence validator, decision agent, and water policy tests; expect PASS.**
- [ ] **Step 5: Commit** `feat(agent): validate hydrology evidence classes`.

### Task 3: Map-to-agent context handoff

**Files:**
- Create: `frontend/src/features/map/AskAiSu.tsx`
- Create: `frontend/src/features/map/agentContext.ts`
- Create: `frontend/src/features/map/agentContext.test.mjs`
- Modify: `frontend/src/features/map/ObjectInspector.tsx`
- Modify: `frontend/src/api/agentHub.ts`

**Interfaces:**
- Consumes: current map selection, active basin/region, selected time/model/run/layers.
- Produces: `buildWaterAgentContext(state) -> WaterAgentContext` and a contextual `Ask AI-SU` action that opens the existing agent with explicit IDs/times, never pasted hidden UI prose.

- [ ] **Step 1: Write failing context tests** for canonical river, unresolved reach, HPP/reservoir path, forecast run/time, satellite product, cleared selection, and no accidental credential/debug fields.
- [ ] **Step 2: Run the pure test** and expect missing module.
- [ ] **Step 3: Implement context handoff and suggested operational questions** with accessible focus transfer and visible context summary.
- [ ] **Step 4: Run frontend build/map tests and an API test proving server-side validation of every context identifier; expect PASS.**
- [ ] **Step 5: Commit** `feat(map): connect water selections to AI-SU agent`.

### Task 4: Analyst benchmark and safe degradation

**Files:**
- Create: `research/benchmarks/water_analyst_v1.jsonl`
- Create: `scripts/evaluate_water_analyst.py`
- Create: `backend/agent_hub/test_water_analyst_benchmark.py`
- Modify: `scripts/validate_release.py`

**Interfaces:**
- Consumes: Tasks 1–3 and deterministic fixtures for all eight basins.
- Produces: benchmark metrics for evidence coverage, numerical faithfulness, blocker correctness, observation/forecast distinction, topology path accuracy, and latency.

- [ ] **Step 1: Add failing benchmark gate cases** covering river status, water quality, upstream HPP relation, model horizon, satellite change, empty basin, conflicting sources, and unsupported flood certainty.
- [ ] **Step 2: Run the deterministic evaluator** and record failures before the new tools/policy are enabled.
- [ ] **Step 3: Implement evaluator and release thresholds** without placing private records or secrets in the benchmark.
- [ ] **Step 4: Run the benchmark in tools-only deterministic mode and configured LLM mode; require evidence/number/blocker gates and document LLM-unavailable degradation.**
- [ ] **Step 5: Commit** `test(agent): gate water analyst evidence quality`.

