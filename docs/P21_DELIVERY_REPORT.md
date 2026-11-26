# P2.1 DOCX 教材导入交付报告

日期：2026-11-26（Asia/Shanghai）。分支：`work/p17-teaching-loop`；基线 HEAD：`5f5d94a`。本轮未创建 Git commit。

## 1. 交付结论与范围

**P2.1 已实现并通过本地自动化和真实浏览器验收，等待用户验收。** 本轮依据用户已确认的 DOCX 增量设计执行，不是重新初始化 P0，也不包含整个 P2。

- 支持 DOCX 导入、结构化来源预览、课程/知识点来源追溯、内嵌图片素材及统一教学文本。
- 保留现有 Markdown/PDF 与 P1.7 教学链路；数据库 **schema 仍为 9**，没有修改模型、迁移或 DDL。
- 测试只使用合成资料、临时目录和隔离 SQLite，没有使用正式课程或读取真实模型凭据。
- **没有调用真实 AI 模型**。本报告不改变 P1.7 E 四学科真实模型验收未完成的状态，也不证明模型已理解 DOCX 图片。
- 本轮到此停止，P2.2 PPTX、OCR、网页导入和全面知识模型升级均未开始。

批准设计：`docs/superpowers/specs/2026-11-26-p21-docx-design.md`；执行清单：`docs/superpowers/plans/2026-11-26-p21-docx.md`。前置基线报告 `docs/TEST_REPORT_P2.1_PREFLIGHT.md` 仅记录实施前状态，不替代本报告。

## 2. 实际实现

| 模块 | 实现与边界 |
| --- | --- |
| 本地解析 | DOCX 标题、标题层级、段落原顺序、有序/无序列表、必要行内格式、超链接、表格、图片位置；不运行 Office、不访问文档内外部资源 |
| 表格 | 保留行列坐标、横纵合并、嵌套表格和省略网格；预览渲染真实网格；教学文本逐格标注坐标/跨度，保留代码中的竖线、下划线、方括号等，不用有损管道表格替代 |
| 图片 | 按行内位置保留，重复字节按文档去重，登记现有课程素材库；原始位置保存在来源信息中；图片不是已识别的文字或模型视觉事实 |
| 来源 | 版本化只读快照保存在 `Course.parse_meta.source_document`，知识点保存来源块映射；改名、重排、正文编辑不修改原文快照 |
| 导入事务 | 原文以服务端 UUID 目录保存；课程、章节、知识点、素材单次数据库提交；普通写盘/提交失败只清理本次创建的文件，不删除碰撞或无关文件 |
| 并发删除 | 删除知识点/章节前先取得 SQLite 写锁，再刷新来源 JSON 并清理映射；与实体删除同一事务，避免旧 Session 恢复已删除映射；手工知识点无映射时不附加教材来源 |
| 前端 | 导入页和知识点页增加来源预览，支持分页、加载失败重试、切换知识点重置页码及竞态保护；图片使用后端课程级素材 URL，不猜测路径，不执行 DOCX HTML |
| 教学接入 | 继续使用现有知识点正文和教学引擎；教学以用户当前编辑正文为准，补充来源位置、未完全解析提示及非视觉声明 |
| 依赖 | 新增固定版本 `python-docx==1.2.0`、`lxml==6.0.2`；没有新增前端依赖 |

来源接口：

```text
GET /api/v1/courses/{course_id}/source-document?pointId=...&offset=0&limit=100
```

- `limit` 为 1–200；跨课程知识点返回 404；旧课程无快照返回 `available=false`，仍可阅读原知识点正文。
- 外层 camelCase，嵌套来源块 snake_case；快照 `schema_version=1`、`parser_version=docx-v1`。
- 原文件位于 `data/courses/<uuid>/source.<suffix>`，显示文件名仍保存于数据库；不会改写导入文件。
- 图片复用课程素材目录和访问鉴权。没有新增格式专用教学分支。

### 主要文件

