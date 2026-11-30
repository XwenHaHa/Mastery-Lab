# P2.2 PowerPoint（PPTX）解析交付报告

- **完成日期：** 2026-11-30
- **范围：** 仅执行 `plan/P2.2 PowerPoint（PPTX）演示文稿解析实施任务书.md`。没有启动 P2.3，也没有修改/提交 Git 历史。
- **状态：** 实现、全量测试及隔离浏览器验证完成，等待项目负责人验收。

## 1. 实施内容

- 新增 `apps/api/app/services/pptx_package.py`：非落盘 OOXML ZIP reader；限制 ZIP 条目数、总解压/单 entry 大小、压缩比、XML 节点和内容块；拒绝重复/越界 part、内部关系路径逃逸、DTD/实体、不支持压缩、含宏包、错误主关系/内容类型和损坏 XML/ZIP。上传沿用 20 MiB 原件上限，并校验 `.pptx` 扩展名、标准/通用允许 MIME 与 ZIP 签名；明确拒绝旧 `.ppt`。
- 新增 `apps/api/app/services/pptx_parser.py`：按 presentation 中的 slide relationship 顺序解析；一页一个来源 block/知识点；保存标题、文本对象/段落层级、shape 顺序与 EMU 坐标/尺寸、表格网格/行列/合并跨度、图片描述/位置、speaker notes、空白页和 unsupported object 警告。图片按 SHA-256 去重，同一素材关联其多个幻灯片位置。
- 扩展统一来源投影、课程导入事务、素材库关联、教学页码归因和当前知识点素材 allowlist。图片只以 `material://ID` 引用，页码/“未进行图像识别”说明在 URI 之外；PPTX 正文与备注独立标识，长文本裁剪会保留备注标签。
- 前端新增 `PptxSlidePreview.vue`：页码导航、文本、结构化表格及合并格、课程图片素材、可折叠演讲者备注；显示解析提醒。图片由原有课程素材内容接口提供。
- 数据库 schema **仍为 9**；没有 migration、表结构变更或新增运行依赖。生产解析器仅使用已有 Python 标准库、lxml 和现有应用模块。QA fixture 生成器使用本机已有 `python-pptx`/Pillow，二者都不是项目运行依赖。

## 2. 资料与解析记录

资料位于 `docs/qa/fixtures/pptx/`，是本机生成的真实 OOXML 包结构合成课件，不冒充真实用户教材。生成脚本及用途见该目录 `README.md`。

| 文件 | 内容 | 验收结果 |
| --- | --- | --- |
| `01-ordinary.pptx` | 3 页；标题/正文、多个文本框、备注、空白页 | 上传成功；页数、顺序、不同文本框和空白页页码正确；预览确认后课程为 active |
| `02-complex.pptx` | 2 页；2 张不同 PNG，其中一张跨页复用；3×3 表格含横跨三列的合并格；层级文本；备注 | 上传成功；解析统计为 1 个表格、2 个去重图片素材；复用图的位置记录在两页；表格网格/合并格与备注均正确 |
| `03-boundaries.pptx` | 空白页、全角/emoji 文本、无备注页、不支持图表 | 解析成功；保留页码并在预览展示 unsupported chart 警告 |
| `04-corrupt.pptx` | 非有效 OOXML ZIP | 上传返回明确 HTTP 422；不会创建课程 |

额外负例覆盖：ZIP 重复名称、关系穿越、损坏 PNG CRC、超出条目/总解压/压缩比/XML 节点/幻灯片预算、错误 MIME、伪 `.pptx`、无宏类型以外的关系错误等。修复了原 fixture PNG 数据流校验和题库投影问题；浏览器验收现要求图片 `decode()` 完成且 `naturalWidth/Height > 0`，不再只检查 `<img>` 元素可见。

## 3. 验证结果

### 自动化回归

- 隔离后端全量：**264 passed，0 failed**；数据目录和 SQLite 均在独立 `%TEMP%/mastery-p22-final-…/data`，未访问日常数据库。日志：`docs/qa/p22-backend-final.log`，JUnit：`docs/qa/p22-backend-results.xml`。仅有一条既存 Starlette/AnyIO deprecation warning。
- 前端所有 MJS 测试：**19 passed，0 failed**。日志：`docs/qa/p22-frontend-tests.log`。
- Vue TypeScript 检查 + Vite production build：**通过**。日志：`docs/qa/p22-frontend-build.log`。保留已有 chunk >500 kB 的构建提示，本轮未做无关的打包拆分重构。
- Markdown/PDF 兼容检查 `docs/qa/p21_legacy_parsers.py`：通过；Markdown 3 章/8 点，PDF 2 页/2 章/4 点；扫描 PDF 正确拒绝并提示当前不做 OCR。0 数据库访问、0 AI 请求。
- P1.7 全浏览器回归：**44 passed，0 failed**，真实本地 API 素材生命周期和确定性评价通过，无真实 AI；结果保存在 `apps/web/tests/artifacts/result.json`。
- P1.7 隔离 runner failure-cleanup self-test：通过；所有受管子进程清理，未触及无关进程。
- P2.1 DOCX 隔离浏览器回归：通过；API/Vite 端口关闭，runner Job Object `activeAfterCleanup=0`。证据目录：`%TEMP%/mastery-p21-ui-q78bethd`。

