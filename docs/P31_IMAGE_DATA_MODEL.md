# P3.1 Image Data Model

## Source asset

The original image stays in the existing `materials` record and course-scoped local file path. P3.1 does not overwrite, resize, or mutate the source asset. Upload extension, MIME, signature, and size checks remain owned by the material library; vision analysis additionally decodes the image and rejects images exceeding 40 million pixels.

## `vision_analyses`

| Field | Meaning |
| --- | --- |
| `id` | Surrogate primary key |
| `material_id` | Required source material; cascade deleted with the material |
| `model_config_id` | Existing model configuration; nullable/set null if configuration is removed |
| `model_name` | Model identifier returned by the upstream provider when available |
| `image_sha256` | Source asset hash recorded at analysis time |
| `prompt_version` | Version of the system teaching prompt |
| `cache_key` | Hash over source hash, model configuration identity, prompt version, and prompt |
| `prompt` | Effective teaching prompt and learner question |
| `status` | `pending`, `succeeded`, or `failed` |
| `explanation` | Learner-facing response text |
| `regions_json` | Validated JSON array of normalized estimated regions |
| `raw_response_json` | Bounded upstream response snapshot for local provenance |
| `error_message` | Bounded failure summary; does not include the API key |
| `created_at`, `updated_at` | UTC lifecycle timestamps |

A unique constraint is intentionally not used for cache keys: a failed row is updated for retry, while the force option reuses the matching row. An index supports cache lookup. `create_all()` creates this additive table for both fresh and existing local databases; schema version advances from 10 to 11.

## Ownership and deletion

Every analysis request fetches the source row using both `material_id` and `course_id`, then resolves the relative path through the material-library containment checks. A wrong course receives the same not-found behavior as an unknown material. Deleting a material cascades its derivative analysis rows; the image file is handled by the existing material deletion workflow.