```text
apps/api/app/services/
  docx_package.py          ZIP/XML 边界与安全校验
  docx_parser.py           DOCX 有序结构解析
  source_document.py       来源快照、文本投影、预览与教学注释
  materials.py            上传类型分发和原文件存储
  material_library.py     参与导入事务的素材写入
  course_service.py       单次导入事务、来源映射与清理
  teaching_prompt.py      复用当前知识点正文并补充来源
apps/api/app/schemas/source_document.py
apps/api/app/api/v1/courses.py
apps/api/tests/test_docx_{parser,review,import}.py
apps/web/src/components/SourceDocument{Preview,Block,Blocks,Inline}.vue
apps/web/src/utils/source{Document,PreviewLoader,Types}.ts
apps/web/src/__tests__/sourceDocument.test.mjs
apps/web/src/views/{CourseImport,CourseDetail,Courses,Dashboard}View.vue
```

另同步配置、依赖、API 类型、README、PRD、ARCHITECTURE、DATABASE、DEVELOPMENT_PLAN；新增合成样例和可重复执行的 QA 脚本。

## 3. 实测结果

环境：Windows，Node.js `v22.18.0`，Python `3.13.1`，Git `2.42.0.windows.2`，已安装 Chromium `1234`。以下结果来自实际执行，不是预估。

| 检查 | 最终结果 | 证据 |
| --- | --- | --- |
| 后端全量 pytest | **240 passed，0 failed / error / skipped，1 warning**；16.88 秒 | `docs/qa/p21-backend-final.log`、`p21-backend-results.xml` |
| DOCX parser/review | **45 passed**；已包含于全量 240，不另累加 | `docs/qa/p21-parser-final.log` |
| 前端 Node 测试 | **18/18 passed** | `docs/qa/p21-frontend-final.log` |
| 前端 TypeScript + 生产构建 | **退出码 0**；最终 Vite 阶段 6.75 秒（非整个 typecheck/build 耗时） | `docs/qa/p21-web-build-final.log`、`p21-frontend-verification.json` |
| DOCX 真浏览器 | **13 项通过，15 张截图**；页面异常 0、非预期 console/HTTP 错误 0 | `docs/qa/p21-ui-result.json`、`p21-ui-runner-result.json`、`p21-screenshots/` |
| 浏览器进程清理自测 | **1/1 passed**；注入失败后清理所属后代进程，不误杀无关进程 | `docs/qa/p21-ui-wrapper-self-test.log` |
| 浏览器错误分类自测 | 通过；未知、重复错误不会被预期错误白名单吞掉 | `docs/qa/p21-ui-error-audit-test.log` |
| P1.7 浏览器回归 | **44 项通过**，failed=[]，pageErrors=[]；10 个序列化回答经实际后端确定性评价器检查 | `docs/qa/p21-p17-frontend-regression.log`、`apps/web/tests/artifacts/result.json` |
| Markdown/PDF 回归 | Markdown 3 章/8 点/5 代码块；PDF 2 页/2 章/4 点/1 代码块；扫描 PDF 明确拒绝 | `docs/qa/p21-parsers-regression.log` |
| 独立并发修复复验 | **9/9 passed**；独立服务层交错复验，不冒充重新运行全量 pytest | 见第 5 节及对应已纳入全量的集成回归 |
| 差异检查 | `git diff --check` 通过 | 收尾再次执行；仅 Git LF/CRLF 提示 |

后端最终全量于 **16:56:35–16:56:51** 执行，覆盖最终后端代码。前端源码最后修改为 **16:30:35**，最终 Node 测试与构建分别在 **16:58:56、16:59:08** 完成。最终浏览器执行为 **17:00:30–17:00:46**，覆盖最终 QA 脚本。

### 真实浏览器覆盖与错误分类

真实隔离 API + Vite + Chromium 验证：

1. `.doc` / `.docm` 前端拒绝，各自没有发起上传请求。
2. 损坏 `.docx` 调用真实 API 返回 422，页面展示后端错误。
3. Unicode、格式、链接、恶意 HTML 字面转义、列表、合并/嵌套表格、图片和警告。
4. `gridBefore/gridAfter` 省略格与跨行/跨列格正确占位，无重复合并单元格。
5. 100 块分页、六级标题、按知识点来源映射、切换知识点重置 offset。
6. 实际编辑知识点标题/正文，来源快照保持不变。
7. 三份随仓 DOCX 的真实上传和来源预览，旧课程 `available=false` 仍可阅读。
8. **受控模拟**素材元数据 404，验证缺图占位，不猜测图片 URL。
9. **受控模拟**来源接口一次 503，重试转回真实 API 200。

