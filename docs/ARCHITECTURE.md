# Mastery Lab 架构（P0 至 P2.2 实际实现）

本文档描述**已经写进代码**的结构，不写理想化设计。未实现的部分统一在文末列出并说明原因。

## 1. 总体形态

```
浏览器 (127.0.0.1:5173)
   │  Vue 3 SPA  ── /api/* 由 Vite dev server 代理 ──┐
   │                                                ▼
   │                                     FastAPI (127.0.0.1:8000)
   │                                       ├── /api/v1/*
   │                                       ├── /docs (Swagger)
   │                                       └── SQLite  data/mastery_lab.db
   └─────────────────────────────────────────────────────────────
                                    启动/停止：scripts/*.ps1
```

- 单机两进程：前端（Vite dev server）、后端（Uvicorn）。
- 开发期跨域通过 Vite `server.proxy` 规避；后端同时配置了 CORS 白名单（`http://localhost:5173`、`http://127.0.0.1:5173`）。
- 生产构建（`pnpm build`）产物在 `apps/web/dist`，P0 尚未提供「由后端托管静态资源」的单进程模式。

## 2. 后端分层

| 层 | 位置 | 职责 | 不做什么 |
| --- | --- | --- | --- |
| 应用装配 | `app/main.py` | FastAPI 实例、CORS、统一异常处理、访问日志、lifespan 初始化 | 不写业务流程 |
| 路由 | `app/api/v1/{health,models,courses}.py` | 参数接收、依赖注入、响应包装 | 不碰数据库细节、不写业务规则 |
| 依赖 | `app/api/deps.py` | 每请求一个 SQLAlchemy Session | — |
| 服务 | `app/services/` | 业务规则：名称唯一、默认唯一、密钥加解密、调用上游、课程/章节/知识点增删改与排序、学习状态与归属校验 | 不构造 HTTP 响应 |
| 学习规则 | `app/services/learning.py` | 四态状态、历史别名归一、进度权重与公式（唯一事实来源） | 不访问数据库、不关心 HTTP |
| 教材处理 | `app/services/{materials,md_parser,pdf_parser,docx_package,docx_parser,pptx_package,pptx_parser,source_document}.py` | 文件落盘与校验、Markdown/PDF/DOCX/PPTX 解析成章节→知识点；DOCX/PPTX 保留结构与来源快照 | 不写数据库、不返回 HTTP |
| Schema | `app/schemas/` | 请求/响应模型与字段校验，对外 camelCase | 不访问数据库 |
| ORM | `app/db/models.py` | 表结构 | 不含业务逻辑 |
| 基础设施 | `app/core/` | 配置、统一响应/异常、密钥加密 | — |

### 统一响应

普通 `/api/v1` 接口（含流开始前的错误）返回同一外壳；P1.3 生成接口成功后使用 SSE：

```json
{ "code": 0, "message": "ok", "data": { } }
```

- `code = 0` 表示成功；非 0 时 `message` 可直接展示给用户。
- 错误码：`1001` 不存在（HTTP 404）、`1002` 冲突（409）、`1003` 参数校验（422）、`1004` 上游异常（502）、`1500` 未预期异常（500）。
- 通过 `app.exception_handler` 统一拦截 `AppError`、`RequestValidationError`、`HTTPException`、`Exception`，
  因此前端只需要处理一种响应形态。

### 字段命名

Python 内部 snake_case，API 外层使用 camelCase；版本化来源块保留 snake_case（见 P2.1 节）：`app/schemas/base.py` 提供
`CamelModel` / `CamelOutModel`（`alias_generator=to_camel`、`populate_by_name=True`、输出模型带 `from_attributes=True`）。
`/api/v1/health` 手写 dict，也直接使用 camelCase，保持全局一致。

## 3. 密钥存储

```
用户输入 API Key
   ↓  services/model_registry.create_config
core/security.encrypt_secret
   ├─ Windows：CryptProtectData（DPAPI，当前用户作用域）→ "dpapi:v1:<base64>"
   └─ 非 Windows：Fernet + data/secrets/master.key  → "fernet:v1:<token>"
   ↓
model_configs.api_key_cipher（仅密文）
model_configs.api_key_hint  = "****"（新写入；读取旧记录时也不展示尾码）
```

