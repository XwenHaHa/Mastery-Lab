# 扫描教材 PDF 导入修复（2026-12-03）

> 本文记录先完成的解析修复及当时验收结果。同日后续已增加课堂原页、可恢复教学筛选与主动识图，最新使用方式和完整回归见 `PDF_CLASSROOM_PAGES.md`。有完整快照的旧课无需为了筛选而重导入；空正文/漏识别仍需重新导入应用解析修复。

## 问题与修复范围

用户提供的 `27张宇基础30讲（高数）_第01份_第1-15页.pdf` 共 15 页、10,208,081 字节。修复前实际复现：13 页走 OCR，第 8/14 页因仅有 12 字分享水印被分为 mixed，整页图片与水印相交而跳过 OCR；最终生成 7 个错误章节与 7 个空正文知识点。

本轮沿用现有 pdfplumber / RapidOCR / 页面 JPEG 预览，不增加依赖，不调用外部模型，不修改数据库 schema，不自动覆盖旧课程。

## 已实现

1. **扫描页路由**：图片覆盖率至少 55% 时，过滤明确分享水印后非空白字符少于 20，或原生文字未分布到正文区域，均优先整页 OCR。正文覆盖启发式要求至少 20 个非空白字符、文字中心分布在 5 个纵向分带中的至少 3 带、纵向跨度至少为目标区域高度的 40%；单行长页脚、仅页眉加页脚不能阻止 OCR。
2. **混合页覆盖文字**：对图片区域复用字数与空间分布判断，不再仅凭相交或字数跳过；已有原生正文覆盖的整页图和局部图均有免重复 OCR 回归。
3. **保留正文**：章节级正文成为真实知识点内容，不再仅压缩成简介；章节导语和下级知识点正文均保留。
4. **保守结构**：扫描/OCR、复杂版式、损坏/空页等不可靠结构按原页生成章节；没有可靠标题的原生文档同样按页。此时课程名使用上传文件名，保留封面/版权/目录等页供用户自行删改，不猜测为知识章节。
5. **标题规则**：支持明确章节/讲次与数字编号，不再把全大写品牌/出版社、ISBN 和明显数学表达式当成章节。
6. **来源绑定**：记录内容实际来自哪些页，移除文本相似度归属猜测；相同正文的不同页面、跨页知识点、同页多个知识点均有回归覆盖。章节标题独占前一页时，标题页引用合并到导语知识点；无导语则合并到首个子知识点。
7. **来源与风险披露**：课程正文仅过滤窄范围的分享水印，原生文字层、OCR 原始结果和页面图片仍保留。OCR 输出显式标记 `formula_recognition=unverified_ocr`，导入警告和教学来源上下文均要求核对公式，不允许猜补缺失符号。
8. **兼容性**：保留 `parser_version=pdf-v2` 和投影 schema，新增 `parser_revision=scan-import-fix-1` 与 `structure_mode` 诊断字段。历史快照仍可读取，但不会因此自动重解析。

代码职责：
- `apps/api/app/services/pdf_parser.py`：页面提取、OCR 路由、来源与预览。
- `apps/api/app/services/pdf_structure.py`：标题判断、保守课程投影与按页来源绑定。
- `apps/api/app/services/source_document.py`：将未验证公式提示带入教学来源上下文。
- `apps/api/tests/test_pdf_import_regressions.py`：确定性回归和可选的用户真实教材 API 验证。

## 用户教材实际结果

最终补丁的独立真实文件测试使用隔离临时 SQLite 和临时数据目录，通过 FastAPI TestClient 真实调用上传、来源预览、图片读取和确认课程接口；OCR 使用本机真实引擎，不是 mock。

| 项目 | 修复前 | 修复后实测 |
|---|---|---|
| 课程名 | 启航书课包 | 原 PDF 文件名（不带扩展名） |
| 课程结构 | 7 个误判章节 | 15 个按页章节 / 15 个知识点 |
| 非空知识点正文 | 0 | 15 |
| 第 8 页 OCR | 0 块 | 45 块；正文 501 字符 |
| 第 14 页 OCR | 0 块 | 52 块；正文 824 字符 |
| 知识点正文总量 | 0 | 8,261 字符（不是正确率指标） |
| 全文 OCR 文本块 | 415 | 512 |
| 原页引用 | 曾以相似度/序号猜测 | 逐点验证与对应原页一致 |
| 原页预览 | 原有能力 | 15 页均有素材引用，第 8/14 页 JPEG 实际读取成功 |
| 确认课程 | 空正文也可入库 | 正文和引用入库，确认返回 active |

最终重跑实测 60.32 秒，包含服务测试初始化、OCR、截图、数据库写入和接口断言，不作为通用性能承诺；另逐点断言教学来源上下文含原页码和公式未经验证提示。

