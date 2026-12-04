# Classroom Focus Implementation Plan

> Execution: use executing-plans, perform implementation locally; request a bounded read-only final review per requesting-code-review; the user-approved design is in the matching specs file.

**Goal:** Give the lecture more space with independent panel collapse and reversible focus mode.

**Architecture:** `useClassroomLayout` owns only UI visibility. Focus overlays normal preferences rather than overwriting them. `ClassroomView.vue` preserves mounted input/PDF state and reading anchors; `TeachingFlowPanel.vue` reuses existing action gating in a compact variant.

**Tech Stack:** Existing Vue 3 / TypeScript / Element Plus, Node test + Vite SSR, Python Playwright with isolated FastAPI/SQLite and loopback mock gateway.

## Task 1 — State regression first
- [x] Create `apps/web/src/__tests__/classroomLayout.test.mjs` with actual imports of `/src/composables/useClassroomLayout.ts` through the existing Vite SSR test pattern.
- [x] Assert wide/narrow defaults, independent toggles, focus hiding all panels, temporary composer, exact restoration, repeated cycles and instance isolation.
- [x] Run `node --test apps/web/src/__tests__/classroomLayout.test.mjs`; observe missing module failure.
- [x] Implement composable using computed effective visibility and unmodified normal refs; rerun green.

## Task 2 — Browser regression and UI
- [x] Create `docs/qa/classroom_focus_browser.py`, reuse isolated PDF fixture and mock gateway; record baseline failure for missing desktop collapse button.
- [x] Modify `apps/web/src/views/ClassroomView.vue`: bind layout refs; accessible directory and composer toggles; focus toolbar; retain input/activity/PDF DOM; explicit grid placement; scroll-anchor restore around layout mutations; Esc lifecycle cleanup.
- [x] Modify `apps/web/src/components/TeachingFlowPanel.vue`: optional compact prop, only allowed START/CONTINUE/NEXT/RESTART and RESUME in compact view, no duplicated teaching state logic.
- [x] Run browser regression through `apps/api/.venv/Scripts/python.exe docs/qa/classroom_focus_browser.py`; verify layout dimensions, draft, model stream, source page persistence, dark/light/narrow, Esc and privacy.

## Task 3 — Validation and delivery
- [x] Run `node --test --test-concurrency=1 apps/web/src/__tests__/*.test.mjs`.
- [x] Run `npm.cmd run build` in `apps/web` (includes vue-tsc).
- [x] Run existing PDF/classroom HTTP browser regressions and built focus browser test.
- [x] Inspect screenshots and `git diff --check`; review edits for focus trapping, stream side effects, accidental data writes and extra dependencies.
- [x] Update `README.md` and `docs/CLASSROOM_FOCUS.md` with exact usage, commands, evidence and limitations. Do not claim real model validation from mocked streams. Leave changes uncommitted for user review.

## Verification record — 2026-12-04
- 46 Node tests passed, typecheck and production build exited 0.
- Focus browser regression: 11 checks passed in development and built modes; PDF and HTTP regressions: 8 checks each, no pageErrors.
- Narrow PDF scroll-container transition was reproduced RED, then fixed with a shared reading viewport and verified GREEN.
- Screenshots and result JSON copied to the ignored local `docs/review/classroom-focus/` evidence directory.
- No real model calls, new dependencies, user database writes or deployment. Existing large-chunk build warning remains documented.
- Independent read-only review found one narrow PDF auto-follow regression; reproduced RED, fixed the signed-distance check, reran all frontend/build/browser checks GREEN. No unresolved confirmed review findings.