- 解密只发生在后端：调用上游、以及「用已保存配置测试」时。
- Windows DPAPI 加密失败拒绝保存。更换 Base URL 必须重填密钥；仅按已保存参数发出的测试才更新该行的状态。
- 密文带方案前缀，迁移或换机后可识别并给出可读错误，而不是静默损坏。
- 访问日志只记录 `方法 路径 状态码 耗时`，不记录请求体。

## 4. 前端结构

| 部分 | 位置 | 说明 |
| --- | --- | --- |
| 入口 | `src/main.ts` | Pinia、Router、Element Plus（中文包）、主题初始化 |
| 布局 | `src/layouts/AppShell.vue` | 左侧导航 + 顶栏 + 内容区；每 30 秒轮询健康检查 |
| 路由 | `src/router/index.ts` | `/`、`/courses`、`/courses/import`、`/courses/:id`、`/models`、`/settings`、404；视图懒加载，`afterEach` 设置 document.title |
| 状态 | `src/stores/*` | `theme`（深浅色持久化）、`system`（健康状态）、`models`（配置列表与 CRUD）、`courses`（课程列表 + 搜索词 + 排序 + 状态合计） |
| 网络 | `src/api/client.ts`・`src/api/index.ts` | `fetch` 封装，解析统一外壳，失败抛 `ApiError`；`courseLibraryApi`（课程内路径）与 `courseApi`（导入流程的扁平路径）分开 |
| 工具 | `src/utils/{learning,markdown}.ts` | 状态文案/时间格式化；自研安全 Markdown 渲染器（先转义再组装标签，不支持裸 HTML） |
| 样式 | `src/styles/theme.css`・`base.css` | CSS 变量设计令牌；`html.dark` / `html[data-theme=light]` 两套值；状态徽标与 `.md-body` 正文样式 |
| 页面 | `src/views/*` | 概览 / 课程中心 / 导入 / 课程详情 / 模型配置 / 设置 / 404 |

### 视觉约定

- 中性深色底（`#0d1117` 系）+ 单一强调色（`#4c8dff`），不使用渐变与装饰性阴影。
- 信息用分隔线与留白组织，而不是大量卡片；表格与表单密度按桌面端习惯。
- 字体栈为系统字体，等宽内容用 Cascadia/Consolas，避免引入外部字体请求。

## 5. 启动与进程管理

`scripts/` 五个脚本的分工：

| 脚本 | 行为 | 失败时的表现 |
| --- | --- | --- |
| `check-env.ps1` | 检查 Node/pnpm/Python/Git、venv、node_modules、端口、数据目录 | 缺组件时列出问题并 `exit 1` |
| `start-api.ps1` | 建 venv → 按 requirements hash 安装依赖 → 检查 8000 → 后台启动 uvicorn → 轮询健康检查（≤60s） | 打印 `api.err.log` / `api.log` 尾部，清理 PID 文件后 `exit 1` |
| `start-web.ps1` | 缺 node_modules 时安装 → 检查 5173 → 用 node 直接跑 `vite.js --strictPort` → 轮询页面 | 同上，打印 web 日志尾部 |
| `dev.ps1` | check-env → start-api → start-web，任一失败即中止 | 后端失败则不启动前端；前端失败提示保留后端并给停止命令 |
| `stop.ps1` | 按当前数据目录的 PID 和进程创建时间核验，再用 `taskkill /T /F` 停止进程树 | 身份不符拒绝停止；不按端口或进程名猜测 |

实现细节与踩坑记录：

- uvicorn 在 Windows 上会派生子进程，只杀父进程会留下占着 8000 的子进程，因此 `stop.ps1` 使用 `taskkill /T`。
- 前端不用 `pnpm run dev` 包一层，而用 `node node_modules/vite/bin/vite.js` 启动，避免 `.cmd` shim 与含空格路径的引号问题。
- 所有脚本保存为 **UTF-8 with BOM**，否则 Windows PowerShell 5.1 会把中文按 GBK 解码成乱码；不使用
  `[Console]::OutputEncoding = UTF8`，避免 GBK 控制台下输出乱码。

## 6. 配置管理

