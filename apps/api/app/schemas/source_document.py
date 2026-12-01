"""P2.1 read-only source preview.

Only the envelope uses camelCase. Versioned parser blocks remain snake_case;
source paragraph/table/row/column indices are 1-based (not preview offsets).
"""
from __future__ import annotations

from typing import Any

from pydantic import Field

from .base import CamelModel


class SourceDocumentPreview(CamelModel):
    available: bool
    document_id: str = ""
    source_name: str = ""
    source_type: str = ""
    total: int = Field(default=0, ge=0)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=100, ge=1, le=200)
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    original_url: str = ""
    final_url: str = ""
    fetched_at: str = ""
    page_title: str = ""
    diagrams: list[dict[str, Any]] = Field(default_factory=list)
