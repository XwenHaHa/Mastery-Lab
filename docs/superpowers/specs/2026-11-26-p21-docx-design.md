# P2.1 DOCX 教材解析增量设计（已确认）

日期：2026-11-26  
状态：用户已确认；实现与验收结果另见交付报告，本文不代替运行证据。  
需求来源：`plan/P2 教材格式扩展与知识解析增强.md`。本轮严格只做 P2.1；完成后等待验收，不进入 P2.2。

## 1. 开发前已核实的项目基线（以下不是当前完成状态）

- 当前分支：`work/p17-teaching-loop`；检查时 HEAD：`5f5d94a`。
- 原有未跟踪文件：`pelican-dusk-ride.html`、本次 P2 计划；均不覆盖、不加入功能提交。
- Node.js 22.18.0、npm 10.9.3、Python 3.13.1、Git 2.42.0.windows.2 可用。
- 后端 `.venv` 和前端 `node_modules` 已存在；后端未安装 `python-docx` / `lxml`。
- 后端上传：`api/v1/courses.py::upload_material` → `services/materials.py::save_material/parse_material` → `services/course_service.py::create_draft`。
- 文件类型白名单只有 `.md/.markdown/.txt/.pdf`；前端也有独立白名单和 20 MiB 上限。
- Markdown/PDF 返回 `md_parser.py` 中的 `ParsedMaterial/ParsedChapter/ParsedSection`。这些结构主要承载文本；没有来源块、表格网格和内嵌资源描述。
- `Course` 已保存来源类型、文件名、文件路径、大小和 SHA-256；`parse_meta` 目前保存 warnings/stats。`KnowledgePoint.content` 是教学和阅读的正文。
- `Material` 已有 `source_ref` JSON 文本列，图片文件存于 `data/materials/<course_id>/`，经课程级接口访问；前端已支持受控的 `material://ID` 图片引用和 Markdown 表格。
- `material_library.save_asset` 自行提交事务，不能直接逐张用于需要整体回滚的 DOCX 导入。
- `course_service.delete_course` 已使用 `material_library.delete_course_assets` 做文件删除暂存与数据库提交的补偿，不能绕开这一机制。
- 数据库采用 `Base.metadata.create_all` + `_COLUMN_MIGRATIONS` 的轻量增量迁移，没有 Alembic。
- `prompt_assembler` 的教学和自由对话入口均调用 `teaching_prompt.build_context_block`，读取 `point.content`；不需要引入 DOCX 专用教学引擎。
- 导入预览页目前只预览并编辑课程目录，不提供源文档块预览。课程列表、详情页存在将非 PDF 都显示为 Markdown 的二选一逻辑。

## 2. 方案比较与建议

| 方案 | 收益 | 不足 | 结论 |
| --- | --- | --- | --- |
| DOCX 转纯文本/Markdown 后直接走旧解析器 | 改动最少 | 无法可靠保留合并表格、段落来源、图片位置；正文还可能受现有标题切分规则影响 | 不采用 |
| DOCX 独立结构化解析 + 旧课程文本投影 + 复用现有素材库 | 保留源结构与顺序，兼容现有教学，改动可控制 | 需要来源元数据和结构化预览；复杂 OOXML 要明确降级 | **建议采用** |
| 现在建立跨格式通用文档数据库与全部解析插件 | 长期扩展性好 | 提前进入 P2.5，影响旧格式并增加迁移和回归范围 | 延后，P2.5 单独验收 |

采用第二种：本阶段不改数据库表结构；只为新 DOCX 课程在既有 `parse_meta` 中增加版本化来源文档键，复用 `Material.source_ref`。旧课程不回填、不重新解析。未来 P2.5 再决定是否迁移到独立来源表。

## 3. 范围与非目标

### 必须实现

- `.docx` 上传、内容校验、草稿生成、预览、确认创建课程。
- 标题/章节层级、段落顺序、有序和无序列表、表格行列及合并关系、图片本地保存与位置、超链接、必要行内格式。
- 原文件不变；来源保留文件名、OOXML part、段落/表格/单元格位置。
- 从已导入知识点打开来源预览；知识点改名或重排不破坏原始来源映射。
- 图片复用受控素材 URL；教学只使用实际提取的文本、表格文本与素材描述，不宣称理解了图片内容。
- 导入失败不留下半成品课程或图片，不静默伪造解析成功。