- `app/core/config.py` 基于 `pydantic-settings`，环境变量前缀 `MASTERY_LAB_`，读取 `apps/api/.env`（示例见 `.env.example`）。
- 主要项：`host`、`port`、`log_level`、`data_dir`（默认 `<repo>/data`）、`database_url`、`cors_origins`、`llm_timeout_seconds`。
- **不提供**「API Key 写进 .env」的路径：密钥只能经界面写入并经 DPAPI 加密，避免第二份明文副本。

## 7. 未实现与原因

| 能力 | 状态 | 原因 |
| --- | --- | --- |
| 教材导入 / 解析 | **已实现（P1.1 + P2.1 + P2.2）** | Markdown 标题解析、文本层 PDF、DOCX 结构与来源解析；扫描 PDF 仍明确拒绝、不做 OCR |
| 课程管理与学习状态 | **已实现（P1.2）** | 课程/章节/知识点的增删改序、四态学习状态与加权进度，见本文第 9 节 |
| 教学对话与流式输出 | 已实现（P1.3） | 教材上下文、主动讲解、POST SSE、停止与历史恢复；完整状态机属于 P1.4 |
| 掌握度（mastery_level） | **已实现（P1.6-F）** | 0–5 级只由教学证据推导；单轮独立通过最高 4 级，跨轮/跨会话两次独立通过并巩固才到 5 级，见 `docs/P16_GENERAL_TEACHING_DESIGN.md` |
| 课程素材（图片/音频/视频） | **已实现（P1.6-G）** | `materials` 表 + `data/materials` 存储 + 安全读取接口；Markdown/活动只能通过 `material://ID` 引用 |
| 代码执行沙箱 | 仅占位目录 | Windows 上安全执行用户代码需要进程隔离、超时强杀、资源限制与网络/文件白名单，风险高，需独立设计（P2） |
| Monaco 编辑器 | 未实现 | P2；P1.2 的正文编辑用普通多行文本框 + Markdown 预览 |
| 数据库迁移 | 未引入 Alembic | P1.2 是「只加列 + 状态归一」，靠 `_ensure_columns()` 幂等迁移；需要改已有列时再引入 |
| 认证 | 无 | 服务只监听 127.0.0.1，单用户本地场景；对外分发前需重新评估 |
| 自动化测试 | 标准库测试及脚本 | unittest、Node test、Playwright；实际结果见各阶段测试报告 |
| 前端按需引入 Element Plus | 全量引入 | 当前 `index-*.js` 约 1.09 MB（gzip 359 KB），本地应用可接受；后续可加 `unplugin-vue-components` 拆包 |
| 单进程部署（后端托管前端产物） | 未实现 | 用两个进程，安装包形态留到后续阶段 |

## 8. 教材导入管线（P1.1 起，P2.1 增量扩展）

### 8.1 请求路径

```
浏览器（拖拽/选择文件，XHR 上传进度）
   └─ POST /api/v1/courses/upload (multipart)
        ├─ services/materials.save_material()
        │    ├─ 扩展名白名单（.md/.markdown/.txt/.pdf/.docx/.pptx）
        │    ├─ 流式写入 + 20 MB 上限 + sha256 + 空文件拦截
        │    ├─ PDF 校验 %PDF 魔数；文本校验 UTF-8 / GB18030
        │    └─ 落盘 data/courses/<uuid12>/source.<扩展名>（原名仅用于展示）
        ├─ services/materials.parse_material()
        │    ├─ Markdown → md_parser.parse_markdown()
        │    ├─ PDF → pdf_parser.parse_pdf()（无文本层抛 PdfNoTextError → HTTP 422）
        │    ├─ DOCX → docx_package 校验 + docx_parser.parse_docx()（安全/解析错误 → HTTP 422）
        └─ PPTX → pptx_package 校验 + pptx_parser.parse_pptx()（OOXML/资源预算校验）
        └─ services/course_service.create_draft()
             └─ 单事务写入课程/章节/知识点（draft），以及 DOCX/PPTX 图片素材、来源快照与逐页映射
```

### 8.2 草稿 → 正式课程

| 阶段 | status | 出现位置 | 用户动作 |
| --- | --- | --- | --- |
| 解析完成 | `draft` | 仅导入预览页（`GET /courses/{id}` 可读） | 改名 / 增删 / 调序 |
| 确认创建 | `active` | 课程中心列表 | 开始学习（P1.2）或删除 |
| 取消导入 | — | 不出现 | `DELETE /courses/{id}`：删行 + 删教材文件 |

