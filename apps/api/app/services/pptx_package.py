"""Bounded, non-extracting OOXML package reader for PPTX."""
from __future__ import annotations

import posixpath
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zlib import error as ZlibError
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

from lxml import etree

from ..core.config import settings

PKG_REL = 'http://schemas.openxmlformats.org/package/2006/relationships'


class PptxParseError(ValueError):
    """Safe user-facing PPTX parsing error."""


@dataclass
class PptxPackage:
    entries: dict[str, bytes]
    xml: dict[str, etree._Element]

    def relationships(self, part: str) -> dict[str, dict[str, str]]:
        if part:
            parent, filename = posixpath.split(part)
            name = posixpath.join(parent, '_rels', filename + '.rels')
        else:
            name = '_rels/.rels'
        root = self.xml.get(name)
        if root is None:
            return {}
        result = {}
        for rel in root:
            result[rel.get('Id', '')] = {
                'type': rel.get('Type', ''), 'target': rel.get('Target', ''),
                'mode': rel.get('TargetMode', 'Internal'),
            }
        return result

    def resolve(self, part: str, rel_id: str) -> str | None:
        rel = self.relationships(part).get(rel_id)
        if not rel:
            raise PptxParseError('PPTX 引用了不存在的关系')
        if rel['mode'].lower() == 'external':
            return None
        target = rel['target']
        parsed = urlsplit(target)
        target = unquote(parsed.path)
        if parsed.scheme or parsed.netloc or '\\' in target or '\x00' in target:
            raise PptxParseError('PPTX 包含不安全的内部关系路径')
        result = posixpath.normpath(target.lstrip('/') if target.startswith('/') else posixpath.join(posixpath.dirname(part), target))
        if result in ('', '.', '..') or result.startswith('../') or result.startswith('/') or ':' in result:
            raise PptxParseError('PPTX 内部关系超出文档包')
        if result not in self.entries:
            raise PptxParseError('PPTX 内部关系目标不存在')
        return result


