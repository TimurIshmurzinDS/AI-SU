# Adaptive evidence-aware cross-store retrieval

## Motivation

The Decision Agent must answer from several representations without treating a
store choice as the research contribution. Numeric and temporal facts remain in
PostgreSQL DWH; canonical entities, topology and source-backed relationships
remain in GraphDB; GIS exposes only known geometries; documents retain evidence
that has not been structured. The new layer first states what evidence an answer
requires, then builds a bounded route across those stores.

This mechanism is part of the existing AI Energy KZ Decision Agent. It does not
create a parallel research application and does not move observation rows into
RDF.

## Difference from HydroGraphRAG

HydroGraphRAG focused on ontology-grounded graph retrieval, bounded graph
navigation, spatial evidence and answer/abstain behaviour. This iteration keeps
those graph capabilities and extends the control problem from adaptive graph
retrieval to adaptive cross-store evidence retrieval. Route selection is driven
by required evidence types, dependencies and sufficiency, not graph-search
complexity alone.

## Typed evidence model

`EvidenceRequirementAnalyzer` converts the interpreted question into validated
Python structures. The supported types are `ENTITY`, `RELATION`, `TOPOLOGY`,
`NUMERIC`, `TEMPORAL`, `SPATIAL`, `DOCUMENT` and `PROVENANCE`. Requirements have
stable IDs, mandatory flags, dependencies, optional parameters and time ranges.

The first version uses deterministic language markers after the existing
DecisionPlanner interpretation. Malformed LLM JSON continues to use the existing
bounded repair and deterministic fallback. No additional LLM call is needed for
routing, dependency resolution or coverage.

An `EvidenceItem` records the requirement and retrieval step that produced it,
the store, evidence and epistemic types, entity ID, value/unit/time range and
source lineage. Unknown units stay unknown. Missing values are never converted
to zero.

## Store capability registry

`StoreCapabilityRegistry` is the single mapping from evidence types to preferred
and fallback stores:

| Evidence | Preferred | Fallback |
| --- | --- | --- |
| Entity | GraphDB | DWH |
| Relation, topology | GraphDB | — |
| Numeric, temporal | DWH | — |
| Spatial | GraphDB, GIS | — |
| Document | document adapter | — |
| Provenance | DWH, GraphDB | source catalog |

The document capability is intentionally an interface boundary in this
iteration. The repository has document ingestion and Bronze preservation but no
production vector retriever in the Decision Agent. A new vector platform was
therefore not introduced.

## Cross-store planning and sequential retrieval

`AdaptiveCrossStorePlanner` emits a typed `RetrievalPlan` containing ordered
`RetrievalStep` objects. Each step states its store, goal, input bindings,
dependencies, expected evidence and measurable counters. For a topology plus
time-series request, the route is GraphDB → DWH and the DWH input explicitly
references canonical entity IDs from the graph step. DWH-only and KG-only
questions do not query the other store merely for symmetry.

The existing `HybridRetriever` remains the guarded execution layer. SQL passes
through the basin allowlist, read-only transaction and timeout/row cap. SPARQL
passes through the read-only validator and bounded result cap. Existing LLM
retrieval planning can propose SQL/SPARQL, but it cannot execute either store.

Plans carry limits for total steps, SQL calls, SPARQL calls, document searches,
timeout and visited signatures. The current production execution is a bounded
pass with at most one SQL repair; there is no open-ended model tool loop.

## Sufficiency states

`EvidenceSufficiencyController` evaluates each requirement as `SATISFIED`,
`PARTIAL`, `MISSING`, `CONFLICTING` or `NOT_APPLICABLE`. A full-year request is
partial when retrieved quarter evidence covers fewer than four quarters.

The final state is:

- `ANSWER`: all mandatory requirements are satisfied;
- `PARTIAL`: a grounded subset exists but required evidence is absent or partial;
- `RETRIEVE_MORE`: a missing requirement is known to be retrievable in an
  allowed, unvisited store within limits;
- `ABSTAIN`: the question is outside the supported energy/hydrology domain or
  violates application scope.

Ordinary missing measurements result in `PARTIAL`, not `ABSTAIN`.

## Epistemic labels and provenance

`DIRECT` denotes a retrieved store fact, `COMPUTED` a deterministic operation,
`INFERRED` a source-backed graph path or deterministic inference, and
`INTERPRETED` the final narrative over evidence. Backend code assigns evidence
IDs and source references. After synthesis it also creates a claim/evidence link
for the final summary; the LLM never invents those IDs.

The report JSON now contains `adaptive_evidence`: entities, requirements, store
capabilities, plan and trace, evidence items, coverage and claim links. Report
metrics contain decision state, step count, evidence count and retrieval latency.
The Agent Workspace renders these fields in a compact collapsible “How the
answer was obtained” block.

## Examples

- “На какой реке расположена Мойнакская ГЭС?” → GraphDB only.
- “Какие данные по выработке ... за 2025 год?” → DWH only; graph is optional
  only when canonicalization is genuinely needed.
- River relation plus 2025 generation → GraphDB → DWH with canonical-ID binding.
- Upstream stations plus discharge → GraphDB topology → station IDs → DWH
  observations → deterministic aggregation.
- Existing entity with absent measurement → `PARTIAL`, with missing numeric
  evidence stated explicitly.
- Bitcoin price → `ABSTAIN`, retrieval skipped.

## Safety and application scope

Raw/Bronze and the general parser DWH may remain nationwide. Decision retrieval,
working KG and GIS remain strictly Ile–Balkhash scoped. The change introduces no
database migration, write query, destructive operation, coordinate generation or
synthetic production data. Existing ports and persistent volumes are untouched.

## Current limitations and benchmark plan

The deterministic requirement analyzer is deliberately small and should later
be evaluated against multilingual paraphrases. Temporal completeness currently
recognizes explicit annual quarter coverage; monthly/daily cadence needs
dataset-specific completeness profiles. Claim links cover the final summary,
not sentence-level claims. Document retrieval is an extension point, not a
vector index.

A future benchmark should freeze representative ILE–Balkhash fixtures and
compare route correctness, evidence coverage, unsupported-fact rate, latency and
store calls. It should include DWH-only, KG-only, KG→DWH, DWH→KG, incomplete and
OOD cases. No superiority claim is made before that evaluation.