「AI 生成的学习路线只是建议」这条产品约束，落在实现上就是：解析结果永远是 `draft`，
必须显式 `POST /courses/{id}/confirm` 才会进入课程中心。

### 8.3 解析规则（确定性，无模型依赖）

| 输入 | 规则 | 兜底 |
| --- | --- | --- |
| Markdown | 第一个 `#` 作课程名；`##` 作章节；`###`–`######` 作知识点，归属最近的上层章节；代码围栏保留语言标识并计数 | 没有标题 → 单章节「全文」并在 warnings 里说明 |
| PDF | 抽取文本层；`第X章` / `1.2 标题` / 全大写短行 视为标题（章节或知识点）；无标题时按页组织 | 无可提取文本（扫描件）→ 422 明确报错，不返回结构 |
| 代码块 | Markdown 用围栏语言；PDF 用「4 空格缩进」启发式，语言记为 `text` | 识别不到就不计，不猜语言 |

### 8.4 安全约束

- 文件名只取 `basename`，过滤控制字符、限长 120；真实目录由服务端生成，与用户输入无关。
- 所有读写都经过 `_within_courses()` 校验，`../` 穿越直接拒绝（有对应冒烟断言）。
- 超限/空文件/错误类型/假 PDF/损坏文本都在落盘前后被拦截，失败时清理临时目录。
- 教材内容不进前端构建产物，也不发给任何外部服务。

### 8.5 前端页面

| 路由 | 视图 | 要点 |
| --- | --- | --- |
| `/courses` | `CoursesView` | 课程行：图标/类型徽标、名称、简介、教材元信息、进度条、最近学习、继续学习/编辑/删除（P1.2 增强，见第 9.4 节） |
| `/courses/import` | `CourseImportView` | 两步：拖拽上传（进度）→ 结构预览（改名/增删/上下移/确认或取消） |
| `/courses/:id` | `CourseDetailView` | P1.2 重写：进度概览 + 左目录管理 + 右阅读面板，见第 9 节 |

## 9. P1.2 课程管理与学习状态

### 9.1 两类 API 路径

| 用途 | 路径形状 | 归属校验 | 谁在用 |
| --- | --- | --- | --- |
| 课程内路径 | `/courses/{courseId}/chapters/{chapterId}`、`/courses/{courseId}/knowledge-points/{pointId}` | 有：`_get_chapter` / `_get_point` 校验父级，不匹配返回 404 | P1.2 课程中心与课程详情 |
| 扁平路径 | `/chapters/{chapterId}`、`/knowledge-points/{pointId}` | 无（路径里没有课程 ID，因此没有跨课程歧义） | P1.1 导入预览页 |

两类路径调用同一批服务函数，前端按场景选择。归属校验的意义：详情页切换课程后，
过期的 `chapterId` 不会误改到另一门课的数据（回归脚本里有对应的 3 条负向断言）。

排序接口一律「全量 ID 排列」语义：

```
PATCH /courses/{id}/chapters/reorder            {"ids": [12, 9, 14]}
PATCH /courses/{id}/chapters/{cid}/knowledge-points/reorder   {"ids": [31, 30]}
```

服务层校验「无重复 + 集合相等」，不相等返回 422 并提示刷新，避免客户端拿旧列表覆盖出脏顺序。

### 9.2 数据契约（响应形状）

| 接口 | 返回 | 为什么不这样那样 |
| --- | --- | --- |
| `GET /courses/{id}` | `CourseDetail`：章节 + 知识点摘要（`contentLength`，不含正文） | 目录一次拉全，但不把几十万字正文塞进列表；避免每次状态切换都重传全文 |
| `GET /knowledge-points/{pid}` | `KnowledgePointDetail`：正文 + 前后邻居 + 所属章节/课程 | 阅读面板点开才拉正文，支持「上一个/下一个」 |
| `PATCH .../status`、章节/知识点增删改 | `CourseDetail` | 一次写入即拿回最新目录与统计，前端不需要二次拼装 |
| `GET /courses/{id}/progress` | 整体进度 + 分章节进度 + 最近学习的 6 条 | 课程详情的进度条与「最近学习」来自同一接口，口径一致 |

