# P3.3 Test Report

Date: 2026-12-01

## Automated verification

- API full pytest suite: **338/338 passed**. Covers parser nodes/edges/branch labels, source preservation, structural validation, general graph rules, unsupported state diagrams, import persistence, course API, teaching-context projection, non-Mermaid exclusion, and idempotent backfill.
- Web Node test suite: 21/21 passed. Existing source-preview DOM renderer regression includes a stub for the new diagram panel.
- Web `npm run build`: passed, including `vue-tsc` and Vite production build. Vite still warns that the main bundle exceeds 500 kB.
- `git diff --check`: passed.

## Manually specified sample

Parser tests contain a branching loop flowchart with a start, decision, yes/no labels, two process nodes, an end, and a loop. Expected node/edge IDs and labels are asserted directly. Additional fixtures cover a missing edge target, missing flow start/end, architecture graph without flow-only requirements, and state diagram source retention.

## Not verified

There is no manually labelled corpus for image, scanned PDF, SVG, PPTX, or DOCX diagrams. Therefore image node/text/edge/bounding-box accuracy is not measured and no accuracy figure is claimed. No live model call validates AI teaching accuracy or cost. No browser E2E test exercises real diagram interactions. API tests emit existing Starlette deprecation and SQLAlchemy delete row-count warnings, but pass.
