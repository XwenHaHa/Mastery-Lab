# PDF 课堂原页与教学范围交付记录

日期：2026-12-03（Asia/Shanghai）。承接 `PDF_SCAN_IMPORT_FIX.md` 的扫描导入修复，本轮解决课堂只显示 OCR 文本、封面等被当成学习内容的问题，不重新初始化项目。

## 1. 使用方式

### 课堂查看原页

进入 PDF 课程的学习教室，原页面板**默认收起**，不挤占 AI 讲解区域。需要时点击顶部「展开原页」：

- 显示当前学习点对应的原 PDF 页码和原图，点击图片放大；跨页学习点可切换上一页/下一页。
- 再点「收起原页」恢复完整讲解宽度；未展开时不加载原页图片。切换知识点沿用当前展开/收起状态，刷新或重新进入课堂默认收起。
- OCR 文本放在辅助核对区域，不用 OCR 文字代替公式与图表原貌。
- 无来源快照、无图片、图片请求失败均给出明确提示，提供刷新入口。
- 课堂只显示参与教学的来源页；课程详情的页面筛选仍可查看所有原页，包括已排除页。

### 导入预览的确认操作

导入成功后，教材结构、解析警告和来源预览在中间区域滚动，底部「取消导入 / 确认创建课程」操作栏始终可见，不需要滚到长目录末尾。创建期间显示加载状态，取消和重新选择文件禁用，避免与确认操作冲突。页面筛选弹窗仍在操作栏上方正常交互。

### 旧课程调整范围

1. 课程详情 →「PDF 页面教学范围」→「预览 / 调整页面」。
2. 点击「填入建议（尚未保存）」，逐页对照右侧原图。
3. 左侧可以分别修改页面类型和「教学 / 阅读」开关。**只改类型不会自动切换开关。**
4. 点「确认保存教学范围」，在确认框中再次确认才写入。
5. 需要恢复时，重新打开，把页面开关改回教学后保存。未保存时可以撤销；关闭弹窗不保存。

旧课程没有页面策略时视为全部保留，预览是只读的，不静默调整已有课程。新导入的 PDF 草稿会自动采用本地保守建议，确认创建前同样可以调整。

若全部页面均排除，旧课堂链接会提示返回课程详情恢复页面，不会误报教材内容被删除。课程正在生成教学回答时保存范围会被拒绝，需先停止生成再操作；多个窗口同时修改时，过期 revision 会被拒绝，需刷新预览。

### 是否需要重新导入

| 旧课程状态 | 操作 |
| --- | --- |
| 有完整的 PDF 来源快照和原页图片，只需要调整教学范围 | 不必重导入；刷新页面，使用课程详情筛选 |
| 正文为空或漏识别，需要应用上一轮解析修复 | 重新导入，核对新草稿后确认 |
| 缺少来源快照或原页图片不可用 | 检查文件是否仍存在；必要时重新导入 |

不会自动重解析旧课程，也不会将新课程合并到旧课程或迁移学习记录。不要为了排除封面而使用删除章节/知识点功能；本功能用教学开关保留原始内容。

## 2. 保守规则与真实教材结果

本地规则依据现有文字/OCR 提供建议，不调用模型，不按固定页码排除：

- 先检查定义、例题、定理、推导等内容证据，保留教学正文。
- 明确封面/扉页、版权编目、目录、前言建议作为非教学阅读。
- 学习目标、知识结构等导读保留；混合或无法可靠判断的页面默认保留。
- 不因为页面标题是「引言」就排除；建议不是识别正确性的保证。

对用户提供的 15 页高数教材，本机真实 OCR + API 导入测试结果如下（原 PDF 页码）：

| 页码 | 规则结果 | 默认参与教学 |
| --- | --- | --- |
| 1、2 | 封面/扉页 | 否 |
| 3 | 版权 | 否 |
| 4 | 前言 | 否 |
| 5 | 待确认；实际为前言续页，标题证据不足 | 是，需人工核对后关闭 |
| 6 | 目录 | 否 |
| 7、8 | 待确认；导读/结构图保守保留 | 是 |
| 9、11、14、15 | 正文 | 是 |
| 10、12、13 | 待确认；正文保守保留 | 是 |

这不是按页码硬编码的教材专用过滤器。第 5 页保留体现了保守策略的限制，不宣称前言已全自动过滤干净。原始 15 页、15 个按页点及来源引用仍完整保留；当前仍是逐页组织，**不是语义知识点抽取**。

## 3. 主动视觉分析与费用边界

课堂原页面板可选识图模型、填写可选问题，然后点击「结合原页讲解」：