时间字段统一以 UTC 输出（`...Z`）。SQLite 里存的是 naive UTC，服务层用 `_utc()` 补时区标记，
否则浏览器会把 UTC 当本地时间解析，东八区「最近学习」会凭空差 8 小时（P1.2 实际修掉的缺陷）。

### 9.3 进度规则

唯一实现是 `app/services/learning.py`：四态权重 `0 / 0.4 / 0.7 / 1`，
`进度 = round(Σ 权重 / 总数 × 100)`，总数为 0 时为 0。课程、章节、测试脚本都引用这一份，
前端 `utils/learning.ts` 只做文案与展示，不重复计算。

历史状态值（P1.1 的 `learning` / `mastered`）在写入时归一、在启动迁移时批量归一，
读库时还有 `safe_status()` 兜底（未知值按 `not_started` 处理），避免一条脏数据让整页 500。

### 9.4 前端页面

| 路由 | 视图 | 关键交互 |
| --- | --- | --- |
| `/courses` | `CoursesView` | 搜索（300ms 防抖）、三种排序、行内「继续学习 / 编辑 / 删除」；编辑弹窗含图标选择与原始教材信息；空状态给出导入入口 |
| `/courses/:id` | `CourseDetailView` | 头部信息 + 编辑/删除；进度概览（进度条 + 四态计数 + 最近学习）；左目录（章节折叠、章节与知识点的改名/上下移/增删）；右阅读面板（Markdown 正文、四态状态开关、上下翻页） |

布局是「左目录 + 右阅读」两栏（`grid-template-columns: 360px 1fr`），1200px 以下自动叠成单列。
目录里的操作按钮平时半透明，hover 行时变实——避免几十个图标把目录挤满，同时保持键盘和自动化点击可达
（只调 `opacity`，不设 `pointer-events: none`）。

### 9.5 Markdown 渲染

`src/utils/markdown.ts` 是自研渲染器，约 200 行，策略是**先做 HTML 转义、再逐行组装标签**：

- 支持：标题、段落、代码围栏（保留语言标识）、行内代码、粗体/斜体/删除线、有序/无序列表（一层嵌套）、引用、分隔线、表格、链接；
- P1.3 补充 KaTeX 行内/块级公式与轻量代码高亮；不支持裸 HTML、图片、脚注、Mermaid，按文本/代码展示；
- 链接只放行 `http(s)` / `mailto` / 站内相对路径 / 锚点，`javascript:` 之类降级成纯文本。

不引 marked + DOMPurify 的原因：当前需求只需要展示教材里的常见语法，自己 200 行就能覆盖，
而两个第三方依赖会带来额外的升级与 XSS 面；代价是渲染能力受限（已在上面写清）。

### 9.6 本阶段的取舍

- 学习状态只有四态，**没有**「掌握度」与自动评估：掌握度需要证据链，属 P1.4/P2。

## 10. P1.3 教学链路

`ClassroomView → POST /classroom/sessions → /start 或 /messages → teaching_prompt → llm_client → 用户配置的 /chat/completions`。

- `services/classroom_service.py` 校验 active 课程、知识点归属与模型。`learning_sessions` 唯一约束保护课程/知识点；模型删除后外键置空并回退默认。
- `api/v1/classroom.py` 在流开始前检查密钥、构造上下文，用户消息/重生成替换/助手占位在同一个事务提交；模型不存在或无法解密不会损失上一回答。
- `stream_registry.py` 的每会话锁仅适用于单 worker。停止 Event 和上游读取并发等待，停止时取消等待并关闭 HTTP 流，而非等到下一个 token 才停止。
- SSE：`meta` 标识消息、`delta` 传文本、`done` 带已保存消息、`error` 带安全错误。正文约每 1.2 秒检查点保存，终态再次提交；进程崩溃最多可能损失最后一个检查点内的增量。
- 教学 prompt 独立分层，保留首次 AI 主动讲解以支持“解释刚才代码”。字符预算不是精确 token 计数，超大消息截断不修改原记录。
- 首个正文增量最多等待 60 秒（配置读超时更小时取更小值），后续读超时默认 180 秒，整轮默认 240 秒；回答默认最大 4096 tokens。配置见 `.env.example`。
- 上游 HTTP/SSE 错误不回显原文；输出跨 chunk 检查当前密钥并隐藏；日志不打印请求体、提示词或密钥，关闭 httpx INFO URL 日志。
- 前端请求以 AbortController 与会话序号隔离，旧请求回调/finally 不修改新知识点。生成中刷新时只轮询数据库已收到的检查点，不伪造模型增量。
- 教室复用独立全屏路由 `/courses/:id/classroom`，模型选择使用现有模型 API，无前端持久化密钥。
- 本地单用户数据目录隔离，不提供多账号/多租户隔离。默认仅 loopback；不得把服务直接暴露到公网。公开分发前仍需本机鉴权和来源校验。

