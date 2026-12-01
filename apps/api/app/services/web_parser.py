from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from .md_parser import CodeBlock, ParsedChapter, ParsedMaterial, ParsedSection


class WebImportError(Exception):
    def __init__(self, message: str, *, status_code: int = 422):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Node | str] = field(default_factory=list)
    parent: Node | None = None

    def text(self) -> str:
        return "".join(child.text() if isinstance(child, Node) else child for child in self.children)


def _decode(content: bytes, headers: dict[str, str]) -> tuple[str, str]:
    declared = ""
    content_type = headers.get("content-type", "")
    matched = re.search(r"charset\s*=\s*[\"']?([\w.-]+)", content_type, re.I)
    if matched:
        declared = matched.group(1)
    for encoding in (declared, "utf-8", "windows-1252"):
        if not encoding:
            continue
        try:
            return content.decode(encoding), encoding
        except (LookupError, UnicodeDecodeError):
            pass
    return content.decode("utf-8", errors="replace"), "utf-8-replace"


class TreeBuilder(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("document")
        self.stack = [self.root]
        self.node_count = 0

    def handle_starttag(self, tag, attrs):
        self.node_count += 1
        if self.node_count > 100000 or len(self.stack) > 128:
            raise WebImportError("网页 HTML 结构超过安全解析上限")
        node = Node(tag.lower(), {key.lower(): value or "" for key, value in attrs}, parent=self.stack[-1])
        self.stack[-1].children.append(node)
        if tag.lower() not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def _walk(node: Node):
    yield node
    for child in node.children:
        if isinstance(child, Node):
            yield from _walk(child)


def _first(node: Node, tags: set[str]) -> Node | None:
    return next((item for item in _walk(node) if item.tag in tags), None)


def _text(node: Node) -> str:
    return re.sub(r"\s+", " ", node.text()).strip()


def _clean(node: Node) -> None:
    noise = {"script", "style", "noscript", "svg", "canvas", "iframe", "form", "nav", "footer", "header", "aside", "button", "input", "select", "textarea"}
    ad_tokens = re.compile(r"(^|[-_ ])(ad|ads|advert|advertisement|cookie|banner|sidebar|navigation|nav|footer|header)([-_ ]|$)", re.I)
    for child in list(node.children):
        if not isinstance(child, Node):
            continue
        marker = " ".join((child.attrs.get("id", ""), child.attrs.get("class", "")))
        if child.tag in noise or ad_tokens.search(marker):
            node.children.remove(child)
        else:
            _clean(child)


def _inline_runs(node: Node, base_url: str, warnings: list[str], assets: list[dict], image_fetcher) -> list[dict]:
    runs = []
    for child in node.children:
        if isinstance(child, str):
            if child:
                runs.append({"text": child})
            continue
        if child.tag == "br":
            runs.append({"text": "\n"})
        elif child.tag == "img":
            source = child.attrs.get("src") or child.attrs.get("data-src") or ""
            absolute = urljoin(base_url, source) if source else ""
            alt = child.attrs.get("alt", "")[:500]
            key = ""
            if absolute and image_fetcher:
                try:
                    mime, data = image_fetcher(absolute)
                    suffix = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}[mime]
                    key = hashlib.sha256(data).hexdigest()[:24]
                    if not any(asset["key"] == key for asset in assets):
                        assets.append({"key": key, "data": data, "filename": f"web-image-{key}{suffix}",
                                       "caption": alt or "网页图片（未进行图像识别）",
                                       "locations": [{"part": "web", "image_url": absolute}]})
                except Exception as exc:
                    warnings.append(f"图片下载失败：{absolute}（{getattr(exc, 'message', '网络或格式错误')}）")
            elif absolute:
                warnings.append(f"图片未下载，保留原始链接：{absolute}")
            runs.append({"text": alt or "网页图片（未进行图像识别）", "href": absolute or None,
                         "image_url": absolute or None, "image_key": key or None, "source_url": absolute or None})
        else:
            nested = _inline_runs(child, base_url, warnings, assets, image_fetcher)
            if child.tag == "a":
                href = child.attrs.get("href", "")
                absolute = urljoin(base_url, href) if href else ""
                for run in nested:
                    run["href"] = absolute
            if child.tag in {"strong", "b", "em", "i", "code", "del", "s"}:
                for run in nested:
                    run["bold"] = child.tag in {"strong", "b"}
                    run["italic"] = child.tag in {"em", "i"}
                    if child.tag == "code":
                        run["inline_code"] = True
            runs.extend(nested)
    return runs


