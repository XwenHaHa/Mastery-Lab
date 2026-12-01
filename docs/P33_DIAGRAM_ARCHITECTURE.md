# P3.3 Diagram Architecture

## Flow

1. Existing import parsers create P2 `MaterialDocument` and `MaterialNode` records.
2. Only code nodes marked `mermaid` are sent to the deterministic `DiagramRecognizer`.
3. The versioned result records source text, source locator, SHA-256, parser/schema versions, nodes, edges, confidence, status, and validation issues.
4. `DiagramRecord` references course, document, source node, and optional source asset. The original canonical source remains intact.
5. Course source preview exposes the records. `DiagramStudyPanel` supports node selection, adjacent edge inspection, branch stepping, and source comparison.
6. Teaching context receives parsed structures only. The prompt treats labels as untrusted quoted source text and forbids invented business meaning.

## Endpoints

- `GET /api/v1/courses/{course_id}/diagrams` lists course diagrams after course ownership validation.
- `GET /api/v1/courses/{course_id}/source-document` includes diagram data in the existing source preview response.

## Parser scope

The parser supports a limited subset of Mermaid `flowchart` single-edge statements, basic node shapes, labels, and TB/TD/BT/RL/LR layout directions. Generic Mermaid `graph` is kept as a graph and does not require start/end nodes. State diagrams and unknown syntax retain their original source and return `unsupported`. Chained statements, subgraphs, styles, HTML labels, DOT, SVG and other diagram dialects are not implemented.

## Cache and versions

`content_hash` is SHA-256 of source. `schema_version=1` and `parser_version=mermaid-flowchart-v1`. A node/hash/parser unique constraint and startup backfill make recognition idempotent and allow future parser versions. There is no asynchronous recognition queue or separate DiagramAnalysis history in this phase.