接口契约见 `API_CLASSROOM.md`；测试与限制见 `TEST_REPORT_P1.3.md`。
- 没有拖拽排序：上下移按钮 + 全量 ID 提交已经满足「调整顺序并持久化」，拖拽留到有实际反馈需求时再做。
- 章节/知识点编辑用弹窗而不是就地编辑：P1.1 的就地编辑在 blur 时触发保存，容易吞掉紧接着的点击（当时的已知问题），
  详情页改用显式弹窗 + 显式保存，交互更可预期。

## 11. P1.4 教学状态机（实现摘要）

- `services/teaching_state.py` 维护 `teaching_progress`（当前阶段、阶段状态、修订号、问题、尝试/提示次数、
  掌握状态、验证结果）；`teaching_operations` 记录每次模型调用与幂等 `request_id`；`teaching_events` 记录阶段迁移；
  `teaching_evaluations` 保存每次结构化评价。
- 阶段：TEACH → DEMO → CHECK → PAIR（两个小步）→ VERIFY → NEXT；CHECK 错误回 TEACH，VERIFY 失败回 PAIR。
- 模型必须返回结构化 JSON；后端校验阶段、评价枚举与可引用证据，泛化回答「我懂了」会被降级为 `UNCLEAR`。
- 一次最多一个待答问题：`stage_status=WAITING_USER` 时只允许 `ANSWER`；问题由后端保存，前端不能自造。
- 停止、失败、进程重启会归一化 `ACTIVE` 状态并展示安全错误；评价与阶段推进在同一事务提交，失败不留下“已完成”评价。
- P1.5 在此基础上增加活动、掌握历史、错题与断点，不复制教学状态。

## 12. P1.5 学习档案链路

```
ClassroomView
  ├─ POST /learning/activities/start ─┐
  ├─ 每 30s heartbeat（可见 + 5min 内有操作）
  ├─ GET/PUT /learning/sessions/:id/breakpoint（草稿 + clientSeq）
  └─ finish / pagehide keepalive
        │
        ▼
services/learning_record.py  学习活动、有效时长、空闲关闭
services/breakpoints.py      教学状态同步 + 草稿冲突控制
services/mastery.py          6 态掌握推导 + mastery_history
services/mistakes.py         真实错误归并 + 每次发生明细
services/archive.py          总览、课程进度、历史、报告
        │
        ▼
SQLite: learning_activities / learning_breakpoints / mastery_history /
        mistake_records / mistake_occurrences / learning_events
```

### 12.1 状态来源与职责边界

- **教学事实**仍以 `teaching_progress` / `teaching_events` / `teaching_evaluations` 为准；
- `learning_record` 只汇总时长与活动快照，不判断教学对错；
- `mastery` 只读取教学阶段与评价结果，状态变化写历史；AI 文本不能直接写掌握状态；
- `mistakes` 只在 CHECK/PAIR 错误与 VERIFY 失败时写入，按 `dedupe_key` 归并；
- `breakpoints` 的阶段/问题/尝试由后端同步，前端只写草稿与输入模式，并用 `client_seq` 防止旧请求覆盖新数据；
- `archive` 只读聚合，不修改学习事实。

### 12.2 前端

- 教室进入即开始活动；每 30 秒心跳，页面隐藏立即上报，空闲 5 分钟停止累计；
- 草稿 900ms 防抖保存；阶段变化后立即保存；`pagehide` / `beforeunload` 用 keepalive 再保存一次；
- 恢复顺序：打开会话 → 并行读取教学状态/断点/开始活动 → 渲染历史消息 → 恢复阶段与草稿 → 仅在 `PENDING` 时自动开始下一阶段；
- 恢复提示区分「阶段恢复」「问题仍在等待回答」「未提交草稿已恢复」；不重复提问、不重复验证；
- `/learning` 学习档案页与 `/learning/mistakes` 错题页沿用深色主题，数据来自上述接口；概览页增加「继续学习」入口。