def _tables(node: Node, base_url: str, warnings: list[str], assets: list[dict], image_fetcher, location) -> list[dict]:
    blocks = []
    for table_index, table in enumerate((item for item in _walk(node) if item.tag == "table"), 1):
        rows = [item for item in _walk(table) if item.tag == "tr"]
        cells = []
        columns = 0
        for row_index, row in enumerate(rows, 1):
            column = 1
            for cell in (item for item in row.children if isinstance(item, Node) and item.tag in {"th", "td"}):
                span = min(20, max(1, int(cell.attrs.get("colspan", "1")) if cell.attrs.get("colspan", "1").isdigit() else 1))
                cells.append({"row": row_index, "column": column, "row_span": 1,
                              "col_span": span, "blocks": [{"id": hashlib.sha1(f"{location}:{table_index}:{row_index}:{column}".encode()).hexdigest()[:20],
                              "content_type": "paragraph", "content": {"text": _text(cell), "runs": _inline_runs(cell, base_url, warnings, assets, image_fetcher)},
                              "hierarchy": [], "order_index": 0, "source_location": {**location, "table_index": table_index, "row": row_index, "column": column},
                              "material_refs": [], "metadata": {}}]})
                column += span
            columns = max(columns, column - 1)
        blocks.append({"id": hashlib.sha1(f"{location}:{table_index}".encode()).hexdigest()[:20],
                       "content_type": "table", "content": {"rows": len(rows), "columns": columns, "cells": cells},
                       "hierarchy": [], "order_index": 0, "source_location": {**location, "table_index": table_index},
                       "material_refs": [], "metadata": {}})
    return blocks