### 不实现

- `.doc`、`.docm`、PPTX、网页抓取、OCR、PDF 深度解析。
- Word 编辑器、精确分页/版式复刻、Office/LibreOffice 自动化服务。
- 全格式通用数据库改造、教学状态机重写、云端解析。
- 不承诺恢复所有复杂 Word 对象；发现无法可靠提取的内容时必须保留原文件与位置、明确警告，不能声称全文完整解析。

## 4. 结构化来源与兼容策略

### 4.1 持久化

沿用 `Course.parse_meta`，增加可选 `source_document`：

```text
schema_version: 1
parser_version: "docx-v1"
document_id: 服务端生成的稳定标识，不使用用户路径
source_type: "docx"
source_name: 经过清理的原文件名
source_sha256: 上传原文件摘要
blocks: 按源文档顺序存放的结构块
point_sources: 知识点 ID 到来源块 ID 集合的映射
warnings: 未解析内容及定位信息
```

每个块至少包含 `id/content_type/content/hierarchy/order_index/source_location/material_refs/metadata`。表格单元格中的子块与正文块使用同一类型约定；不复制合并单元格文字来冒充独立单元格。

- `source_location`：`part`（如 `word/document.xml`）、正文块索引、段落索引，必要时加表格、行、列、run 索引和锚点。
- 所有对外段落/表格/行列定位采用 1 起始，并在 schema 文档写明。
- `hierarchy`：完整祖先标题路径及原始 level，不强行把六级标题压成二级后丢失层级。
- 表格 `content`：行列数和单元格；单元格保留行列起点、rowSpan/colSpan、有序子块。
- 段落 `content`：原文本与 runs；runs 保留文字、粗体、斜体、下划线、超链接等必要信息。
- 列表记录编号定义、级别、样式及起始/重启信息；无法确定显示编号时提示，不伪造具体编号。
- 图片块记录其所在段落/run、关系 ID、实际素材 ID、可用的替代文字；同一图片的多处引用分别保留位置。

### 4.2 兼容旧课程模型

- `ParsedMaterial` 仅增设带默认值的可选来源结果；`ParsedSection` 可增设默认空的来源块 ID 集合。现有 Markdown/PDF 调用无需提供新参数。
- DOCX 课程投影仍产生 `ParsedChapter/ParsedSection`，保留正文中的标题、表格与列表；避免为了兼容旧标题规则而再次走一次可能丢内容的纯 Markdown 解析。
- 显式 Title 样式优先作课程名称，否则使用文件名；Heading 作为章节/知识点依据。无标题时生成“全文”容器并警告；不让模型编造目录。
- 标题之间的正文、开篇内容和末尾内容都必须进入可读取的知识点正文，不只放入会截断的简介。
- 表格在源预览保留完整网格；教学正文输出能保留行列语义的文本/Markdown 表格，复杂合并场景明确描述跨行跨列关系。
- 已编辑知识点正文继续优先作为教学输入；来源快照保持只读，不反向覆盖用户修改。删除知识点时清理对应映射，手工新增知识点无原始来源。
- 原有课程详情响应保持兼容，不把完整源文档附加到每次目录查询，避免大文档拖慢课程列表/教室。

### 4.3 来源接口与显示

增加课程级只读接口：

```text
GET /api/v1/courses/{course_id}/source-document?offset=0&limit=100
GET /api/v1/courses/{course_id}/source-document?pointId={point_id}&offset=0&limit=100
```

- 使用现有响应外壳；校验知识点属于该课程；旧课程返回可区分的“无结构化来源”状态。
- 返回文档摘要、总块数、分页块、警告，不泄露绝对磁盘路径。
- 同一预览组件用于导入页和课程详情：显示标题层级、段落位置、列表、表格、图片与警告。
- 前端以结构化 Vue 元素渲染，禁止直接插入文档 HTML。外链只允许安全协议；不自动抓取外部图片和链接。
- 来源块不可用或图片已删除时展示明确缺失标识，不猜测 URL，不引用其他课程素材。

## 5. DOCX 解析与安全边界

候选解析依赖：`python-docx`，对高层 API 无法覆盖的结构使用受限 OOXML 读取。具体版本在实施时安装验证并固定；本轮未修改依赖。已尝试访问官方文档，但当前网络返回 403，不能把未核实的版本/API 行为视为已验证。

