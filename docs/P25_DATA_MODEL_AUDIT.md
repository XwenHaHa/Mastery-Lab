# P2.5 数据结构审计

审计日期：2026-12-01。范围：现存 P2.1 DOCX、P2.2 PPTX、P2.3 PDF、P2.4 网页、Markdown、数据库及 AI 读取路径。只审阅仓库代码、测试夹具和交付记录；未导入或扫描用户生产数据。

## 1. 各格式当前结构

- DOCX：`docx_parser.py` 读取 OOXML 正文，输出 `docx-v1` source snapshot；内容块含 `id/content_type/content/hierarchy/order_index/source_location/material_refs/metadata`。run 保存文本/格式/链接/图片，表格用单元格结构及合并关系；定位有 package part、段落、表格、行列索引。图片 bytes 分离进入素材库。
- PPTX：`pptx_parser.py` 输出 `pptx-v1`；每页为 `slide` 块，内容含标题、文本块、EMU 几何位置、paragraph level、表格、图片、speaker notes 和警告；定位含 OOXML part、slide id、slide number。图片关联素材。
- PDF：`pdf_parser.py` 输出 `pdf-v2`；同时有原页结果、OCR/文本块/表格、章节投影和通用 `blocks`。页块定位保存 page number、page type、quality、文本/OCR 块、表格；图片进入素材。低置信度/未识别通过 quality 与 warnings 标记。
- 网页：`web_parser.py` 输出 `web-v1`；通用块保存 heading、paragraph、list_item、quote、code_block、table 等；source snapshot 保存原始/最终 URL、抓取时间、HTTP 状态、编码、语言、警告。图片独立下载并绑定素材。
- Markdown：`md_parser.py` 直接返回 `ParsedMaterial/ParsedChapter/ParsedSection`，保留解析后的章节、知识点、Markdown 行文本和代码语言/行数；当前不生成 `source_document`，没有可查询的通用来源块或行号定位。

DOCX/PPTX/PDF/网页最终也有 `ParsedMaterial` 章节/知识点投影，但原始细节主要留在不同版本的 `source_document` JSON 中。

## 2. 当前差异与字段问题

- 来源块统一 envelope 已存在，但 parser versions、block types、内容 payload 各异；`slide`/`paragraph`/`code_block` 与 markdown section 投影不是一一对应。
- `source_location` 是任意 JSON dict：页码、幻灯片、段落、OOXML part、网页 URL 分散，无类型校验；未知字段能保留但读取端需自行判断。
- `hierarchy`、节点父子关系、内容次序表达不一致；表格子块嵌套在 cells，PPT 表格/图片嵌入 slide content，PDF 页面数据另在 `pages`。
- `parse_quality` 没有统一节点级字段，PDF 有明确质量，其他格式大多只在警告或 metadata 内表达。
- Markdown 没有源 snapshot，因此不能走来源预览/节点筛选入口；代码信息部分存在 `CodeBlock` 统计而非独立可引用节点。
- 网页文档 ID 基于 URL，PDF/DOCX/PPTX 使用内容或运行时标识；版本关系尚未统一。

## 3. 当前数据库

- SQLite + SQLAlchemy；`courses` 持有 `source_type/source_name/source_file/source_sha256/source_bytes/parse_meta`；来源 snapshot 和 point-to-block 映射嵌在 `parse_meta.source_document`。
- `chapters`/`knowledge_points` 是课程教学投影；知识点正文可编辑，来源映射按知识点 ID 保存在 snapshot 中。
- `materials` 是课程级图片/附件资产表，带 `source_ref` JSON 与独立文件存储；不是教材文档实体。
- 学习会话、进度、消息、活动、错题和掌握历史使用各自外键，不应随教材结构改动。
- 数据库 schema 当前为 9。启动时 `Base.metadata.create_all()` 加幂等的手工增量迁移；没有 Alembic 或独立 migration ledger。

## 4. AI 教学现状

`teaching_prompt.build_context_block()` 直接读取 `Course/Chapter/KnowledgePoint` 和 `point.content`，并调用 `source_document.source_context()` 从 JSON snapshot 获取部分来源引用。教学状态机与内容解析解耦，但正文仍是知识点文本投影，不是通用教材节点。

## 5. 主要问题

1. Markdown 不能使用源文档统一读取接口，五种源最终依赖两条路径。
2. 数据库没有教材文档及可查询节点实体；snapshot JSON 不便做类型/范围过滤和节点上下文读取。
3. 来源定位仅有自由 JSON，无公共 schema/校验和来源类型归一。
4. 解析质量在各格式中语义不统一；可能把未知/低质量当成普通正文。
5. parser snapshot 保留丰富结构，但课程正文投影会扁平化表格等内容；必须继续把 snapshot 作为事实源，不从扁平正文反造结构。
6. 重解析标识关系没有统一版本字段；需区分原始来源标识、解析器版本和统一 schema 版本。

## 6. 建议模型

引入版本化 `MaterialDocument` 和有序 `MaterialNode`：一个课程来源对应一份当前文档快照；节点字段为稳定 local id、parent、type、order、text、typed/structured JSON、asset FK、统一 source location、质量和原始 metadata。统一 location schema 针对 Markdown、DOCX、PPTX、PDF、web 定义可空字段，不适用字段留空。原格式 source snapshot 原样留存；适配器只在旁路新增规范模型。

AI 读取入口以 `Course` + 可选 point/scope 查询规范节点；旧课程无规范文档时从已有 snapshot 读取或返回旧知识点正文，不重写教学状态机。来源引用含 course/material document/version/node/source location，节点 ID 不跨版本复用。

## 7. 迁移及兼容建议

采用加表不删列的 schema 10；迁移新增独立表与版本记录，在单事务中迁移既有可用 source snapshots。无 snapshot 的历史 Markdown 课程保持可读并按需兼容，不强制重解析。每门课程迁移幂等，迁移失败回滚新表写入，不修改学习记录和旧 `parse_meta`。新增课程在原导入事务内写 snapshot 与规范节点，避免两套数据不一致。