- 只有按钮操作发出识图 POST，当前页图片会发送给所选 OpenAI 兼容模型，可能产生 API 费用；仅打开面板/翻页不发送图片到模型。
- 模型需要支持图片输入；未提供可靠能力探测，不会把列表里的所有模型都当作可用视觉模型。
- 相同素材/配置/问题可能复用成功缓存；「重新识图」会绕过缓存并再次请求。
- 只有成功结果关联到当前学习点；后续教学请求带有模型、页码和未验证公式提示。当前教师读到的是视觉分析文本，不声称教师已经直接看图。
- 不自动重写旧回答、推进阶段或标记掌握；切页/切点后不会把迟到响应显示在别的页面。
- 请求前校验课程/学习点/原页归属；请求返回后重新校验。若页面已排除或图片已变更，不绑定为可用教学依据。
- 原有文字课堂会按原有教学流程调用模型；“不自动识图”不等于“整个课堂不调用模型”。

本次没有调用用户真实付费模型。测试使用模拟 provider/浏览器响应验证接口、绑定、缓存及上下文；**真实视觉模型兼容性、识别效果和公式准确性尚未验收**。

## 4. 数据与接口

无新增表、列、schema migration 或运行时依赖。元数据存于现有 `Course.parse_meta.source_document`：

```json
{
  "page_selection": {
    "revision": 1,
    "pages": {"1": {"role": "cover", "included": false}}
  },
  "point_vision": {
    "123": {"456": {"analysis_id": 789}}
  }
}
```

示例仅说明存储形状，非实际课程数据；保存请求需要提交该课程全部原页，不能遗漏或重复。原始 `blocks`、`point_sources`、知识点 ID、排序与学习记录不修改。写入使用数据库锁与 revision 校验，避免旧窗口覆盖新策略。

| 方法 | 接口 | 用途 |
| --- | --- | --- |
| GET | `/api/v1/courses/{course_id}/pdf-pages` | 只读预览当前范围与建议 |
| PUT | `/api/v1/courses/{course_id}/pdf-pages` | 传 `revision` 和完整 `pages`，显式保存 |
| GET | `/api/v1/courses/{course_id}/source-document` | 增加 `pageNumber`、`teachingOnly`，默认仍可读取全部原页 |
| GET | `/api/v1/courses/{course_id}/knowledge-points/{point_id}/source-vision` | 读取有效的已绑定视觉结果，不调用 provider |
| POST | 同上 | 用户主动请求识图并在成功后关联 |

所有接口沿用账号归属与鉴权；修改请求沿用 CSRF 校验。知识点响应新增 `teachingEnabled`。跨页点只要还有一页参与教学就保留，教学正文、规范节点、图表及视觉引用过滤掉已排除页；没有可靠来源映射的旧内容保守允许，不猜映射。

排除页不参与当前教学入口、下一点、恢复定位和当前知识点/掌握度统计（含周学习点、周完成点数）。历史会话仍可读，历史事件、标题、时长和掌握记录仍保留；恢复后重新纳入当前统计。补充修复了档案汇总比较 SQLite 无时区时间与内存有时区时间时报错的问题，只统一比较格式，不改写历史时间。

主要代码：`services/pdf_pages.py`、`services/source_vision.py`、`components/PdfSourcePage.vue`、`components/PdfPageReview.vue`。相关入口和统计改动沿用既有服务，没有另造一套课程模型。

## 5. 实际验收结果

均在 2026-12-03 本机执行。自动化使用临时数据库与临时素材，未替用户保存真实课程筛选、重导入或重写学习记录。

| 验证 | 最终结果 | 本地日志 |
| --- | --- | --- |
| 后端全量 | **405 passed / 1 skipped**，76.57 秒 | `.tmp-pdf-regression.log` |
| 用户真实 15 页 PDF opt-in 测试 | **1 passed / 31 deselected**，69.84 秒 | `.tmp-pdf-private.log` |
| 前端串行测试 | **35 passed** | `.tmp-pdf-web-tests.log` |
| 前端类型检查 + 生产构建 | `vue-tsc --noEmit && vite build` 成功 | `.tmp-pdf-build.log` |
| 隔离 Chrome/Playwright 验收 | 5 组场景通过，`pageErrors=[]`、模拟识图 POST=1、真实模型调用=0 | `.tmp-pdf-browser.log` |
| 本地日常服务更新 | 后端重启；API、首页、前端代理 health 均 HTTP 200 | `.tmp-pdf-restart.log` |

全量默认跳过的 1 项是私有真实 PDF 用例，已显式提供本地路径单独通过。原页 JPEG 实际可读取；第 8/14 页 OCR 分别有 45/52 块。未把用户 PDF 或截图复制到可提交的测试 fixture。

浏览器五组验收：原图加载/放大/跨页且无自动识图；旧课预览与填建议不写入、保存重载持久化、恢复；主动按钮识图；图片失败提示；全排除后旧课堂链接提示恢复。页面筛选截图已关闭动画并目视核对。

浏览器脚本：`docs/qa/pdf_classroom_browser.py`。使用本机已安装 Chrome、合成 PDF 与临时账号启动真实 FastAPI/Vite；没有后端模型配置，识图按钮响应为浏览器模拟，外部浏览器请求被阻断。完成后只关闭它自行启动的服务进程树。最后一轮截图/结果目录：

