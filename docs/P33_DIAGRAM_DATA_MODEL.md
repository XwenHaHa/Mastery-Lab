# P3.3 Diagram Data Model

## Implemented entity

The new `diagrams` table maps to `DiagramRecord`.

| Field | Purpose |
|---|---|
| `id` | Primary key |
| `course_id` | Owning course; cascade delete |
| `document_id` | P2 source document |
| `node_id` | P2 source node |
| `source_asset_id` | Optional asset reference; set null on asset deletion |
| `diagram_type`, `source_type`, `title` | Diagram kind and source context |
| `content_hash` | SHA-256 source hash |
| `schema_version`, `parser_version` | Format and parser version |
| `parse_status` | `parsed`, `unsupported`, or failure state |
| `diagram_json` | Versioned source, node, edge, locator, confidence, and validation payload |
| `created_at` | Record timestamp |

Nodes and edges are currently stored in versioned JSON rather than separate relation tables. Image regions and bounding boxes are not generated. P2 MaterialNode and source assets remain authoritative for original material.

## Diagram payload

The payload includes `diagram_type`, `source_type`, `source_content`, `source_location`, `recognition_method`, `confidence`, `schema_version`, `parser_version`, `content_hash`, `parse_status`, `nodes[]`, `edges[]`, and `issues[]`. Node IDs, labels, shapes, and types are preserved. Edges preserve endpoints, labels, edge type, and direction token. Flowcharts validate start/end; general graphs do not.

## Backfill

`ensure_diagram_records` scans canonical Mermaid code nodes on startup and inserts missing node/hash/parser combinations. Import writes the Diagram within the material transaction. Manual re-recognition endpoints and an asynchronous job queue are not yet available.
