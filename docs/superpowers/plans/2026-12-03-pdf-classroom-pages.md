# PDF classroom pages implementation plan

**Goal:** Show PDF source pages in class, reversibly exclude non-teaching pages, and attach explicitly requested vision analysis to teaching context.

**Approved design:** User approved the scope on 2026-12-03. Raw snapshots/assets, point IDs, messages and mastery records remain unchanged. New imports get conservative local suggestions. Existing courses only change after preview and explicit save. Front matter is not deleted. Ambiguous/mixed pages remain included by default. This is page-based reading, not semantic knowledge extraction.

**Architecture:** Store versioned page participation and point/page vision references in the existing source metadata. Derive teaching eligibility from point source mappings, enforce it at classroom entry and statistics, preserve all management/read views. Use a dedicated classroom source panel backed by scoped source/material APIs. Explicit vision POST validates point/page ownership before sending images and links only successful analyses. No schema migration or new dependency.

**Tech stack:** Existing FastAPI/SQLAlchemy/SQLite; Vue 3/Element Plus/TypeScript; pytest/node test/Playwright.

### Task 1: Page policy (TDD)
- [x] Add `apps/api/tests/test_pdf_page_selection.py`: role suggestions (cover/copyright/contents/preface/guide/body/unknown), ambiguous introduction with definitions retained; import defaults; existing preview read-only; reversible save; conflict protection; source/point/history preservation.
- [x] Run focused pytest and observe missing service failure.
- [x] Add `services/pdf_pages.py`, schema/routes under courses, initialize policy on draft import. Role and inclusion are independent; revisions protect stale writes. No page-number-specific rules for the private textbook.
- [x] Use eligibility in classroom entities/navigation, course counters, overview and resume. Reject hidden-page teaching with a clear conflict; allow source reading/restoration.
- [x] Run focused tests plus PDF/course/teaching regressions.

### Task 2: User-facing page review and source (TDD)
- [x] Add pure typed page helpers with node tests for eligible navigation and source image selection.
- [x] Add `PdfPageReview.vue` in import/detail views: current/suggested roles, page preview, inclusion switches, proposal/apply/reset; no write on opening. Existing records are retained; original page numbers never shift.
- [x] Add `PdfSourcePage.vue`: current-point source pagination, original rendered image, zoom, missing-image state, OCR as secondary collapsible text; keyed by course/point with stale-response guards.
- [x] Filter classroom navigation and label excluded items in management views. Keep current layout; add collapsible source area.

### Task 3: Explicit vision (TDD)
- [x] Add tests for cross-course/wrong-point material rejection before provider invocation, success binding, failed analysis not attached, stale/removed/excluded sources not used in context.
- [x] Add `services/source_vision.py` and scoped point source-vision routes. Reuse existing vision provider; never call on mount/navigation; successful results enter next teacher request with provenance and unverified-formula caveat.
- [x] Add model selection, consent note, loading/error/result UI to source panel; no automatic teacher request/paid API test.

### Task 4: Verification and documentation
- [x] Run full backend pytest, node tests and production build; isolate all fixtures/databases from user data.
- [x] Browser verify image rendering, review save/restore and missing-source feedback with synthetic PDF; record real outcomes.
- [x] Update README and dedicated delivery document with limitations, old-course workflow and commands. Safely restart only owned backend if needed and check health.

No automatic git commit: preserve pre-existing changes and user PDF/screenshots. No external API calls without explicit user action.


## Completion evidence (2026-12-03)

- Backend: 405 passed / 1 skipped; private 15-page textbook: separately 1 passed.
- Frontend: 35 tests passed; type checking and production build passed.
- Isolated Chrome browser: five scenario groups passed, no page errors, no real model calls. Reproducible script: `docs/qa/pdf_classroom_browser.py`.
- Follow-up regressions cover mixed naive/aware timestamps, excluded historical reads, weekly counts, cross-page diagrams, cross-account isolation, same-image/different-material vision caches and range changes during vision requests.
- All-hidden PDF classroom links now instruct the user to restore pages (browser RED then GREEN).
- API restarted after process ownership/idle checks; API, frontend and proxy health are HTTP 200.
- User guide / limitations / actual logs: `docs/PDF_CLASSROOM_PAGES.md`. No true vision-provider acceptance, no automatic changes to user courses, no git commit.
