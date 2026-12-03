# PDF Scan Import Repair Implementation Plan

> Execute locally, task by task, using systematic debugging and test-driven development. The user approved the repair design on 2026-12-03.

**Goal:** Recover scanned-page content without turning watermarks, publisher text or formulas into empty course chapters.

**Architecture:** Keep pdfplumber/RapidOCR, page images and the existing pdf-v2 source-document contract. Sparse/watermark-only text over a large image must take the full-page OCR path. OCR/uncertain-layout documents use conservative page projection; reliable native headings retain all chapter and point text. Assign source references while building sections rather than guessing by text similarity. Raw source layers remain available; generated course text filters narrowly identified promotional watermarks. OCR warnings explicitly exclude formula/layout correctness guarantees.

**Tech Stack:** Python, pdfplumber, RapidOCR, existing FastAPI test client and pytest. No new dependency or external API.

## Design decisions

- Repair routing instead of swapping OCR engines: the supplied document already yields text with the installed engine.
- Prefer complete per-page drafts over guessed semantic chapters for scanned/complex documents. Native numbered headings remain supported.
- Do not silently migrate existing courses, replace user files, call external AI, or claim mathematical OCR support.
- Keep original page numbers and snapshots even when an individual page has no usable recognized text.

## Tasks

- [x] Add `apps/api/tests/test_pdf_import_regressions.py`: sparse/watermark native layers; overlapping images; complete native-layer preservation; noisy headings; chapter introduction/body retention; identical/cross-page text provenance; conservative scanned-page fallback; warnings and upload/confirmation persistence.
- [x] Run red tests with `apps/api/.venv/Scripts/python.exe -m pytest -c apps/api/pytest.ini apps/api/tests/test_pdf_import_regressions.py` and retain actual output in `docs/qa/pdf-scan-fix-red.log`.
- [x] Repair `apps/api/app/services/pdf_parser.py` with focused helpers, retaining existing projection schema and raw source provenance.
- [x] Run new and existing PDF tests, then the full API suite; retain logs in `docs/qa/pdf-scan-fix-*.log`.
- [x] Run an opt-in real-PDF upload/preview/confirmation test against the user's local sample in an isolated temporary database. Check 15 nonempty page sections, OCR on pages 8/14, exact page references and original previews; do not upload the copyrighted sample into tracked fixtures.
- [x] Review the diff and update `docs/P23_DELIVERY_REPORT.md` plus a focused repair report with actual results, limitations and re-import instructions.

## Acceptance

- The supplied PDF no longer produces seven fake/empty chapters. Original file name is the safe default course title; all fifteen pages have their recognized body and own source reference.
- Pages 8 and 14 run OCR despite the native watermark; native+OCR provenance and page images survive API preview and course confirmation.
- Native chapter-level body and preamble are never reduced only to the short chapter description.
- Formula/diagram OCR remains explicitly unverified; no invented LaTeX or claimed semantic reconstruction.
- Existing courses are untouched. Previously imported drafts require a fresh import to use the repaired parser.
## Review follow-up and final verification

- [x] Reproduce and fix long-footer and header/footer false searchable-layer detection using character count plus vertical distribution; cover full-page and mixed-image routes, including real searchable-layer no-re-OCR controls (6 failing edge cases before repair, 8 passing checks after).
- [x] Preserve a preceding chapter-title page in the introduction or first subsection's source references; verify projection round trips.
- [x] Verify OCR formula uncertainty reaches the teaching source context, including every point from the real textbook.
- [x] Final PDF tests: 55 passed / 1 skipped; opt-in real textbook: 1 passed; full API: 379 passed / 1 skipped; frontend: 32 passed; production build: passed. Warnings and raw log names recorded in `docs/PDF_SCAN_IMPORT_FIX.md`.
- [x] Restart only the verified local backend with the existing startup script; frontend kept running. Backend health, frontend home, and frontend API proxy returned HTTP 200. No automatic import/migration of existing user courses.
