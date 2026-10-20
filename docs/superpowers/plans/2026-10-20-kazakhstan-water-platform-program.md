# Kazakhstan Water Platform Program Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the complete nationwide AI-SU water intelligence expansion as six independently testable releases followed by one portable release gate.

**Architecture:** Execute data truth and APIs before dependent visual/agent consumers, then containerise the verified system. Each linked sub-plan owns its files, interfaces, tests, commits, and acceptance; this program plan owns ordering and cross-system gates.

**Tech Stack:** Python, PostgreSQL, GraphDB/RDF, FastAPI, React/TypeScript, Leaflet, QGIS, Docker Compose

**Spec:** `docs/superpowers/specs/2026-10-20-kazakhstan-water-intelligence-platform-design.md`

## Global Constraints

- Execute natively in the current Codex session, as requested by the user, after plan approval.
- Preserve unrelated user changes and do not commit `.superpowers/`, local `~`, credentials, licences, generated data, or private snapshots.
- Use TDD for every feature/fix and run the owning plan's verification before its commit.
- Do not claim national data completeness; publish coverage and blockers by evidence class.
- Do not scrape commercial weather products or protected state services.
- The final release must pass clean-host core container startup and persistent restart.

## Review Focus

- A schema/API contract changes in an upstream plan: update dependent typed consumers before proceeding and rerun both suites.
- A live external source is unavailable: fixture/contract tests pass and the release reports a degraded source without inventing data.
- Existing local DWH/KG/EO snapshots use old identifiers: migrations preserve aliases/lineage and refuse destructive replacement.
- Current dirty worktree contains user edits: isolate implementation and never overwrite or include unrelated paths.
- Optional GraphDB/QGIS/local-model prerequisites are absent: core release remains startable and accurately reports blockers.

---

### Task 1: National water truth foundation

**Files:**
- Plan: `docs/superpowers/plans/2026-10-20-national-hydrography-and-river-intelligence.md`

**Interfaces:**
- Consumes: current parser/DWH/KG/spatial registry.
- Produces: eight basins, national reference reaches, canonical links, observations/topology, river-at/profile/network APIs.

- [ ] **Step 1: Execute every task in the linked national hydrography plan** using its red-green-refactor-verify cycles.
- [ ] **Step 2: Run its combined parser/backend/GIS regression set** and save the coverage report artifact outside Git-generated data paths.
- [ ] **Step 3: Review the API schema against the design spec** and update the checked-in typed contract documentation if it differs.
- [ ] **Step 4: Commit the release slice** only after national scope, eight-basin, reach click, and blocker acceptance pass.

### Task 2: Forecast model platform

**Files:**
- Plan: `docs/superpowers/plans/2026-10-20-forecast-model-platform.md`

**Interfaces:**
- Consumes: national boundary/basin assets from Task 1.
- Produces: model registry, run/artifact catalogue, official adapters, capability/tile/vector APIs.

- [ ] **Step 1: Execute every task in the linked forecast plan** with fixture-backed provider contracts before any live discovery.
- [ ] **Step 2: Run one bounded live discovery for each enabled official provider** when network access is approved; retain only timestamped contract results.
- [ ] **Step 3: Verify per-run lead arrays differ correctly across GFS, IFS/AIFS, and ICON** and partial runs never become falsely complete.
- [ ] **Step 4: Commit the release slice** after manifest → product → API acceptance passes.

### Task 3: Satellite product integration

**Files:**
- Plan: `docs/superpowers/plans/2026-10-20-satellite-products-integration.md`

**Interfaces:**
- Consumes: canonical objects from Task 1 and current EO storage.
- Produces: analyst-facing satellite catalogue/comparison, map adapter, settings diagnostics, coverage audit.

- [ ] **Step 1: Execute every task in the linked satellite plan** without changing existing import safety gates.
- [ ] **Step 2: Run EO unit/integration tests and the existing satellite E2E acceptance** with documented external skips only.
- [ ] **Step 3: Verify the map exposes only usable products while Settings retains operator diagnostics.**
- [ ] **Step 4: Commit the release slice** after product/entity/provenance acceptance passes.

### Task 4: Map workbench

**Files:**
- Plan: `docs/superpowers/plans/2026-10-20-map-layer-workbench.md`

**Interfaces:**
- Consumes: Tasks 1–3 APIs.
- Produces: Kazakhstan-only responsive map, layer catalogue, inspector, model-aware timeline, forecast/satellite rendering.

- [ ] **Step 1: Execute every task in the linked map plan** while preserving the established colour family and approved balanced layout.
- [ ] **Step 2: Run frontend unit, lint, build, accessibility, Playwright, and performance gates.**
- [ ] **Step 3: Compare desktop/tablet/mobile output to the approved visual direction** and correct only evidence-backed usability issues.
- [ ] **Step 4: Commit the release slice** after all eight basins, river selection, layers, timeline, and degraded states pass.

### Task 5: Water analyst AI

**Files:**
- Plan: `docs/superpowers/plans/2026-10-20-water-analyst-agent.md`

**Interfaces:**
- Consumes: Tasks 1–4 read APIs and map context.
- Produces: bounded water tools, evidence policy, map context handoff, analyst benchmark.

- [ ] **Step 1: Execute every task in the linked agent plan** without granting the model arbitrary database/network access.
- [ ] **Step 2: Run deterministic tools-only and configured-LLM evidence gates.**
- [ ] **Step 3: Verify unsupported flood certainty, missing data, and correlation/causality questions abstain correctly.**
- [ ] **Step 4: Commit the release slice** after numerical faithfulness and blocker acceptance pass.

### Task 6: Portable container release

**Files:**
- Plan: `docs/superpowers/plans/2026-10-20-portable-container-release.md`

**Interfaces:**
- Consumes: all application code, migrations, artifacts, and configuration from Tasks 1–5.
- Produces: pinned application image, unified Compose profiles, safe bootstrap, one-command wrappers, smoke proof, operator docs.

- [ ] **Step 1: Execute every task in the linked portable release plan.**
- [ ] **Step 2: Build from a clean checkout-equivalent Docker context** and start the core profile with empty volumes.
- [ ] **Step 3: Repeat with the available private snapshot/full prerequisites** and verify clear degraded blockers for anything absent.
- [ ] **Step 4: Stop/start the stack and prove data/artifact persistence** without using destructive volume flags.
- [ ] **Step 5: Run the complete release validation matrix** and commit only after core clean-host acceptance passes.

### Task 7: Final whole-system verification

**Files:**
- Modify only if a failing verification identifies an owned defect; follow the relevant sub-plan and TDD cycle.

**Interfaces:**
- Consumes: Tasks 1–6.
- Produces: final verification record and release-ready working tree.

- [ ] **Step 1: Run parser, backend, frontend, GIS, EO, forecast, agent, Compose, and clean-host smoke suites from documented commands.**
- [ ] **Step 2: Inspect `git diff`, `git status`, generated/untracked paths, and secret scanners** to ensure unrelated user files and private material are absent.
- [ ] **Step 3: Run a manual acceptance path**: select each basin, click a river, inspect data/topology, switch forecast models/times, toggle satellite products, ask AI-SU, restart containers.
- [ ] **Step 4: Use `superpowers:verification-before-completion`** and report exact passing evidence, remaining external-data limitations, and startup command.
- [ ] **Step 5: Use `superpowers:requesting-code-review`** for a final whole-branch review before declaring completion.