### PPTX 真实浏览器 + 隔离本地 API

P2.2 runner 对 API、Vite、浏览器与独立 SQLite 使用随机 loopback 端口和隔离临时目录。结果及截图副本：`docs/qa/p22-evidence/`；runner 日志：`docs/qa/p22-browser-runner.log`。结果 JSON 记录：

- 普通/复杂课件实际上传成功，结构预览页数、文本、备注和表格正确。
- 图片请求为本机课程素材 URL，HTTP **200**，`image/png`，Chromium 解码尺寸 **240×120**；第二页两张图均验证解码成功。无外部图片请求。
- 演讲者备注按所属页独立查看；空白页与 chart warning 可见；损坏文件返回 422。
- 用户点击“确认创建课程”后，API 读回课程状态 **active**。测试结束删除 QA 课程，隔离 API/Vite 端口均关闭，Job Object 活动进程为 **0**。
- 浏览器 console 只有既存的 `/favicon.ico` 404，已在结果 JSON 明确归类为本轮范围外的既存问题；没有页面 JS 错误。

### AI 验收边界

没有读取/使用 API Key，也没有调用真实模型。本轮验证了服务端知识点正文包含幻灯片页码、备注标签、站内图片 ID 和“未进行图像识别”边界；图片按当前知识点来源优先加入有限素材 allowlist。**这不等于真实 AI 已经读取 PPTX、正确讲授或理解图片**。真实 AI PPTX 教学验收未完成，不能伪报通过；并且 P1.7 E 四学科真实模型验收仍按原状态未完成。

## 4. 主要文件清单

**新增实现/测试/QA：**

- `apps/api/app/services/pptx_package.py`、`apps/api/app/services/pptx_parser.py`
- `apps/api/tests/test_pptx_parser.py`、`apps/api/tests/test_pptx_import.py`
- `apps/web/src/components/PptxSlidePreview.vue`、`apps/web/src/__tests__/pptx.test.mjs`
- `docs/qa/fixtures/pptx/`（3 个合成有效课件、1 个损坏包、生成脚本和说明）
- `docs/qa/p22_pptx_ui.py`、`docs/qa/p22-evidence/` 和 `docs/qa/p22-*` 验收日志/结果
- `docs/superpowers/specs/2026-11-30-p22-pptx-design.md`、`docs/superpowers/plans/2026-11-30-p22-pptx.md`

**修改：** API 上传描述/文件类型/MIME/安全配置/课程导入和材料关联/来源快照投影/教学提示素材白名单；前端 source types、API 类型、来源预览、导入页与支持格式标签；QA 的隔离 runner；README、PRD、架构、数据库和开发计划文档。

用户提供的 `plan/P2.1 Word 文档解析实施任务.md` 与 `plan/P2.2 PowerPoint（PPTX）演示文稿解析实施任务书.md` 保持原样。

## 5. 已知限制与风险

- 仅支持 `.pptx` OOXML，不支持 `.ppt`、密码保护/加密文稿。
- 不做像素级 PowerPoint 渲染；shape 原 XML 顺序和坐标被保留，但不能保证视觉阅读顺序等同 PowerPoint。
- 图表内部序列、SmartArt、组合对象等不完整提取；给出逐页警告，不把未解析对象写成已知教材事实。扫描图片没有 OCR。
- 图片只是安全识别/提取/素材展示；不做 OCR、图表语义提取或 AI 视觉理解。图片流浏览器解码验收使用了有效 PNG fixture，不意味着每种图片编码/复杂扩展都已在所有浏览器覆盖。
- SQLite 与素材文件系统不具备断电级跨系统原子性；复用现有写入补偿机制，但无新增崩溃恢复清理器。
- 本机仍报告既有 favicon 404、AnyIO deprecation 和大 JS chunk 提示；均非本任务新增功能阻塞项。

## 6. 阶段结束

本交付停止于 P2.2。等待负责人验收；**没有开始 P2.3（PDF 深度解析与 OCR）**。
