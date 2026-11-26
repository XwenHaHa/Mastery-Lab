"""Bounded, local-only OOXML package validation. Never extracts ZIP paths."""
from __future__ import annotations

import posixpath
import zlib
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED

from lxml import etree

from ..core.config import settings


class DocxParseError(ValueError):
    """Safe, actionable error; do not expose filesystem paths or XML contents."""


def relation_target(part: str, target: str) -> str:
    target = unquote(target)
    url = urlsplit(target)
    if url.scheme or url.netloc or '\\' in target or '\x00' in target:
        raise DocxParseError('DOCX 包含不安全的内部关系路径')
    result = posixpath.normpath(posixpath.join('' if url.path.startswith('/') else posixpath.dirname(part), url.path.lstrip('/')))
    if result.startswith('/') or result == '..' or result.startswith('../'):
        raise DocxParseError('DOCX 内部关系超出文档包')
    return result


def read_package(path: Path) -> tuple[dict[str, bytes], dict[str, etree._Element]]:
    try:
        if not 0 < path.stat().st_size <= settings.max_material_bytes:
            raise DocxParseError('DOCX 文件为空或超过教材大小上限')
        with ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > settings.docx_max_entries:
                raise DocxParseError('DOCX 包内条目数超过上限')
            total = 0
            names: set[str] = set()
            for info in infos:
                name = info.filename
                if (not name or name in names or name.startswith('/') or '\\' in name
                        or ':' in name or any(p in ('..', '.') for p in name.split('/'))
                        or any(ord(c) < 32 for c in name)):
                    raise DocxParseError('DOCX 包含重复或不安全的文件路径')
                names.add(name)
                if 'vbaproject' in name.lower() or name.lower().endswith('.docm'):
                    raise DocxParseError('不支持含宏的 DOCX 文档')
                if info.flag_bits & 1:
                    raise DocxParseError('不支持加密的 DOCX 文档')
                if info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    raise DocxParseError('不支持的 DOCX 压缩方式')
                total += info.file_size
                if (info.file_size > settings.docx_max_entry_bytes
                        or total > settings.docx_max_uncompressed_bytes
                        or info.file_size > max(1, info.compress_size) * settings.docx_max_compression_ratio):
                    raise DocxParseError('DOCX 解压大小或压缩比超过安全上限')
            required = {'[Content_Types].xml', '_rels/.rels', 'word/document.xml'}
            if not required <= names:
                raise DocxParseError('DOCX 缺少必要的文档结构')
            entries = {}
            actual_total = 0
            for info in infos:
                if info.is_dir(): continue
                data = bytearray()
                with archive.open(info) as stream:
                    while chunk := stream.read(65536):
                        actual_total += len(chunk)
                        if (len(data) + len(chunk) > settings.docx_max_entry_bytes
                                or actual_total > settings.docx_max_uncompressed_bytes):
                            raise DocxParseError('DOCX 实际解压大小超过安全上限')
                        data.extend(chunk)
                entries[info.filename] = bytes(data)
        xml = {}
        node_count = 0
        for name, data in entries.items():
            if name.endswith(('.xml', '.rels')):
                parser = etree.XMLPullParser(events=('start',), resolve_entities=False, load_dtd=False,
                                             no_network=True, huge_tree=False, recover=False)
                for offset in range(0, len(data), 65536):
                    parser.feed(data[offset:offset + 65536])
                    node_count += sum(1 for _ in parser.read_events())
                    if node_count > settings.docx_max_xml_nodes:
                        raise DocxParseError('DOCX XML 节点数量超过安全上限')
                root = parser.close()
                if root.getroottree().docinfo.doctype:
                    raise DocxParseError('DOCX 禁止 DTD 和外部实体')
                xml[name] = root
                if name.endswith('.rels'):
                    parent = PurePosixPath(name)
                    part = '' if name == '_rels/.rels' else str(parent.parent.parent / parent.name[:-5])
                    if root.tag != '{http://schemas.openxmlformats.org/package/2006/relationships}Relationships':
                        raise DocxParseError('DOCX 关系结构无效')
                    ids = set()
                    for rel in root:
                        if not rel.get('Id') or not rel.get('Type') or rel.get('Id') in ids:
                            raise DocxParseError('DOCX 存在重复关系 ID')
                        if 'vbaproject' in rel.get('Type', '').lower():
                            raise DocxParseError('不支持含宏的 DOCX 文档')
                        ids.add(rel.get('Id'))
                        if rel.get('TargetMode') != 'External':
                            target = relation_target(part, rel.get('Target', ''))
                            if target not in entries:
                                raise DocxParseError('DOCX 内部资源缺失')
        ct = xml['[Content_Types].xml']
        if (ct.tag != '{http://schemas.openxmlformats.org/package/2006/content-types}Types'
                or not any(t.get('PartName') == '/word/document.xml' and t.get('ContentType') ==
                           'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml' for t in ct)):
            raise DocxParseError('DOCX 内容类型无效或并非普通 Word 文档')
        main_rels = [r for r in xml['_rels/.rels'] if r.get('Type', '').endswith('/officeDocument')]
        if (len(main_rels) != 1 or main_rels[0].get('TargetMode') == 'External'
                or relation_target('', main_rels[0].get('Target', '')) != 'word/document.xml'):
            raise DocxParseError('DOCX 主文档关系无效或不受支持')
        types = ' '.join(t.get('ContentType', '').lower() for t in ct)
        if 'macroenabled' in types or 'vbaproject' in types:
            raise DocxParseError('不支持含宏的 DOCX 文档')
        return entries, xml
    except DocxParseError:
        raise
    except (OSError, BadZipFile, RuntimeError, ValueError, KeyError, EOFError, zlib.error, etree.XMLSyntaxError) as exc:
        raise DocxParseError('DOCX 文件损坏，无法读取文档包或 XML；请重新另存为 .docx') from exc
