# P2.3 PDF Deep Parsing and OCR Delivery Report

## Implemented

- Added page-level classification for native text, image scans, mixed content, complex two-column layout, uncertain pages, empty pages, and damaged pages.
- Added word-level coordinates, page dimensions, image coverage, table extraction, formula candidate preservation, OCR confidence, and page quality metadata. PDF pages are capped at 300 for local processing; generated previews are capped at 300 pages / 30 MB total.
- Added local CPU RapidOCR with Chinese/English recognition for scanned pages and image regions on mixed pages. OCR text is tagged separately and never represented as native PDF text.
- Added PDF source snapshots, page-number references in teaching context, per-page JPEG previews staged in the existing materials library, PDF source preview on course import, and a PDF-specific source projection that preserves chapter/point mapping.
- No schema or database migration was required.

## Dependencies and footprint

- `pdfplumber==0.11.11` (MIT): PDF text layout and table extraction.
- `pypdfium2==5.15.2` (Apache-2.0/BSD-3-Clause and PDFium notices): PDF rendering backend; Windows wheels are available.
- `rapidocr-onnxruntime==1.2.3` (Apache-2.0), ONNX Runtime, OpenCV and NumPy: local CPU OCR. Python package models observed in this environment total about 13.6 MB; runtime wheels increase installed footprint substantially. No separate model download was needed during this run.
- Test-only fixture generation uses `reportlab==4.4.9` (BSD license) and `pypdf==5.1.0`; neither is required by the application runtime. The generator uses installed Windows Arial, Microsoft YaHei and Segoe UI Symbol fonts; generated PDF fixtures embed their needed glyphs.
- No network upload is performed for OCR.

## Sample corpus and verification

Regenerate the checked-in sample corpus from the API directory with:

`\.venv\Scripts\python.exe tests\fixtures\pdf_p23\generate_samples.py`

Five representative real PDF files are present under `apps/api/tests/fixtures/pdf_p23/`:

- `01_native_text.pdf`: native text and code sample; classified `native_text`, expected sentence retained.
- `02_scanned.pdf`: two full-page raster scans; classified `scanned_image`, actual RapidOCR recognized English and Chinese (`路由`) text, confidence and bounding boxes were checked.
- `03_mixed.pdf`: native paragraph plus raster figure label; classified `mixed`, native and OCR runs were verified separately through the upload and source-preview API flow.
- `04_table_formula.pdf`: vector table and embedded Greek Sigma formula; table row/column structure and formula text/candidate retention were verified.
- `05_two_column.pdf`: two-column native text; classified `complex_layout` and marked structurally uncertain rather than asserting a confident reconstructed reading order.

Additional fixtures cover a corrupt file, a zero-byte file and an encrypted PDF. A generated 301-page PDF verifies the configured page limit. An injected OCR-engine empty result verifies that every scanned page remains represented and warnings report OCR failure; this isolates the failure-handling path without pretending it is a real engine crash. These cases are not counted among the five representative PDFs.

## Verified results

- API full suite: **288 passed** on Windows Python 3.13; `pip check` reported no broken requirements.
- P2.3 sample tests include real OCR, Chinese recognition, tables, formula glyphs, coordinate/quality metadata, mixed-document upload preview and source-origin checks, invalid inputs and page-limit rejection.
- Frontend production build succeeded; `node --test src/__tests__/*.test.mjs`: **19 passed**.
- Frontend build retains an existing warning for a minified JavaScript chunk over 500 kB.
- DOCX/PPTX/Markdown regression coverage is included in the full API and frontend test runs; no schema migration was introduced.

## Known limitations and acceptance status

- Representative sample and upload/OCR acceptance coverage is now in place, but this is not a blanket claim that every P2.3 requirement is complete. The current parser does not reconstruct complex columns into independently ordered streams; it marks layout quality uncertain. The table is preserved as extracted structure, but confidence-based trust gating and dedicated formula/table preview UI are not complete.
- Embedded figures are not extracted individually; whole-page JPEG snapshots provide a visual fallback and image understanding is not claimed.
- The error matrix tests empty, corrupt, encrypted and over-page-limit input. A separate byte-size cap and a PDF containing one selectively damaged page were not verified in this pass.
- OCR has been verified on this small Windows sample set for English and a Chinese phrase. Broad Chinese/mixed-language accuracy, poor scans, CPU throughput, and OCR engine startup/model behavior on clean machines still need benchmarking.
- Because these remaining capabilities/verification gaps are material, **P2.3 is not marked fully accepted**. Stop here; do not start P2.4 until the project owner accepts the limitations or closes them.




## 2026-12-03 scanned-textbook repair

Follow-up evidence and exact commands: `docs/PDF_SCAN_IMPORT_FIX.md`. Sparse/watermark-only native text on a full-page raster now routes to full-page OCR. Character count plus vertical distribution prevents even long footer or header/footer overlays from suppressing OCR, both for full-page and mixed-page images. Chapter-level prose is preserved as point content; scanned/uncertain layouts conservatively use complete page sections instead of guessed headings. Page references are assigned by provenance, not similarity. The raw layers and page snapshots remain available, with explicit formula/layout uncertainty in the import warnings and teaching source context. Existing courses are not migrated or overwritten; re-import is required. This supersedes the earlier projection behavior, not the mathematical OCR limitations above.

Final follow-up verification: **379 passed / 1 skipped** in the API suite, **55 passed / 1 skipped** in PDF tests, the opt-in private textbook test separately **1 passed**, **32 frontend tests passed**, and production build succeeded. The supplied 15-page textbook yields 15 nonempty page sections (8,261 body characters); pages 8/14 now have 45/52 OCR blocks. The API was restarted and health checks through both the API and frontend proxy returned HTTP 200. Formula accuracy and browser/manual lesson verification are not claimed.


## 2026-12-03 classroom source pages and reversible participation

See `docs/PDF_CLASSROOM_PAGES.md` for the subsequent delivery. PDF classrooms now display original page images with zoom and paging. Conservative page-role suggestions can exclude front matter from teaching without deleting source pages, point IDs or learning history. Existing courses change only after explicit review/save; complete snapshots do not need re-import just to use this feature. Vision is requested only by an explicit button, with successful results scoped to the current point and source material. Formula correctness, semantic knowledge extraction and real-provider vision acceptance remain unclaimed.

Final combined API suite: **405 passed / 1 skipped**, with the opt-in private textbook separately **1 passed**; frontend **35 passed** plus successful production build. Five isolated browser scenario groups passed without page errors or real model calls. API/frontend/proxy health returned HTTP 200 after the owned API service was restarted. This adds browser verification, but does not remove the earlier mathematical OCR limitations or mark all of P2.3 accepted.