### 12.3 并发与一致性

- `learning_activities` 使用部分唯一索引保证同会话最多一条 `active`；
- 断点首次创建使用 SQLite savepoint 处理「教学状态与断点同时初始化」的并发；
- 活动时长只接受心跳增量，服务端同时按心跳间隔和 120 秒上限裁剪；
- 后端启动时关闭空闲活动，避免重启后把离线时间计入；
- 删除课程级联清理活动、错题与断点；掌握历史保留到知识点维度。

完整数据口径见 `docs/LEARNING_RECORDS.md`，接口见 `docs/P15_DELIVERY_REPORT.md`。

## P1.7 闭环架构增量（2026-11-23）

`prompt_assembler` 依据学科、阶段、已有任务、表现与课程素材描述构造请求；`teaching_protocol` 解析模型输出；`activity_protocol` 负责唯一协议、有限规范化、校验、公开投影和确定性评价；`activities` 负责归属绑定与活动落库；`teaching_state` 决定状态转换并提交事务。模型没有状态写权限。

- v2 任务严格要求 activity；v1 五字段适配继续保留。活动保存失败、评分保存失败会使操作失败，不再吞异常后推进阶段。
- 新进度默认 `MASTERY_LAB_TEACHING_PIPELINE_VERSION=2`。既有行 pipeline_version 不迁移。v2 CONTINUE 进入任务阶段后若首次生成失败，依据同次操作的 STAGE_CHANGED 事件恢复原阶段；保留失败审计和旧对话。
- 确定性活动用服务端标准答案，不发额外评分模型请求；开放任务由模型按 rubric 返回 TeachingJudgment，再由状态机约束结论。
- Vue `ActivityRenderer` 是输入适配层，统一发 ANSWER；支持矩阵、输入编码、公开结果与历史接口见 `P17_ACTIVITIES.md`。讲解阶段仍主要是 Markdown 消息。
- 课程素材地址由后端生成且带 course_id，前端再校验格式和归属。模型只收到文件名/说明，并没有获取原始图像、音频或视频。
- 删除采用暂存文件 + 数据库提交 + 清理；普通失败可回滚，但不能保证断电/杀进程时跨 SQLite 和文件系统原子性。素材最高 ID 保存于既有 app_settings，防止删后历史引用串到新文件。
- 统一学习档案与掌握历史复用 P1.5/P1.6，未添加按学科分叉的状态机，也未添加 Runner/Monaco/终端。

## P2.1 DOCX 来源解析（2026-11-26）

本轮是教材格式扩展，不是代码执行沙箱。P2 阶段编号以 `plan/P2 教材格式扩展与知识解析增强.md` 为准；前文旧路线图中编辑器/沙箱属于后续独立工作，未因本次导入扩展实现。

### 请求与数据流

`.docx` 上传 → 原文件按服务端 UUID 保存 → 工作线程执行包校验/OOXML 有序解析 → 生成统一 ParsedMaterial → 课程/章节/知识点 flush → 内嵌图片通过现有 Material 白名单存储并分配 ID → 替换 `material://ID`、保存来源快照及知识点映射 → 一次数据库提交。

- `docx_package.py`：ZIP 不做 extractall；校验路径、内部关系与文档类型，限制压缩比/解压字节/条目数；禁用 DTD、实体和网络解析；增量计数 XML 节点。
- `docx_parser.py`：按 OOXML 顺序提取段落/表格；继承段落/字符样式；保留标题路径、列表定义、表格合并位置、行内图与超链接。依赖 python-docx 的 OOXML 命名支持与 lxml 安全解析器；不运行 Office。
- `source_document.py`：转换为现有知识点文本，并提供来源查询和教学来源注释。表格教学文本使用行/列/跨度标注逐格展开，保留代码中的 `|`、下划线和换行；来源预览才渲染真实表格网格。图片使用已验证的本课程素材引用；不做视觉识别。
- 课程导入不调用会逐张 commit 的上传入口；素材 bytes helper 参与外部事务。普通文件/数据库失败会回滚记录并清理本次创建的文件。**文件系统与 SQLite 不是跨系统原子事务，进程被强杀/断电时仍可能留有孤立文件**。
- 统一 `teaching_prompt.build_context_block` 使用用户当前知识点正文，加来源位置/未完整解析提示。没有 DOCX 专用教学引擎，没有将来源快照覆盖用户编辑。无来源映射的手工知识点不附加教材来源。
- 删除点/章节先用数据库 no-op UPDATE 取得 SQLite 写锁，再刷新 `parse_meta` 后移除映射，避免旧 Session JSON 覆盖已提交的清理；映射修改与实体删除在同一事务，不使用进程内锁代替数据库并发控制。

