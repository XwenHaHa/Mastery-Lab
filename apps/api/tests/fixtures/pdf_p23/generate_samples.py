from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

OUTPUT = Path(__file__).parent
FONT = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 100)


def new_page(path: Path, draw_page) -> None:
    output = canvas.Canvas(str(path), pagesize=letter)
    draw_page(output)
    output.save()


def native(output: canvas.Canvas) -> None:
    output.drawString(72, 740, "Python Functions")
    output.drawString(72, 710, "A function groups reusable instructions.")
    output.drawString(72, 680, "def add(a, b): return a + b")
    output.showPage()


def scanned(output: canvas.Canvas) -> None:
    for text in ("Python Functions 123", "FastAPI 路由 456"):
        image = Image.new("RGB", (900, 1200), "white")
        font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 78) if "路由" in text else FONT
        ImageDraw.Draw(image).text((60, 350), text, fill="black", font=font)
        stream = io.BytesIO()
        image.save(stream, format="PNG")
        output.drawImage(ImageReader(io.BytesIO(stream.getvalue())), 0, 0, width=612, height=792)
        output.showPage()


def mixed(output: canvas.Canvas) -> None:
    output.drawString(72, 740, "Mixed page: native text remains native.")
    image = Image.new("RGB", (900, 220), "white")
    ImageDraw.Draw(image).text((30, 45), "OCR figure label 789", fill="black", font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 70))
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    output.drawImage(ImageReader(io.BytesIO(stream.getvalue())), 70, 400, width=500, height=300)
    output.showPage()


def table_formula(output: canvas.Canvas) -> None:
    output.drawString(72, 740, "2.1 Runtime complexity")
    output.setFont("SymbolFallback", 12)
    output.drawString(72, 710, "The sum is Σ(i)=n(n+1)/2 and O(n^2).")
    output.setFont("Helvetica", 12)
    rows = [("Input", "Output"), ("2", "3"), ("4", "10")]
    x, y, col_width, row_height = 72, 620, 150, 28
    for row_index, row in enumerate(rows):
        for col_index, value in enumerate(row):
            left, bottom = x + col_index * col_width, y - row_index * row_height
            output.rect(left, bottom, col_width, row_height)
            output.drawString(left + 8, bottom + 9, value)
    output.showPage()


def two_column(output: canvas.Canvas) -> None:
    output.drawString(72, 740, "Two-column reading order")
    left = ["LEFT COLUMN START", "Left line 02", "Left line 03", "LEFT COLUMN END"]
    right = ["RIGHT COLUMN START", "Right line 02", "Right line 03", "RIGHT COLUMN END"]
    for index, text in enumerate(left):
        output.drawString(72, 680 - index * 28, text)
    for index, text in enumerate(right):
        output.drawString(330, 680 - index * 28, text)
    output.showPage()


def main() -> None:
    pdfmetrics.registerFont(TTFont("SymbolFallback", "C:/Windows/Fonts/seguisym.ttf"))
    new_page(OUTPUT / "01_native_text.pdf", native)
    new_page(OUTPUT / "02_scanned.pdf", scanned)
    new_page(OUTPUT / "03_mixed.pdf", mixed)
    new_page(OUTPUT / "04_table_formula.pdf", table_formula)
    new_page(OUTPUT / "05_two_column.pdf", two_column)
    (OUTPUT / "06_corrupt.pdf").write_bytes(b"not a pdf: damaged fixture")
    (OUTPUT / "07_empty.pdf").write_bytes(b"")
    from pypdf import PdfWriter
    writer = PdfWriter()
    writer.append(OUTPUT / "01_native_text.pdf")
    writer.encrypt("sample-password")
    with (OUTPUT / "08_encrypted.pdf").open("wb") as encrypted:
        writer.write(encrypted)


if __name__ == "__main__":
    main()