def parse_web_html(html: str | bytes, *, original_url: str, final_url: str, fetched_at: str,
                   status_code: int, encoding: str = "utf-8", headers: dict[str, str] | None = None, image_fetcher=None) -> ParsedMaterial:
    if isinstance(html, bytes):
        html, encoding = _decode(html, headers or {"content-type": f"text/html; charset={encoding}"})
    tree = TreeBuilder()
    try:
        tree.feed(html)
        tree.close()
    except WebImportError:
        raise
    except Exception as exc:
        raise WebImportError("网页 HTML 解析失败") from exc
    title_node = _first(tree.root, {"title"})
    title = _text(title_node) if title_node else ""
    description = ""
    lang = ""
    for node in _walk(tree.root):
        if node.tag == "meta" and node.attrs.get("name", "").lower() == "description":
            description = node.attrs.get("content", "")[:2000]
        if node.tag == "html":
            lang = node.attrs.get("lang", "")[:30]
    body = _first(tree.root, {"body"}) or tree.root
    if any(node.tag == "input" and node.attrs.get("type", "").lower() == "password" for node in _walk(body)):
        raise WebImportError("网页似乎需要登录；不会尝试绕过访问限制", status_code=403)
    _clean(body)
    main = _first(body, {"main", "article"}) or body
    main = Node(main.tag, main.attrs, list(main.children), main.parent)
    if main is body:
        main.children = list(body.children)
    base_url = final_url
    warnings: list[str] = []
    assets: list[dict] = []
    blocks: list[dict] = []
    hierarchy: list[dict] = []
    block_counter = 0
    skip = {"html", "body", "main", "article", "section", "div", "figure", "figcaption", "ul", "ol", "dl", "thead", "tbody", "tfoot", "tr"}

    def emit(kind: str, node: Node, meta: dict | None = None, text_override: str | None = None):
        nonlocal block_counter, hierarchy
        if kind == "table":
            for block in _tables(node, base_url, warnings, assets, image_fetcher, {"part": "web", "block_index": block_counter}):
                block["order_index"] = block_counter
                blocks.append(block)
                block_counter += 1
            return
        text = text_override if text_override is not None else _text(node)
        runs = _inline_runs(Node("span", children=[Node("img", node.attrs)]) if node.tag == "img" else node, base_url, warnings, assets, image_fetcher)
        if not text and not any(run.get("image_key") or run.get("image_url") for run in runs):
            return
        block_counter += 1
        block_id = hashlib.sha1(f"{original_url}:{block_counter}:{kind}:{text}".encode()).hexdigest()[:20]
        metadata = meta or {}
        level = metadata.get("heading_level", 0)
        if level:
            hierarchy = [item for item in hierarchy if item["level"] < level]
            hierarchy.append({"id": block_id, "level": level, "title": text})
        blocks.append({"id": block_id, "content_type": kind, "content": {"text": text, "runs": runs},
                       "hierarchy": [dict(item) for item in hierarchy], "order_index": block_counter - 1,
                       "source_location": {"part": "web", "block_index": block_counter, "url": final_url},
                       "material_refs": [], "metadata": metadata})

    def visit(node: Node):
        if node.tag in skip:
            for child in node.children:
                if isinstance(child, Node):
                    if child.tag == "table":
                        emit("table", child)
                    elif child.tag in {"ul", "ol"}:
                        visit(child)
                    else:
                        visit(child)
            return
        if re.fullmatch(r"h[1-6]", node.tag):
            emit("heading", node, {"heading_level": int(node.tag[1])})
            return
        if node.tag in {"p", "div"} and any(isinstance(child, Node) and child.tag in {"p", "div", "ul", "ol", "table", "pre", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"} for child in node.children):
            for child in node.children:
                if isinstance(child, Node):
                    visit(child)
            return
        if node.tag == "li":
            parent_tag = node.parent.tag if node.parent else "ul"
            list_node = node.parent
            level = 0
            while list_node and list_node.tag in {"li", "ul", "ol"}:
                if list_node.tag in {"ul", "ol"}:
                    level += 1
                list_node = list_node.parent
            emit("list_item", node, {"list": {"ordered": parent_tag == "ol", "level": max(0, level - 1)}})
            for child in node.children:
                if isinstance(child, Node) and child.tag in {"ul", "ol"}:
                    visit(child)
            return
        if node.tag in {"ul", "ol"}:
            for child in node.children:
                if isinstance(child, Node) and child.tag == "li":
                    visit(child)
            return
        if node.tag == "pre":
            code = _first(node, {"code"})
            language_match = re.search(r"(?:language|lang)-([\w+#.-]+)", (code.attrs.get("class", "") if code else ""), re.I)
            emit("code_block", node, {"language": language_match.group(1).lower() if language_match else "text"})
            return
        if node.tag == "blockquote":
            emit("quote", node)
            return
        if node.tag == "table":
            emit("table", node)
            return
        if node.tag in {"p", "address", "dt", "dd"}:
            emit("paragraph", node)
            return
        if node.tag == "img":
            emit("paragraph", node)
            return
        if node.tag in {"hr", "br"}:
            return
        if node.tag == "a" and not _text(node):
            return
        for child in node.children:
            if isinstance(child, Node):
                visit(child)

    for child in main.children:
        if isinstance(child, Node):
            visit(child)
    if not blocks or not any(block["content"].get("text", "").strip() or block["content_type"] == "table" for block in blocks):
        raise WebImportError("网页没有可解析的正文内容；动态渲染页面不执行 JavaScript")
    if not title:
        title = next((block["content"]["text"] for block in blocks if block["content_type"] == "heading"), "网页教材")
        warnings.append("网页未提供页面标题，已使用正文标题")
    chapter = ParsedChapter(title, description, [])
    current_point = None
    code_blocks = 0
    for block in blocks:
        level = block["metadata"].get("heading_level", 0)
        if level == 1 and not block["metadata"].get("is_title"):
            if chapter.points:
                chapter = ParsedChapter(block["content"]["text"], "", [])
            else:
                chapter.title = block["content"]["text"]
            current_point = None
        if level >= 2 or current_point is None:
            point_title = block["content"].get("text") if level else chapter.title
            current_point = ParsedSection(point_title or chapter.title, max(level, 3))
            chapter.points.append(current_point)
        if block["content_type"] == "code_block":
            language = block["metadata"].get("language", "text")
            current_point.code_blocks.append(CodeBlock(language, len(block["content"].get("text", "").splitlines())))
            code_blocks += 1
        current_point.content.append(_markdown_for_block(block))
        current_point.source_block_ids.append(block["id"])

    source = {"schema_version": 1, "parser_version": "web-v1", "document_id": hashlib.sha256(original_url.encode()).hexdigest()[:24],
              "source_type": "web", "source_name": title, "original_url": original_url, "final_url": final_url,
              "description": description, "language": lang, "fetched_at": fetched_at, "http_status": status_code,
              "encoding": encoding, "blocks": blocks, "point_sources": {}, "warnings": warnings}
    return ParsedMaterial(title, description, [chapter], warnings,
                          {"chapters": 1, "knowledgePoints": len(chapter.points), "codeBlocks": code_blocks,
                           "characters": sum(len(point.text) for point in chapter.points), "sourceBlocks": len(blocks),
                           "images": len(assets), "tables": sum(block["content_type"] == "table" for block in blocks)},
                          source, assets)


def _markdown_for_block(block: dict) -> str:
    content = block["content"]
    if block["content_type"] == "table":
        rows = [f"[表格：{content['rows']} 行 × {content['columns']} 列]"]
        for cell in content["cells"]:
            value = "\n".join(child["content"].get("text", "") for child in cell["blocks"])
            rows.append(f"[行 {cell['row']}，列 {cell['column']}；跨 {cell['row_span']} 行 × {cell['col_span']} 列]\n{value}")
        return "\n\n".join(rows)
    text = content.get("text", "")
    if block["content_type"] == "heading":
        return "#" * min(6, block["metadata"].get("heading_level", 1)) + " " + text
    if block["content_type"] == "code_block":
        language = block["metadata"].get("language", "text")
        return f"```{language}\n{text}\n```"
    if block["content_type"] == "quote":
        return "\n".join("> " + line for line in text.splitlines())
    if block["content_type"] == "list_item":
        marker = "1. " if block["metadata"].get("list", {}).get("ordered") else "- "
        return "  " * block["metadata"].get("list", {}).get("level", 0) + marker + text
    return "".join(run.get("text", "") + ("" if run.get("image_key") else "") for run in content.get("runs", [])) or text