```text
%TEMP%/mastery-pdf-browser-357sj4rc/
  classroom.png
  page-review.png
  result.json
  service-0.log
  service-1.log
```

最终 `git diff --check`、新增/修改文本的 UTF-8 与控制字符检查，以及本轮改动 Python 文件的编译检查均通过。

仍有 3 个既有后端 warning（1 个 Starlette/AnyIO 弃用、2 个 DOCX 删除行数 warning），以及 Vite 大 chunk 超过 500 kB 的构建提示；均非测试失败，未为本轮扩大范围处理。

日常后端于 **2026-12-03 14:44（Asia/Shanghai）** 重启：校验记录 PID/启动时间/可执行文件/父子关系，并只读确认没有 active 教学操作或 streaming 消息后，停止旧 API 进程树、使用 `scripts/start-api.ps1` 启动。前端进程未停。新 GET 路由未登录返回 401，证实已加载且鉴权生效；未登录访问 `/openapi.json` 的 404 是项目既有文档保护，不是启动失败。

### 复现命令（项目根目录）

```powershell
apps/api/.venv/Scripts/python.exe -m pytest -c apps/api/pytest.ini apps/api/tests --tb=short

Push-Location apps/web
try {
    node --test --test-concurrency=1 src/__tests__/*.test.mjs
    npm.cmd run build
} finally { Pop-Location }

apps/api/.venv/Scripts/python.exe docs/qa/pdf_classroom_browser.py

# 可选：用户自有教材，不纳入仓库 fixture
$env:MASTERY_LAB_TEST_TEXTBOOK_PDF = (Get-Item -LiteralPath './27张宇基础30讲（高数）_第01份_第1-15页.pdf').FullName
try {
    apps/api/.venv/Scripts/python.exe -m pytest -c apps/api/pytest.ini apps/api/tests/test_pdf_import_regressions.py -k real_textbook -s
} finally { Remove-Item Env:MASTERY_LAB_TEST_TEXTBOOK_PDF }
```

测试前不要把 `MASTERY_LAB_DATA_DIR` / `MASTERY_LAB_DATABASE_URL` 指向真实用户数据；后端 pytest 沿用测试基座的临时数据配置，浏览器脚本另建隔离数据目录。日志受既有 `.gitignore` 忽略。本轮未执行 git commit。


## 2026-12-03 后续易用性修复：常驻确认操作与按需原图

用户反馈长教程确认按钮被挤到页面最底部，课堂默认原图挤占讲解空间。本轮仅修改两个前端视图，不改解析、接口和用户课程记录，不需要重启后端。

- 导入预览：限定可视区域高度，内容独立滚动；底部确认/取消操作栏不再依赖失效的 sticky，也不会覆盖正文或侧栏。确认期间禁止取消/重新选择和重复提交。
- PDF 课堂：默认收起，明确的「展开原页 / 收起原页」入口；折叠时不挂载图片组件，无原页/识图 GET 请求。同课堂切点保持用户选择，刷新或重新进入默认收起。

### 本轮实际验证

1. **先 RED 后 GREEN**：旧代码下长教程确认按钮的可见比例为 0；课堂默认原图面板数量为 1（预期 0）。日志 `.tmp-usability-red.log`。
2. **8 组隔离浏览器验收通过**：原有 5 组继续通过，另覆盖 48 章长 Markdown、16 页真实合成 PDF、默认折叠与零原页请求；验证 1440×900 / 1280×720 / 390×844 的首屏/中段/末尾操作可见，真实确认创建与取消草稿、保存中禁用取消/重选，页面筛选弹窗及深色主题。另验证同课堂切点保留展开选择，SPA 跨课程切换后重置收起。`pageErrors=[]`、模拟识图 POST=1、真实模型调用=0。日志 `.tmp-usability-browser.log`。
3. 前端单测 **35/35 通过**，`vue-tsc --noEmit && vite build` 成功。日志 `.tmp-usability-tests.log`、`.tmp-usability-build.log`。仍有既有 >500 kB 构建体积提示。
4. 运行中的 5173 服务已返回新的 `import-preview` / `preview-content` 布局和 `sourceOpen = ref(false)` / 「展开原页」；首页及代理健康检查 HTTP 200。无需重启服务，刷新页面即可使用。

本轮浏览器截图（已目视核对桌面、窄屏、深色和课堂收起状态）：`%TEMP%/mastery-pdf-browser-1l0plskf/`，包括 `import-actions-1440.png`、`import-actions-390.png`、`import-pdf-actions-dark.png`、`classroom-collapsed.png`。测试仅使用隔离数据和合成教材，没有访问用户凭据或调用真实模型。

独立只读审查发现的跨课程复用状态遗漏已修复：在 `bootstrap()` 开头重置 `sourceOpen`，不在同课堂切点时重置。新增 SPA 往返用例先失败（`.tmp-usability-course-switch-red.log`），修后 8 组浏览器回归、35 个前端单测及构建再次通过。最终结果目录为 `%TEMP%/mastery-pdf-browser-4m7riy_a/`。
