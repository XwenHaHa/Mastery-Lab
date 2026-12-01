# P2.5 统一教材数据模型

设计日期：2026-12-01。模型版本与解析器版本独立：统一模型 `schema_version=1`；DOCX/PPTX/PDF/web 的 parser_version 原样保留。Markdown 适配器版本单列。

## 1. 设计边界

`Course` 继续作为课程与教材拥有权边界；不重复造一套用户/租户归属。新建 `MaterialDocument` 关联一门课程（1:1 当前版本），`MaterialNode` 为有序可检索节点。现有 `materials` 仍管理实际素材文件，节点通过可空 FK 引用。旧 `Course.parse_meta.source_document` 是不可丢弃的原始格式快照，不再作为新规范节点的唯一存储。

## 2. 关系模型

```text
Course 1 ── 0..1 MaterialDocument 1 ── * MaterialNode
  │                                        │
  ├── * Chapter/KnowledgePoint              ├── parent node (optional)
  ├── * Material (assets) ◀─────────────────┘ asset_id
  └── learning sessions/progress (untouched)
```

- `material_documents`: course_id 唯一外键、document_key、schema_version、parser_version、source_type、title、source_uri、content_version、imported_at、parsed_at、parse_status、parse_summary、language、metadata_json、source_snapshot_json。
- `material_nodes`: document_id、node_key（每文档唯一）、parent_node_id、knowledge_point_id（可空，来源映射）、node_type、order_index、text_content、structured_content JSON、asset_id、source_location JSON、parse_quality、parse_status、metadata_json。索引覆盖文档顺序、点位过滤和节点类型筛选。
- 表格、列表、PPT slide、PDF 页块、公式等 payload 保持结构化 JSON；不能压成纯文本。所有未知 block 类型使用 `unknown` 统一节点类型，并在 metadata 保留原类型和原始 payload。

## 3. 统一定位

`source_location` 继续以 JSON 兼容既有富定位，另外适配器提供公共字段：`source_type/source_uri/page_number/slide_number/paragraph_index/block_index/table_index/row_index/column_index/bounding_box/heading_path/anchor/locator_metadata`。值只从解析器实测数据映射；缺失保持 null。具体 package part、slide id、PDF OCR 块等扩展字段原样留在 locator_metadata/原始快照。

## 4. 类型与质量

映射规则：heading→heading、list_item→list_item、code_block→code、table→table、slide→slide；已知段落/引用/图片/公式等保留专用类型；未知类型→unknown + original_type。质量值仅当解析器给出数值置信度时写入，PDF quality 枚举写入 parse_status/metadata，不伪造 0–1 置信度。文档与节点分别保留 warnings、未识别状态和原始 metadata。

## 5. 版本与来源引用

适配结果以内容哈希生成候选 document_key，持久化时再混入 course_id，避免同一文件导入不同课程时发生全局唯一键冲突；节点 ID 只在该文档版本内有效。当前数据库对每门课程仅保留一个当前规范文档。引用对象由 `document_key + node_key + source_type + source_uri + source_location + content_version` 构成。网页额外保留 original_url/final_url/fetched_at/http_status/encoding 和抓取内容 snapshot。教学 prompt 从规范节点读取来源/质量定位，不从自由文本猜测位置。

## 6. 教学读取 API

后端内部 `get_teaching_material(course, point_id=None, node_id=None, node_types=None, page_number=None, slide_number=None)` 返回文档元信息、筛选节点、结构化内容、来源位置、质量标记及 source snapshot 摘要。现阶段不返回邻接节点上下文，也没有对外 HTTP API。统一节点用于教学 prompt 的来源/质量引用；课程知识点正文仍是教学正文的权威内容，因其承载用户编辑和表格等投影内容。历史无规范文档课程由启动期幂等回填为 `legacy_unlocated` 节点；不重新解析文件。教学状态机、用户消息和学习记录结构保持不变。

## 7. 事务与兼容

新导入在课程、章节/知识点、素材和统一文档/节点同一 DB 事务中写入。迁移只新增表和索引；历史 source snapshot 原样保留，转换可重复执行，仅补缺失 document；无 snapshot 的历史课程从现存章节/知识点建立 legacy 节点，来源不确定性显式标记 `legacy_unlocated`。不得改写任何学习会话、教学进度、事件或历史消息。
