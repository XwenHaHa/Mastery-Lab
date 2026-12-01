from app.services.formula_recognition import FormulaRecognizer, extract_formula_candidates, normalize_formula


def test_extracts_display_and_inline_latex_without_losing_original_markup():
    source = r"""Energy: $E = mc^2$.

$$\frac{-b \pm \sqrt{b^2-4ac}}{2a}$$"""
    formulas = extract_formula_candidates(source, source_type="markdown")

    assert [item.latex for item in formulas] == ["E = mc^2", r"\frac{-b \pm \sqrt{b^2-4ac}}{2a}"]
    assert [item.original_content for item in formulas] == ["$E = mc^2$", r"$$\frac{-b \pm \sqrt{b^2-4ac}}{2a}$$"]
    assert [item.parse_status for item in formulas] == ["parsed", "parsed"]
    assert [item.source_location["formula_index"] for item in formulas] == [0, 1]


def test_preserves_mathml_and_does_not_claim_ocr_confidence():
    mathml = '<math><msup><mi>x</mi><mn>2</mn></msup></math>'
    formulas = extract_formula_candidates(mathml, source_type="web")

    assert len(formulas) == 1
    assert formulas[0].mathml == mathml
    assert formulas[0].original_content == mathml
    assert formulas[0].recognition_method == "native_mathml"
    assert formulas[0].confidence is None


def test_unrecognized_image_formula_is_explicitly_unsupported():
    formula = normalize_formula(
        original_content="",
        source_type="pdf",
        source_location={"page_number": 3, "bounding_box": [10, 20, 80, 40]},
        recognition_method="image_ocr",
    )

    assert formula.parse_status == "unsupported"
    assert formula.confidence is None
    assert formula.source_location["page_number"] == 3


def test_formula_hash_is_deterministic_and_sensitive_to_content():
    first = normalize_formula(original_content=r"\alpha + \beta", source_type="markdown")
    same = normalize_formula(original_content=r"\alpha + \beta", source_type="markdown")
    changed = normalize_formula(original_content=r"\alpha - \beta", source_type="markdown")

    assert first.content_hash == same.content_hash
    assert first.content_hash != changed.content_hash


def test_manual_golden_formulas_preserve_common_structures():
    cases = [
        (r"2+3=5", "equation", None),
        (r"\frac{a}{b}", "expression", "fraction"),
        (r"\sqrt{x+1}", "expression", "radical"),
        (r"x_i^2", "expression", "subscript"),
        (r"(a+(b-c))", "expression", None),
        (r"\sum_{i=1}^{n} i", "expression", "sum"),
        (r"\int_0^1 x\,dx", "expression", "integral"),
        (r"\lim_{x\to0} \frac{\sin x}{x}", "expression", "limit"),
        (r"\frac{dy}{dx}", "expression", "derivative"),
        (r"\begin{bmatrix}a&b\\c&d\end{bmatrix}", "matrix", "matrix"),
        (r"\alpha+\beta", "expression", None),
        (r"F=ma\,\text{N}", "equation", None),
        (r"\ce{H2O}", "expression", None),
    ]
    for expression, expected_type, expected_feature in cases:
        formula = normalize_formula(f"${expression}$", "markdown")
        assert formula.latex == expression
        assert formula.formula_type == expected_type
        assert formula.parse_status == "parsed"
        if expected_feature:
            assert formula.semantic_structure["features"][expected_feature] is True


def test_formula_recognizer_adapter_uses_deterministic_native_extraction():
    formulas = FormulaRecognizer().recognize("$x^2$", source_type="markdown")

    assert len(formulas) == 1
    assert formulas[0].latex == "x^2"
    assert formulas[0].recognition_method == "native_markup"
