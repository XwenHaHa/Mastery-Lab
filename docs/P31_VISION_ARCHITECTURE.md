# P3.1 Vision Architecture

## Scope

P3.1 adds image understanding for existing course-owned image materials. It does not add OCR, audio/video understanding, a new model registry, or cloud accounts. The image is sent to the model only after the learner explicitly chooses **Explain this image** or submits a follow-up question.

## Request flow

1. The Vue course-material preview loads the existing asset under its course context.
2. The learner selects an existing model configuration and optionally enters a question.
3. `POST /api/v1/courses/{course_id}/materials/{material_id}/vision` validates the request and resolves the model configuration on the server.
4. The service obtains the material with both course and material IDs, resolves its path through the material-library safe-path helper, and decodes it with Pillow. Images over 40 million pixels are rejected.
5. The OpenAI-compatible provider posts a `chat/completions` request with text and the original image as a Base64 data URL. It does not retry as a text-only request.
6. The response, explanation, validated regions, status, model/config identity, and cache key are persisted in `vision_analyses`; the source image remains unchanged.
7. The UI renders explanation text and only normalized, positive-area regions contained within the original image. Region labels are marked as model estimates.

## Cache and retry

The cache key includes image SHA-256, model configuration ID, Base URL, model name, configuration update timestamp, prompt version, and effective prompt. Successful results are reused. A force request reanalyzes. Failed requests are persisted with a sanitized provider error and can be retried using the same key.

## Privacy and failure behavior

- API keys are decrypted server-side only and are never included in API responses or logs.
- The browser does not persist image bytes, prompts, or credentials to local storage.
- Image bytes and provider response are not logged. The provider response is stored only in the local database for provenance/debugging.
- Unsupported image input, malformed responses, empty answers, timeouts, and upstream errors are surfaced as explicit failures; the system does not claim text-only models saw the image.
- Existing `course_id + material_id` ownership checks apply before the file is opened. Database cascade removes analysis rows when a material is deleted.

## API contract

Request JSON: `{ "modelConfigId": 1, "prompt": "What does this diagram show?", "force": false }`.

Success data includes `id`, `materialId`, `modelConfigId`, `modelName`, `status`, `explanation`, `regions`, `errorMessage`, `cached`, and `createdAt`. Regions use normalized source-image coordinates `[x, y, width, height]` in the 0..1 range. Invalid boxes are omitted. Text-only explanation remains available when the model returns no valid region coordinates.

## Limitations

The service is synchronous from the API consumer's perspective and currently has no streaming progress state. Real provider compatibility and semantic accuracy still require testing against a configured vision-capable endpoint and representative textbook diagrams, screenshots, and charts. Bounding boxes are approximate model output, not ground truth.