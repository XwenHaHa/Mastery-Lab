# P3.3 Known Issues and Limits

## Scope limits

1. Deterministic extraction currently covers a limited Mermaid flowchart subset. Chained statements, complex subgraphs/styles, state diagrams, Graphviz DOT, SVG, and diagrams embedded in PDF/PPTX/DOCX are unsupported.
2. Independent images and embedded visual figures are not converted to graph topology. P3.1 image understanding is not engineering-grade diagram recognition. No image-specific confidence calibration or source bounding boxes are implemented.
3. The UI is an interactive node/relationship list in the source preview, not a spatial canvas. Zoom, pan, drag editing, cross-region edges, and source-region highlighting are absent.
4. Selected node and path are stored in browser local storage; diagram mastery is not persisted as course learning progress.
5. AI receives full parsed diagram context, but clicking a UI node does not yet send that selected-node identity into the existing classroom conversation. Node-specific AI dialogue is incomplete.
6. No DiagramAnalysis history, correction workflow, async task queue, retry UI, or manual re-recognition API exists.

## Accuracy and safety

Unsupported syntax retains source and is not represented as a successful empty graph. Diagram labels are treated as untrusted text in the teaching prompt and rendered as text. The parser is not a professional engineering validation tool and does not execute SVG/HTML.

There is not enough real-world material to report image accuracy, model cost, or large-document performance.

## Acceptance status

The Mermaid minimum path?parsing, P2 source-linked persistence, source-preview interaction, and teaching-context projection?passes automated tests. The broader task-book requirements for image/multi-format recognition, spatial canvas, node-specific AI interaction, manually labelled visual benchmarks, and browser E2E remain incomplete. P3.3 is not claimed as fully accepted; stop here for user review.