### 来源接口与安全渲染

`GET /api/v1/courses/{course_id}/source-document?pointId=...&offset=0&limit=100`，limit 1..200；跨课程知识点返回 404，旧课程返回 `available=false`。

外层使用 camelCase；嵌套来源块保持版本化 snake_case。预览采用 Vue 文本/元素节点，不注入 DOCX HTML。图片必须通过课程素材详情接口解析并校验服务端课程级 URL；外部图片不请求；链接只允许 HTTP(S)/mailto。

### 边界

不还原 Word 分页、浮动坐标、复杂排版；不做 OCR。页眉/页脚/脚注/批注不计入正文；复杂编号提供保留定义和警告；公式仅保留可见文本；复杂图表/SmartArt/对象明确标注不完整。扫描图只保存图片，不声称提取了图片内的文字。

配置默认值：20 MiB 教材、2048 ZIP 条目、80 MiB 总解压、20 MiB 单条目、200 倍压缩比、250000 XML 节点、32 MiB 来源结构展开预算、20000 内容块/表格总展开格数、32 层结构嵌套（列表预览最多九级）；超限拒绝，不静默截断。


## P2.2 PPTX 解析管线（2026-11-30）

`.pptx` 上传 → 扩展名/MIME/ZIP signature/20 MiB 上传上限校验 → 服务端 UUID 原件保存 → `pptx_package` 在不落地解压文件的情况下按独立预算读取 OOXML、拒绝路径逃逸/重复 part/DTD/宏 → 按 presentation 的 slide relationship 顺序解析 shape tree → 每页形成一个来源块与知识点 → 图片按内容哈希去重并暂存 Material → 保存行列/合并信息、EMUs、notes 和页码映射 → 同一 SQLite 事务确认课程草稿。

前端复用 `SourceDocumentPreview`，PPTX 专用组件按页导航并以浏览器原生图片元素读取受课程权限校验的素材内容 URL；表格以网格呈现，备注单独折叠。只展示 OOXML 解析结果，不声称原版式还原。教学上下文读取当前点内容、素材 ID 白名单与来源页码；图片提示明确“未进行图像识别”。所有限制、回归证据及已知边界见 `P22_DELIVERY_REPORT.md`。无数据库 schema 变更或新增运行依赖。


## PDF 课堂来源与教学范围（2026-12-03）

在既有 PDF 快照/素材与统一教材节点之上增加可恢复的教学投影，不另建课程模型、不重写原始来源：

- `services/pdf_pages.py` 管理本地保守分类、原页参与开关、revision 和当前点教学资格；教学入口/导航/统计统一使用该资格。未建立映射的旧内容保守允许。
- `PdfPageReview.vue` 在导入草稿与课程详情提供只读预览、建议填入、逐页原图、显式保存和恢复；旧课不自动采用建议。
- `PdfSourcePage.vue` 显示当前学习点的参与教学页，支持原图/放大/跨页/失败提示，OCR 只做辅助；带过期响应防护，不因切页自动调用视觉模型。
- `services/source_vision.py` 复用现有视觉 provider，只在用户点击时提交当前原页；请求前和网络返回后校验当前点/素材/教学范围，成功结果进入后续教学参考上下文。非成功/已移除/已排除/图片 hash 变化的引用不作为依据。
- 教学正文、规范来源节点和 diagrams 过滤排除页；现有会话只读历史仍可访问，重新进入该页教学需先恢复。当前掌握统计过滤，历史事件和时长不删除。

仅显示原页不会发送图片到模型；原有文字教学调用不受这项限制替代。当前仍是逐页组织，分类是可编辑的本地建议，公式正确性与真实视觉模型尚未验收。详见 `PDF_CLASSROOM_PAGES.md`。