不是“控制台完全无错误”：记录了 4 条 console error，分别是实际损坏文档 422、上述模拟 404/503，以及既有 `/favicon.ico` 404。均按 URL/status/method/count 核对，非预期错误为 0。外部图片请求为 0。

最终 API 端口 **64987**、Vite 端口 **64988** 已关闭；Job Object 累计所属进程 32，清理后 active=0；测试创建的 5 个课程均清理成功。没有将测试服务作为日常实例留在后台。

最终原始证据目录：

```text
C:\Users\wenhaijing\AppData\Local\Temp\mastery-p21-ui-e__iftqf
```

已将 15 张截图和经过核对的结果/日志复制到项目 `docs/qa/p21-*`，没有复制测试数据库。按照仓库既有忽略规则，日志、JSON 和截图保留为**本地验收证据**，不会自动进入 Git；可复现脚本、合成 DOCX、交付文档和最终 JUnit XML 位于工作区待审查变更中。

P1.7 的 44 项既包括协议/界面测试，也包括未 mock 的图片、音频、视频上传、浏览器解码、引用、刷新、跨课程拒绝和删除/404。providerCalls=0，不计为真实模型验收。

## 4. 安全限额与明确边界

- 教材 20 MiB，ZIP 最多 2048 条目，总解压 80 MiB，单条目 20 MiB，压缩比 200。
- XML 最多 250000 节点；来源展开预算 32 MiB；内容块及累计表格展开格数上限 20000；结构深度 32。
- 不做 `extractall`，不接受危险路径/关系、宏、DTD、实体及外部资源读取；损坏 DEFLATE 等统一给出可理解的解析错误。
- 复杂编号只作受限结构展示；列表展示最多九级，过深样式明确警告。不能声称等同 Word 的完整编号与排版引擎。
- 不支持 `.doc` / `.docm`，不做 Word 精确分页、浮动坐标和布局复刻；页眉/页脚/脚注/批注不纳入正文并提示边界。
- 公式、图表、SmartArt、文本框、嵌入对象等不是完整语义解析；未提取内容明确警告，原文件仍保留。
- DOCX 扫描图片不做 OCR；无可用文本或支持内容的文档明确拒绝，支持的纯图片文档不冒充文字教材。
- 图片预览和引用不等于模型视觉理解。本轮没有 PPTX、复杂 PDF/OCR、网页导入、P2.5 全面重构、Monaco、终端或代码沙箱。
- **SQLite 与文件系统不是跨系统原子事务**。普通异常已验证补偿回滚；强杀进程/断电仍可能留下孤立文件，未实现崩溃恢复清理器。

仍存在的非阻塞项：既有 AnyIO/Starlette 弃用警告、前端大于 500 kB 的 chunk 提示、缺失 favicon。没有为了本轮验收隐藏这些警告或扩展为全局依赖/构建重构。

## 5. 失败记录、修复与复审