处理顺序：

1. 校验扩展名、上传大小和 ZIP 文件签名；不依赖浏览器 Content-Type。
2. 在加载文档前限制 ZIP 条目数、单条解压大小、总解压大小与异常压缩比；限制 XML 大小和解析后的块数，避免仅校验 20 MiB 压缩包大小。
3. 拒绝加密包、路径穿越、重复/异常条目和宏内容；不调用 `extractall`，不执行宏/嵌入对象。
4. XML 解析禁止 DTD/外部实体/外部网络访问；遇到外部关系只记录允许展示的链接，不访问 HTTP、file 或本地资源。
5. 按正文 XML 子节点顺序遍历段落和表格，再按段落内顺序提取文本、超链接、图片；不采用“先 paragraphs 再 tables”的拼接方式。
6. 图片落盘使用服务端文件名和课程限定目录，复用现有签名/MIME/大小校验；PNG/JPEG/GIF/WebP 可按既有素材能力展示。
7. SVG/EMF/WMF、图表、SmartArt、OLE、未支持公式等不能伪装成已解析图片。保留原文件内关系和位置，给出逐项警告；只有这些对象而无可用正文时拒绝生成虚假课程。
8. 对文本框、页眉页脚、脚注尾注、修订、域等正文以外/特殊结构，提取有明确语义的可见内容，或逐项标记限制。正文中的内容不因 API 忽略某个节点而静默丢弃。
9. 为浮动图片记录 XML 锚点/段落位置；不把锚点顺序宣称为精确页面视觉顺序。

## 6. 导入与清理事务

- 文件校验和解析先完成，图片内容暂不成为公开课程素材。
- 创建课程、章节、知识点时用 `flush` 获取 ID；新增素材服务的事务内写入入口，不逐张 `commit`。
- 将已校验图片写入本课程目录，填入 `Material.source_ref`，更新正文中的 `material://ID` 和来源映射，然后由课程导入统一提交。
- 发生解析、图片写入或数据库提交错误：数据库 rollback，清理本次生成且确认归属的文件。不可删除其他导入或已有课程文件。
- 课程正常删除继续走现有 `delete_course_assets`，覆盖新 DOCX 原文件与其素材；不另外发明第二套删除路径。
- 普通 I/O/DB 异常的补偿可测试；进程崩溃时跨文件系统/SQLite 不能声称完全原子。将残留文件风险写入交付报告，不在 P2.1 引入后台任务系统。

## 7. 拟新增和修改的文件

### 新增

| 文件 | 职责 |
| --- | --- |
| `apps/api/app/services/docx_parser.py` | DOCX 包验证、按顺序提取和明确错误/警告 |
| `apps/api/app/schemas/source_document.py` | 版本化来源文档、块和分页响应模型 |
| `apps/api/app/services/source_document.py` | 来源快照读取、知识点映射、课程投影与安全分页 |
| `apps/web/src/components/SourceDocumentPreview.vue` | DOCX 结构化来源预览，复用素材显示边界 |
| `apps/web/src/utils/sourceTypes.ts` | 统一 Markdown/PDF/DOCX 显示名和徽标 |
| `apps/api/tests/test_docx_parser.py` | 解析顺序、标题、列表、表格、图片、链接和异常测试 |
| `apps/api/tests/test_docx_import.py` | 上传/草稿/确认/来源/删除/回滚及教学上下文测试 |
| `docs/qa/fixtures/docx/` | 至少 3 份代表性资料、生成脚本和人工核对说明 |
| `docs/qa/p21_docx_ui.py` | 隔离服务及浏览器真实导入验证 |
| `docs/P21_DELIVERY_REPORT.md` | 功能实况、依赖版本、数据兼容、证据和限制 |

### 修改

