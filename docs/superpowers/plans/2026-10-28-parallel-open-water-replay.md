# Bounded Parallel Open-Water Replay Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce wall time for immutable Sentinel COG source replays without changing their evidence, tile ordering, or default behavior.

**Architecture:** Add an opt-in, capped tile worker count to month replay. Sequential replay remains the default. Parallel workers each open the immutable ZIP independently and share only the precomputed archive digest; each worker retains its thread-local GDAL cache. The monthly receipt remains canonical and must validate exact expected tiles, pixels, and source links.

**Tech Stack:** Python 3.11+, `concurrent.futures.ThreadPoolExecutor`, Rasterio/GDAL, pytest.

**Spec:** This plan is a scoped performance change supporting `docs/superpowers/plans/2026-10-27-national-open-water.md` Tasks 4–5. It does not weaken any scientific or coverage gate.

## Global Constraints

- Worker count is an explicit integer from 1 to 4; default remains 1.
- Existing source allowlist, 200-tile ceiling, pinned archive SHA, source-index equality, and `COMPUTED_UNVALIDATED` status remain unchanged.
- Each thread owns its remote GDAL handles and ZIP handle; no concurrent access to a shared `ZipFile`.
- A month is accepted only when every expected tile passes exactly; any worker exception fails the month and writes no receipt.
- Already-running sessions are not modified or restarted.

## Review Focus

- Worker exception must propagate and leave no accepted receipt.
- `workers=0`, negative, bool, or >4 must fail closed.
- Parallel ordering must not alter receipt/source link validation.
- Default invocation must remain sequential and backward-compatible with injected test replay functions.
- Two workers must demonstrate overlapping independent tile work in a deterministic test, not a timing benchmark.

### Task 1: Opt-in parallel month replay

**Files:** Modify `scripts/audit_open_water_tile_replay.py`, `scripts/replay_open_water_archive.py`; extend `tests/test_audit_open_water_tile_replay.py` and `tests/test_replay_open_water_archive.py`.

**Interfaces:** `replay_archived_month(..., workers: int = 1)` and `run_replay_batch(..., workers: int = 1)`; CLI flag `--workers` defaults to 1, accepts only 1–4. Parallel tile reads use independent ZIP handles and the same precomputed archive SHA.

- [x] Write RED tests for actual bounded overlapping tile invocation, invalid worker counts, exception propagation/no receipt, and batch worker-bound validation.
- [x] Run the targeted tests and confirm they fail for the missing worker parameter/behavior (7 expected failures after relocating pytest temp to the writable workspace).
- [x] Implement minimum thread-pool dispatch while preserving sequential default, exact ordered aggregation, and immutable receipt checks.
- [x] Run focused replay tests and the full configured Python test suite. Focused: 25 passed. Full: `603 passed, 3 skipped`; the first run used an overlong Windows basetemp and had 12 filesystem path errors, then passed fully on short `release\\p281028a`.
- [x] Run isolated one-month two-worker source replay after existing live month sessions finish; compare the completed receipt against the strict archive coordinator. Keep four active sessions as the total live cap until this pilot demonstrates safe throughput.

## Execution and checkpoints

Native/in-place; no worktree or commit. Do not alter the active runs. The parallelism change is accepted only if behavior tests pass and a real one-month receipt validates byte-for-byte at the evidence-field level through the strict coordinator.
