# P3.3 Implementation Audit

Date: 2026-12-01

## Findings

This implementation reuses the P2 canonical material model and source preview. It does not replace the material tree or treat arbitrary image captions as verified topology. The supported deterministic input is a Mermaid code node carried by a material source node.

| Area | Existing capability | P3.3 reuse |
|---|---|---|
| Canonical material | `MaterialDocument`, `MaterialNode` persist source blocks and locators | Diagram rows reference document and source node |
| Assets | `Material` stores course assets and source refs | Optional `source_asset_id`; no image topology inference |
| P3.1 vision | Existing visual analysis API | Not duplicated; visual captioning is not verified edge extraction |
| P3.2 formulas | `FormulaContentRecord` stores formula extraction | Existing formula flow remains unchanged |
| AI provider | Existing teaching prompt and OpenAI-compatible provider | Verified Mermaid graph structure is added to teaching context |
| Source preview | Paginated source blocks and format-specific previews | Diagram data is included in source preview response |
| Diagram renderer | No Mermaid parser or renderer existed | Limited deterministic parser and interactive node/edge list |
| Diagram persistence | No Diagram table existed | New `DiagramRecord` table with hash and parser/schema versions |

## Risks

Image/PDF/PPTX/DOCX graph recognition has no verified topology pipeline or manually labelled accuracy benchmark. Source coordinates are retained when provided by upstream parsers; no guessed bounding boxes are generated. Unsupported Mermaid syntax is preserved and marked unsupported.