- `apps/api/requirements.txt`：固定已验证的运行依赖，继续使用 ASCII 注释。
- `apps/api/app/core/config.py`、`apps/api/.env.example`：DOCX 资源限制。
- `apps/api/app/services/materials.py`：增加 `.docx` 分发和失败清理，保持旧格式行为。
- `apps/api/app/services/md_parser.py`：仅给解析结果增加可选来源字段，不重写 Markdown 算法。
- `apps/api/app/services/course_service.py`：新增来源结果持久化、事务内素材关联；适配知识点删除映射。
- `apps/api/app/services/material_library.py`：可参与外层事务的素材写入与 source_ref；保留现有上传接口行为。
- `apps/api/app/api/v1/courses.py`：DOCX 上传说明和来源预览端点，阻塞解析不长期占用异步事件循环。
- `apps/api/app/services/teaching_prompt.py`：通过统一来源服务补充已解析来源说明，明确图片仅有引用/描述；无来源旧课程保持原逻辑。
- `apps/web/src/api/types.ts`、`apps/web/src/api/index.ts`：DOCX 来源类型和来源查询接口。
- `apps/web/src/views/CourseImportView.vue`：上传白名单、文案、来源预览、失败提示。
- `apps/web/src/views/CourseDetailView.vue`：DOCX 类型显示和知识点来源入口。
- `apps/web/src/views/CoursesView.vue`：修正非 PDF 一律显示 Markdown 的逻辑。
- `README.md`、`docs/ARCHITECTURE.md`、`docs/DATABASE.md`、`docs/DEVELOPMENT_PLAN.md`：完成后按实际实现更新。

预计不修改 `db/models.py`、`db/__init__.py`，不新增表或 ALTER 语句。如果实施中证实必须改变持久化方案，先解释原因并确认，不临时扩大范围。

## 8. 测试资料与验收矩阵

| 资料 | 内容 | 核对重点 |
| --- | --- | --- |
| `01-basic.docx` | 中文/英文/特殊字符、Title、多级 Heading、普通段落、粗斜体、外部及内部超链接 | 正确标题层级、段落/run 原始顺序、链接不触发访问、正文无丢失 |
| `02-lists-tables-images.docx` | 有序/无序/嵌套列表、普通及合并表格、单元格段落、图片夹在两段文字间、多处复用图片 | 列表级别、表格行列/跨格、图片落盘和逐处位置、来源映射 |
| `03-layout-boundaries.docx` | 无常规标题、浮动图片、特殊样式、页眉脚、文本框及不支持对象 | 顺序定义诚实、未解析内容有位置和警告，不假装精确分页或视觉还原 |

异常资料由测试构造到临时目录：0 字节、空正文、伪装扩展名、损坏 ZIP/XML、缺少正文、加密或宏内容、ZIP 路径穿越/压缩炸弹/重复条目、外部实体/外部图片、超过大小/块数上限、非法链接与恶意 HTML。

流程测试：上传 → 草稿 → 查询块 → 查看图片 → 知识点引用 → 确认课程 → 教学上下文 → 改名/重排/正文编辑 → 删除课程。追加 DB commit 失败、磁盘写入失败的回滚验证和跨课程素材访问拒绝测试。

回归：现有全部 pytest、Markdown/PDF 基础解析、扫描 PDF 明确拒绝、P1.7 素材安全与教学循环、前端 typecheck/build。

浏览器：独立端口、独立数据目录和 SQLite；真实选择三份文件并截图，检查表格/图片/来源/错误提示以及控制台错误。不得使用正式课程或读取用户密钥。真实 AI 调用不是 DOCX 确定性解析的前提；没有授权模型配置时只验证实际组装的教材上下文，并明确不报告“真实模型通过”。

## 9. 实施顺序与验收关卡

- [x] 阅读现有代码和需求，确认只做 P2.1。
- [x] 使用独立测试数据跑基线测试、前端构建、旧解析回归。
- [x] 编写此增量设计和文件变更清单。
- [x] 用户确认此设计。
- [x] 编写细分实施计划，安装并锁定候选依赖，确认 API 实际行为。
- [x] 先写失败测试，再实现文档结构和安全解析；每批测试通过才接下一模块。
- [x] 先写导入/素材/来源失败测试，再实现事务接入与统一教学读取。
- [x] 前端接入和浏览器验收，保留截图与机器可读结果。
- [x] 完整回归、文档同步、整理独立 P2.1 改动；未经请求不自动 Git commit，不带入用户未跟踪文件。
- [x] 输出 P2.1 交付报告，等待验收；不进入 P2.2。

## 10. 当前证据与未完成事项

前置检查历史证据见 `docs/TEST_REPORT_P2.1_PREFLIGHT.md`；实现状态、最终回归、浏览器结果和未完成边界以 `docs/P21_DELIVERY_REPORT.md` 为准。不能将本设计或历史基线当作功能验收结果。
