# P3.1 Test Report

## Automated checks

- `apps/api/.venv/Scripts/python.exe -m pytest apps/api/tests/test_vision_provider.py apps/api/tests/test_vision_analysis.py -q`: 8 targeted tests passed.
- `apps/api/.venv/Scripts/python.exe -m pytest apps/api/tests -q`: all 322 backend tests passed.
- `npm run build` in `apps/web`: TypeScript check and production Vite build.
- `git diff --check`: whitespace/error-marker check.

Final full-suite result: 322 passed. The suite emitted four existing warnings: one Starlette deprecated AnyIO `BlockingPortal` alias and three SQLAlchemy delete-row-count warnings in the DOCX import test. Frontend production build passed; Vite emitted its existing advisory that the main chunk exceeds 500 kB. `git diff --check` passed.

## Covered behaviors

- Original bytes are sent as `image_url` data URL to `/chat/completions` with server-held bearer credentials.
- Upstream rejection fails explicitly; the provider does not retry as text-only.
- Bounding boxes outside normalized bounds, with zero area, or malformed coordinates are discarded.
- Analysis results cache by image/model/prompt context; force reanalysis reaches the provider again.
- Failed state is persisted without exposing the key and is retryable.
- Cross-course material access is rejected before file access.
- The frontend's camelCase request reaches the API route and response.

## Not yet verified

No real API credential was provided in this work session. Therefore no live provider compatibility test, visual semantic evaluation, or human review of diagram/chart/screenshot explanations was performed. Configure an existing vision-capable model and test one diagram, one code screenshot, and one chart before treating visual accuracy as accepted. Any estimate box must be reviewed against the source image.