def read_package(path: Path) -> PptxPackage:
    try:
        if not 0 < path.stat().st_size <= settings.max_material_bytes:
            raise PptxParseError('PPTX 文件为空或超过教材大小上限')
        with ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > settings.pptx_max_entries:
                raise PptxParseError('PPTX 包内条目数超过上限')
            names: set[str] = set()
            total = 0
            for info in infos:
                name = info.filename
                if (not name or name in names or name.startswith('/') or '\\' in name or ':' in name
                        or any(part in ('..', '.') for part in name.split('/'))
                        or any(ord(char) < 32 for char in name)):
                    raise PptxParseError('PPTX 包含重复或不安全的文件路径')
                names.add(name)
                lower = name.lower()
                if 'vbaproject' in lower or lower.endswith('.pptm'):
                    raise PptxParseError('不支持含宏的 PowerPoint 文件')
                if info.flag_bits & 1:
                    raise PptxParseError('不支持加密的 PPTX 文件')
                if info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    raise PptxParseError('PPTX 包含不支持的压缩方式')
                total += info.file_size
                if (info.file_size > settings.pptx_max_entry_bytes
                        or total > settings.pptx_max_uncompressed_bytes
                        or info.file_size > max(1, info.compress_size) * settings.pptx_max_compression_ratio):
                    raise PptxParseError('PPTX 解压大小或压缩比超过安全上限')
            required = {'[Content_Types].xml', '_rels/.rels', 'ppt/presentation.xml'}
            if not required <= names:
                raise PptxParseError('PPTX 缺少必要的演示文稿结构')
            entries: dict[str, bytes] = {}
            actual_total = 0
            for info in infos:
                if info.is_dir():
                    continue
                chunks = bytearray()
                with archive.open(info) as stream:
                    while chunk := stream.read(65536):
                        actual_total += len(chunk)
                        if len(chunks) + len(chunk) > settings.pptx_max_entry_bytes or actual_total > settings.pptx_max_uncompressed_bytes:
                            raise PptxParseError('PPTX 实际解压大小超过安全上限')
                        chunks.extend(chunk)
                entries[info.filename] = bytes(chunks)
    except PptxParseError:
        raise
    except (OSError, BadZipFile, EOFError, RuntimeError, ValueError, ZlibError) as exc:
        raise PptxParseError('PPTX 文件损坏或不是有效的 PowerPoint 演示文稿') from exc

    xml: dict[str, etree._Element] = {}
    node_count = 0
    for name, data in entries.items():
        if not name.endswith(('.xml', '.rels')):
            continue
        try:
            parser = etree.XMLPullParser(events=('start',), resolve_entities=False, load_dtd=False,
                                         no_network=True, huge_tree=False, recover=False)
            for offset in range(0, len(data), 65536):
                parser.feed(data[offset:offset + 65536])
                node_count += sum(1 for _ in parser.read_events())
                if node_count > settings.pptx_max_xml_nodes:
                    raise PptxParseError('PPTX XML 节点数量超过安全上限')
            root = parser.close()
            if root.getroottree().docinfo.doctype:
                raise PptxParseError('PPTX 禁止 DTD 和外部实体')
            xml[name] = root
            if name.endswith('.rels'):
                if root.tag != f'{{{PKG_REL}}}Relationships':
                    raise PptxParseError('PPTX 关系结构无效')
                ids: set[str] = set()
                parent, filename = posixpath.split(name)
                part = '' if name == '_rels/.rels' else posixpath.join(posixpath.dirname(parent), filename[:-5])
                for rel in root:
                    rel_id = rel.get('Id', '')
                    if not rel_id or rel_id in ids or not rel.get('Type') or not rel.get('Target'):
                        raise PptxParseError('PPTX 存在无效或重复关系 ID')
                    ids.add(rel_id)
                    if rel.get('TargetMode', '').lower() != 'external':
                        # Validate every internal target without opening or extracting to disk.
                        target = rel.get('Target', '')
                        parsed = urlsplit(target)
                        decoded = unquote(parsed.path)
                        if parsed.scheme or parsed.netloc or '\\' in decoded or '\x00' in decoded:
                            raise PptxParseError('PPTX 包含不安全的内部关系路径')
                        resolved = posixpath.normpath(decoded.lstrip('/') if decoded.startswith('/') else posixpath.join(posixpath.dirname(part), decoded))
                        if resolved in ('', '.', '..') or resolved.startswith('../') or resolved.startswith('/') or ':' in resolved:
                            raise PptxParseError('PPTX 内部关系超出文档包')
                        if resolved not in entries:
                            raise PptxParseError('PPTX 内部关系目标不存在')
        except PptxParseError:
            raise
        except (etree.XMLSyntaxError, ValueError, TypeError) as exc:
            raise PptxParseError('PPTX 包含损坏或无效的 XML') from exc

    package = PptxPackage(entries, xml)
    content_types = xml.get('[Content_Types].xml')
    expected_main = 'application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml'
    overrides = [item for item in content_types if item.get('PartName') == '/ppt/presentation.xml'] if content_types is not None else []
    declared_types = ' '.join(item.get('ContentType', '').lower() for item in content_types) if content_types is not None else ''
    if (content_types is None or content_types.tag != '{http://schemas.openxmlformats.org/package/2006/content-types}Types'
            or len(overrides) != 1 or overrides[0].get('ContentType') != expected_main
            or 'macroenabled' in declared_types or 'vbaproject' in declared_types):
        raise PptxParseError('PPTX 内容类型无效、含宏或并非普通 PowerPoint 演示文稿')
    root_rels = package.relationships('')
    office = [rel for rel in root_rels.values() if rel['type'].endswith('/officeDocument')]
    if len(office) != 1 or office[0]['mode'].lower() == 'external':
        raise PptxParseError('PPTX 缺少有效的演示文稿主关系')
    rid = next(rid for rid, rel in root_rels.items() if rel['type'].endswith('/officeDocument'))
    if package.resolve('', rid) != 'ppt/presentation.xml':
        raise PptxParseError('PPTX 主文档关系目标无效')
    if 'ppt/_rels/presentation.xml.rels' not in xml:
        raise PptxParseError('PPTX 缺少幻灯片关系表')
    return package