- 独立 parser 审查发现并修复：重复标题来源展开、UTF-16 宏绕过、只有不支持对象却被当作有效正文、表格内容控件遗漏、纵向合并延续单元格图片丢失、特殊字符丢失、zlib 原始异常。保留 `p21-review-red.log` / `p21-review-green.log` 等证据。
- 补充表格省略格、非法/负网格参数、稀疏表格累计展开面积限制，以及超深 List 样式限制；先失败再修复。证据：`p21-table-bounds-red.log` / `p21-table-bounds-green.log`、`p21-list-bounds-red.log` / `p21-parser-final.log`。
- 一轮全量曾为 220 passed / 3 failed：故障注入比较了 Windows 短路径和规范路径，导致预期写盘失败没有注入。修正测试路径规范化，最终三类故障注入及全量均通过；保留 `p21-backend-before-path-fix.log`。
- 独立集成复审复现 Important：两个 Session 缓存旧来源 JSON，先后删除可能恢复已删映射，SQLite ID 复用后会给手工知识点错误归因。改为**数据库写锁保护下的读取—修改—写回**，并在无映射时不生成教学来源。新增 9 项回归从 **7 failed / 2 passed → 9 passed**；日志为 `p21-concurrency-red.log` / `p21-concurrency-green.log`。再次独立复审验证 SQL 顺序、5 种交错删除、两类回滚、两类手工点无映射及实际 ID 复用，确认原 Important 已解决，修复范围内无剩余 blocker。
- P1.7 浏览器初跑受到本机 FFmpeg 缺失/版本能力不兼容影响。未改全局缓存或安装包；QA 脚本新增可选 `PLAYWRIGHT_FFMPEG_EXECUTABLE`，将真实浏览器截图通过已安装 VP8 编码器生成 WebM，再执行真实浏览器媒体验证。原默认路径不变。两次失败日志 `p21-p17-frontend-missing-ffmpeg.log`、`p21-p17-frontend-incompatible-ffmpeg.log` 保留，最终 44 项通过。

## 6. 如何运行与验收

已有项目先更新后端依赖，再使用既有 Windows 启动脚本：

```powershell
apps\api\.venv\Scripts\python.exe -m pip install -r apps\api\requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
# 停止日常服务：
powershell -ExecutionPolicy Bypass -File scripts\stop.ps1
```

默认前端 `127.0.0.1:5173`、后端 `127.0.0.1:8000`；完整环境与独立实例说明见 README。本轮未修改这些日常启动脚本，也不把隔离 QA runner 当作它们重新验收的证据。

用户验收：打开「课程中心 → 导入教材」，选择 `docs/qa/fixtures/docx/` 的三份示例或自己的 `.docx`，检查目录、来源预览、表格/图片及警告；确认课程后，在知识点中编辑正文并核对只读来源仍保留原文。

### 可重复测试

从项目根目录执行。后端必须显式隔离目录和数据库；以下在子 PowerShell 中执行，不污染日常终端环境：

```powershell
powershell -NoProfile -Command {
  $root = Join-Path $env:TEMP ('mastery-p21-retest-' + [guid]::NewGuid().ToString('N'))
  New-Item -ItemType Directory -Path $root | Out-Null
  $env:PYTHONUTF8 = '1'
  $env:MASTERY_LAB_DATA_DIR = Join-Path $root 'data'
  $env:MASTERY_LAB_DATABASE_URL = 'sqlite:///' + ((Join-Path $root 'test.db') -replace '\\','/')
  Push-Location apps/api
  try {
    & .venv/Scripts/python.exe -m pytest -o addopts='' -q "--junitxml=$root/results.xml"
    exit $LASTEXITCODE
  } finally { Pop-Location }
}
node --test apps/web/src/__tests__/sourceDocument.test.mjs
npm --prefix apps/web run build
apps/api/.venv/Scripts/python.exe docs/qa/p21_legacy_parsers.py
apps/api/.venv/Scripts/python.exe docs/qa/p21_run_browser.py --self-test
apps/api/.venv/Scripts/python.exe docs/qa/p21_docx_ui.py --error-audit-check
apps/api/.venv/Scripts/python.exe docs/qa/p21_run_browser.py
```

浏览器 runner 需要项目现有依赖和可用 Playwright Chromium；自动选择独立端口、临时目录并清理所属进程，打印新的证据目录，不安装软件。单独 `--fixture-check` 只证明资料构造，不代表浏览器已运行。

本机 P1.7 兼容回归命令（FFmpeg 路径需对应实际已安装工具）：

```powershell
powershell -NoProfile -Command {
  $env:PLAYWRIGHT_FFMPEG_EXECUTABLE = "$env:LOCALAPPDATA/ms-playwright/ffmpeg-1011/ffmpeg-win64.exe"
  & apps/api/.venv/Scripts/python.exe docs/qa/p17_frontend_test.py
  exit $LASTEXITCODE
}
```

**下一步仅为用户验收 P2.1。通过验收后再单独启动 P2.2，不在本轮提前开发。**
