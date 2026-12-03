from typing import Literal
from pydantic import Field, StrictBool
from .base import CamelModel


class PdfPageChoice(CamelModel):
    page_number: int = Field(gt=0)
    role: Literal["body", "guide", "cover", "copyright", "contents", "preface", "unknown"]
    included: StrictBool


class PdfPageSelection(CamelModel):
    revision: int = Field(ge=0)
    pages: list[PdfPageChoice] = Field(max_length=2000)
