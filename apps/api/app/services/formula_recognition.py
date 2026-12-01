"""Deterministic extraction and normalization for native formula markup."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

FORMULA_PARSER_VERSION = "formula-native-v1"
MATHML_RE = re.compile(r"<math\b[^>]*>.*?</math\s*>", re.IGNORECASE | re.DOTALL)
LATEX_BLOCK_RE = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]", re.DOTALL)
LATEX_INLINE_RE = re.compile(r"(?<!\\)\$(?!\$)([^\n$]+?)(?<!\\)\$")
SYMBOL_RE = re.compile(r"\\[A-Za-z]+|[α-ωΑ-Ω]|[∑∏∫∂∇∞≤≥≈≠∈∉⊂⊆∀∃]|[A-Za-z][A-Za-z0-9_]*")


@dataclass
class FormulaContent:
    original_content: str
    source_type: str
    latex: str = ""
    mathml: str = ""
    plain_text: str = ""
    formula_type: str = "unknown"
    variables: list[str] = field(default_factory=list)
    symbols: list[str] = field(default_factory=list)
    semantic_structure: dict[str, Any] = field(default_factory=dict)
    confidence: float | None = None
    recognition_method: str = "native_markup"
    source_location: dict[str, Any] = field(default_factory=dict)
    parse_status: str = "parsed"
    content_hash: str = ""
    parser_version: str = FORMULA_PARSER_VERSION
    metadata: dict[str, Any] = field(default_factory=dict)


def _has_top_level_equals(latex: str) -> bool:
    depth = 0
    escaped = False
    for char in latex:
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif char == "=" and depth == 0:
            return True
    return False


def _latex_features(latex: str) -> tuple[list[str], dict[str, Any]]:
    commands = sorted(set(re.findall(r"\\([A-Za-z]+)", latex)))
    features = {
        "fraction": any(command in {"frac", "dfrac", "tfrac"} for command in commands),
        "radical": any(command in {"sqrt"} for command in commands),
        "subscript": "_" in latex,
        "superscript": "^" in latex,
        "sum": any(command in {"sum", "prod"} for command in commands),
        "integral": any(command in {"int", "iint", "iiint", "oint"} for command in commands),
        "matrix": any("matrix" in command for command in commands) or bool(re.search(r"\\begin\s*\{[pbBvV]?matrix\}", latex)),
        "limit": "lim" in commands,
        "derivative": any(command in {"partial", "nabla"} for command in commands) or bool(re.search(r"\\frac\s*\{d", latex)),
        "commands": commands,
    }
    kind = "equation" if _has_top_level_equals(latex) else "expression"
    if features["matrix"]:
        kind = "matrix"
    return commands, {"kind": kind, "features": features}


def normalize_formula(original_content: str, source_type: str, *, source_location: dict[str, Any] | None = None,
                      recognition_method: str = "native_markup", confidence: float | None = None) -> FormulaContent:
    original = original_content or ""
    mathml_match = MATHML_RE.search(original)
    mathml = mathml_match.group(0) if mathml_match else ""
    if mathml:
        latex = ""
        plain_text = re.sub(r"<[^>]+>", " ", mathml)
        plain_text = re.sub(r"\s+", " ", plain_text).strip()
        symbols = list(dict.fromkeys(SYMBOL_RE.findall(plain_text)))
        structure = {"kind": "mathml", "features": {"source_preserved": True}}
        method = "native_mathml" if recognition_method == "native_markup" else recognition_method
    else:
        latex = original.strip()
        latex = re.sub(r"^\$\$|\$\$$", "", latex).strip()
        latex = re.sub(r"^\\\[|\\\]$", "", latex).strip()
        latex = re.sub(r"(?<!\\)\$(?!\$)|(?<!\\)\$", "", latex).strip()
        symbols, structure = _latex_features(latex)
        plain_text = re.sub(r"\\([A-Za-z]+)", r"\1", latex)
        method = recognition_method
    valid_confidence = confidence if isinstance(confidence, (int, float)) and 0 <= confidence <= 1 else None
    status = "parsed" if latex or mathml else ("unsupported" if recognition_method == "image_ocr" else "unrecognized")
    return FormulaContent(
        original_content=original,
        source_type=source_type,
        latex=latex,
        mathml=mathml,
        plain_text=plain_text,
        formula_type=structure.get("kind", "unknown"),
        variables=list(dict.fromkeys(token for token in symbols if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", token) and len(token) <= 2)),
        symbols=symbols,
        semantic_structure=structure,
        confidence=valid_confidence,
        recognition_method=method,
        source_location=dict(source_location or {}),
        parse_status=status,
        content_hash=hashlib.sha256(original.encode("utf-8")).hexdigest(),
    )


def extract_formula_candidates(source: str, *, source_type: str, source_location: dict[str, Any] | None = None) -> list[FormulaContent]:
    """Extract explicit LaTeX/MathML without guessing image or plain-text equations."""
    candidates: list[tuple[int, str]] = []
    for pattern in (MATHML_RE, LATEX_BLOCK_RE, LATEX_INLINE_RE):
        candidates.extend((match.start(), match.group(0)) for match in pattern.finditer(source or ""))
    candidates.sort(key=lambda item: item[0])
    results: list[FormulaContent] = []
    occupied_until = -1
    for _, markup in candidates:
        if _ <= occupied_until:
            continue
        occupied_until = _ + len(markup)
        location = dict(source_location or {})
        location["formula_index"] = len(results)
        results.append(normalize_formula(markup, source_type, source_location=location))
    return results


class FormulaRecognizer:
    """Replaceable adapter boundary for deterministic native formula extraction."""

    def recognize(self, source: str, *, source_type: str, source_location: dict[str, Any] | None = None) -> list[FormulaContent]:
        return extract_formula_candidates(source, source_type=source_type, source_location=source_location)