## 最终验证结果

2026-12-03 在本机执行，均为实际输出：

| 验证 | 结果 | 本地原始日志（`docs/qa/`） |
|---|---|---|
| 审查补充用例修复前 | 6 failed / 2 passed（长页脚、页眉+页脚、标题跨页来源） | `pdf-scan-fix-review-red-final.log` |
| 上述边界修复后 | 8 passed | `pdf-scan-fix-review-green.log` |
| 所有 PDF 测试 | 55 passed / 1 skipped | `pdf-scan-fix-pdf-tests-final.log` |
| 私有真实教材 API 测试 | 1 passed（60.32s） | `pdf-scan-fix-real-textbook-final.log` |
| 全量后端 | 379 passed / 1 skipped（52.16s） | `pdf-scan-fix-full-api-final.log` |
| 前端串行测试 | 32 passed | `pdf-scan-fix-web-tests-final.log` |
| 前端类型检查和生产构建 | `vue-tsc --noEmit && vite build` 成功 | `pdf-scan-fix-web-build-final.log` |
| 后端重启及服务连通 | API、前端首页、前端代理 health 均 HTTP 200 | `pdf-scan-fix-restart.log` |

- 默认跳过的 1 项是需显式提供本地文件的私有教材测试，已单独开启并通过，不是未验证。
- 全量后端仍有 3 个警告：1 个 Starlette/AnyIO 弃用警告，2 个既有 DOCX 删除流程的 SQLAlchemy 行数警告；未在 PDF 修复中扩大范围处理。
- 前端仍有既有的压缩后 chunk 超过 500 kB 警告，构建退出码为 0。
- `git diff --check` 和修改 Python 文件的 `compileall` 均通过；无新增依赖或数据库 schema 修改。

## 回归与复现命令

在项目根目录执行：

```powershell
# 全量后端（私有教材用例默认跳过，避免依赖用户文件）
apps\api\.venv\Scripts\python.exe -m pytest -c apps/api/pytest.ini apps/api/tests

# 针对用户提供的 15 页教材，显式开启真实文件测试
$env:MASTERY_LAB_TEST_TEXTBOOK_PDF = (Resolve-Path '.\27张宇基础30讲（高数）_第01份_第1-15页.pdf').Path
try {
    apps\api\.venv\Scripts\python.exe -m pytest -c apps/api/pytest.ini apps/api/tests/test_pdf_import_regressions.py::test_real_textbook_upload_preview_and_confirmation -s
} finally {
    Remove-Item Env:\MASTERY_LAB_TEST_TEXTBOOK_PDF
}

# 前端回归与构建（串行测试避免测试 Vite 实例的 HMR 端口互相冲突）
Push-Location apps/web
try {
    node --test --test-concurrency=1 src/__tests__/*.test.mjs
    npm.cmd run build
} finally {
    Pop-Location
}
```

测试使用 `tests/conftest.py` 的隔离数据配置；不要提前将 `MASTERY_LAB_DATA_DIR` 或 `MASTERY_LAB_DATABASE_URL` 指向真实用户目录再运行测试。用户教材没有复制到提交的测试夹具中。

原始运行日志保留在本地 `docs/qa/pdf-scan-fix-*.log`（日志受项目既有 `.gitignore` 规则忽略）；包括初始 17 failed / 6 passed 的红灯证据、修复后的 PDF 回归、真实教材结果、全量后端、前端测试与构建结果。正文教材内容没有转录到报告中。

## 生效方式与限制

- 当前工作区已于 2026-12-03 11:24（Asia/Shanghai）重启后端：核实 PID、启动时间、可执行文件及进程树归属后，仅停止本项目 API，再运行 `scripts/start-api.ps1`；前端进程保持不变，API/前端/代理均 HTTP 200。其他工作区更新后也需重启无热更新模式的后端。
- 现在请**重新导入**原 PDF，先查看新草稿正文与原页引用再确认课程。没有自动重导入、迁移或覆盖真实用户的旧课程、旧草稿与学习进度。
- 15 个按页章节是保守回退，不代表已经重建了书本的语义目录；封面、版权页与习题也不会自动删掉。
- 本轮未引入数学专用 OCR、公式区域裁剪、LaTeX 自动恢复或图表关系重建。错误符号/上下标/分式及多列顺序仍须对照原页核对，普通 OCR 分数不能等同于公式正确率。
- 原生文字数量/空间分布和图片覆盖率仍是启发式，特别密集的水印、坏文字层和更复杂混排需要更多真实样本；现阶段不宣称所有 PDF 均可靠。
- 本轮未进行浏览器端人工逐页校对或真实模型教学验收；已验证的是解析器、API 持久化/预览/确认、现有前端自动化和生产构建。