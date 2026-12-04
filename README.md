# Mastery Lab

本地优先、面向公众分发的 **通用型 AI 互动教学平台**。用户导入 Markdown / PDF / DOCX / PPTX 教材，AI 按知识点主动讲解、演示，再一次提出一个问题，依据学生回答推进学习。面向编程、数学、语言、理论与实践知识，不以编程为唯一中心。

当前进度：**P2.2 PPTX 已实现，测试与边界见 `docs/P22_DELIVERY_REPORT.md`；P2.1 DOCX 证据见 `docs/P21_DELIVERY_REPORT.md`**。P0–P1.6 已有实现；**P1.7 A–D 已实现并通过本地回归，E 四学科真实模型验收尚未完成**。实际完成度、测试结果与真实模型阻塞见 `docs/P17_DELIVERY_REPORT.md`，活动支持边界见 `docs/P17_ACTIVITIES.md`。网页代码编辑器、实际代码执行、终端与实操交付物仍未实现，不把文本回答当作代码运行或实操证据。

P2.2 增加 PPTX 逐页解析、图片/表格/备注来源预览和课程教学归因，schema 仍为 9；该次 PPTX 验收未调用真实 AI。后续 PDF 本地 OCR 与扫描教材修复见 `docs/P23_DELIVERY_REPORT.md`、`docs/PDF_SCAN_IMPORT_FIX.md`。

新教学进度默认采用 v2 八阶段；已有 v1 六阶段会话保持原版本。数据库仍为 schema 9。十四类协议并不代表十四类所有交互都支持：录音、人工批改、实操交付物明确禁用；图像/音频/视频只供浏览器预览，模型当前只接收文件名与文字说明，不宣称已观看或听取素材。

---

## 1. 环境要求

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Windows | 10 / 11 | 首版目标系统，密钥加密依赖 Windows DPAPI |
| Node.js | ≥ 18（实测 v22.18.0） | 运行前端 |
| pnpm / npm | pnpm ≥ 8（实测 10.34.5），或 npm | 安装前端依赖，脚本会自动选择 |
| Python | ≥ 3.11（实测 3.13.1） | 运行后端 |

默认端口：后端 `127.0.0.1:8000`，前端 `127.0.0.1:5173`。需要的任一端口被占用时启动脚本会报错，
不会静默换端口，避免出现「页面打不开但不确定连到哪」的情况。

## 2. 第一次运行

```powershell
# 在刚克隆的项目根目录执行以下命令

# 可选：先确认工具链与端口状态
powershell -ExecutionPolicy Bypass -File scripts\check-env.ps1

# 一键启动（自动创建 apps\api\.venv、安装依赖、等待健康检查后启动前端）
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1
```

启动成功后：

- 页面：<http://127.0.0.1:5173/>
- Swagger 文档：<http://127.0.0.1:8000/docs>
- 日志：`data\run\api.log`、`data\run\api.err.log`、`data\run\web.log`、`data\run\web.err.log`
- 进程号：`data\run\api.pid`、`data\run\web.pid`

停止：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\stop.ps1
```

### 首次初始化管理员

首版为邀请制，不开放公开注册。首次部署时，推荐先配置一次性初始化口令，然后通过首次访问网页创建首个管理员；CLI 方式保留作为运维备用：

网页初始化不可用时，可在服务器使用下面的 CLI 备用方式：
```powershell
Set-Location apps\api
.venv\Scripts\python.exe -m app.cli create-admin --email you@example.com
```

命令会交互式提示输入至少 12 个字符的密码，不会将密码显示在屏幕或命令历史中。初始化时，现有数据库及教材归属首位管理员；请先备份 `data/` 并确认数据归属。启动页面后使用该邮箱登录。管理员可在「用户管理」创建邀请账号、重置临时密码或停用账号；临时密码只返回一次，首次登录需要更改。首位管理员也可直接通过首次访问时的网页创建。先在服务器设置 `MASTERY_LAB_AUTH_SETUP_TOKEN`（至少 32 个字符），创建后从 `.env` 移除并重启。可用 `python -c "import secrets; print(secrets.token_urlsafe(32))"` 生成口令。

默认登录 Cookie 为 `HttpOnly` 与 `SameSite=Lax`。本地 HTTP 开发默认关闭 `Secure`。**通过 HTTPS 部署前，必须配置 `MASTERY_LAB_AUTH_COOKIE_SECURE=true` 并使用同源访问。** 写请求有 CSRF 校验；错误登录有持久化节流；Swagger/OpenAPI 仅管理员可访问。未登录的健康检查不包含服务器路径。

认证新增 `argon2-cffi==25.1.0` 运行依赖与 schema 13 增量迁移。更新旧数据库前备份数据库及全部教材/素材；初始化管理员时会将旧的未归属数据幂等地迁给管理员。部署建议见 `docs/DEPLOYMENT_VOLCENGINE.md`，验收范围见 `docs/superpowers/specs/2026-12-02-invite-only-auth-design.md`。

**已有旧库时先备份再升级。** 当前后端启动会执行增量迁移（P1.3=4、P1.4=5、P1.5=6、P1.6=9；P1.7/P2.1 保持 9），只新增表/列，不删除用户课程与对话。要与日常实例并行，请在项目根目录另开 PowerShell，使用独立目录和端口（每个数据目录只启动一套服务）：

```powershell
$env:MASTERY_LAB_DATA_DIR = Join-Path $PWD 'data\qa-p0-20261118'
$env:MASTERY_LAB_DATABASE_URL = 'sqlite:///' + ((Join-Path $env:MASTERY_LAB_DATA_DIR 'mastery_lab.db') -replace '\\','/')
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\dev.ps1 -ApiPort 18080 -WebPort 15173
# 浏览器：http://127.0.0.1:15173/ ；Swagger：http://127.0.0.1:18080/docs
# 停止此实例（保留以上环境变量）：
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\stop.ps1
```

启动记录及日志在所选数据目录的 `run/`。停止脚本只根据该目录中匹配的 PID 和启动时间结束进程，不按端口猜测归属。P0 验收证据见 `docs/TEST_REPORT_P0.md`。

### 全局隐私遮罩

在应用内任意页面（包括独立 Classroom、登录页）按 `Ctrl + Shift + H`，或点击普通页面/课堂顶部的「眼睛」按钮，即可盖住整个页面窗口，包括侧栏、弹窗和 PDF 放大图。再按快捷键、`Esc` 或点击「显示内容」恢复；切换页面、刷新仍保留遮罩开关。快捷键可在「设置 → 隐私遮罩」调整。

「移入临时查看」默认关闭；开启后鼠标移到页面中间会暂时显示，移到边缘或底部控制栏、切换页面或窗口失焦时重新盖住。**底部控制栏始终可见：关掉「移入临时查看」只停止临时查看，遮罩仍保持开启。** 点击背景不会解除遮罩；需要完整恢复时使用「显示内容」、快捷键或 `Esc`。触屏点按不会触发鼠标移入查看。该功能是本地视觉遮挡，不是锁屏、数据加密或暂停 AI 请求。实现及回归记录见 `docs/PRIVACY_SHIELD.md`。

## 3. 配置模型

1. 打开页面 → 左侧「模型配置」→「新建配置」。
2. 填写：配置名称、API Base URL（如 `https://api.deepseek.com/v1`）、模型名称（如 `deepseek-chat`）、API Key。
3. 点「测试连接」——会真的向该地址发一次 `/chat/completions` 请求，成功才提示可用。
4. 保存。Windows 下经 DPAPI 加密入库，浏览器之后只看到固定掩码 `****`。若修改 Base URL，须重新填写新地址的密钥才能测试或保存；未保存的草稿测试不会覆盖已保存参数的结果。远端提供商请使用 HTTPS，不要通过远程明文 HTTP 发送密钥。

**迁移到另一台设备或服务器：** 在源账号的「模型配置」点击「导出 JSON」。下载的 `mastery-lab-models.json` 只包含配置名称、Base URL、模型名称和来源默认标记，不含 API Key、密文或连接测试记录。在目标账号点击「导入 JSON」，核对预览中的接口地址，为每个待新增模型重新填写对应的 API Key，然后点击「确认导入」。只向可信地址填写密钥；不要在名称或 URL 中嵌入凭据。

同名配置（包括文件内重复项）会跳过，不改动目标账号已有的密钥和默认模型。目标账号尚无配置时，优先使用文件中标为默认的模型，否则使用第一项。取消预览不会写入；确认后按项保存，中途失败时可重试剩余项。文件须为版本 1 的 UTF-8 JSON，不超过 1 MiB；带账号密码、查询参数或片段的 Base URL 不支持迁移。

支持多个配置，但同一时间只有一个「默认模型」。P1.1 的教材解析是纯本地的确定性解析，**不依赖任何模型**。

## 4. 导入教材与课程中心

1. 左侧「课程中心」→「导入教材」。
2. 拖入或选择文件：Markdown（`.md` / `.markdown` / `.txt`）、PDF（`.pdf`）、Word（`.docx`）或 PowerPoint（`.pptx`），单个文件最大 20 MB。
3. 上传后自动解析，进入结构预览：
   - Markdown：`#` 作课程名、`##` 作章节、`###`–`######` 作知识点，代码围栏连同语言标识一起保留；
   - DOCX：保留标题层级、段落顺序、列表、合并/嵌套表格、内嵌图片、链接与必要格式；
   - PPTX：按原始顺序逐页保留标题、文本对象、位置、表格网格、图片素材及演讲者备注；图表/组合等未支持对象给出页级警告；解析预览不是 PowerPoint 像素级还原；
   - PDF：原生文字页支持「第 X 章/讲」「1.2 标题」等明确编号标题，并完整保留章节正文；不再把全大写短行、出版社和公式片段直接当作标题；
   - 扫描 PDF 使用本地 OCR；整页图片上只有少量文字、分享水印或页眉/页脚时仍执行整页 OCR（同时检查文字数量与空间分布）。扫描识别、复杂版式或无法可靠识别层级时，按原始页码生成章节与知识点，默认以文件名作为课程名；
   - 原页图片与原始文字层/OCR 结果保留用于核对。普通 OCR **不保证公式、上下标、图表关系与阅读顺序准确**；整份文件均无可用文字时返回 HTTP 422，不虚构正文。
4. 在预览页可以直接改名、删除章节/知识点、上下移动顺序、添加章节或知识点。
5. 导入预览底部的确认/取消操作栏常驻可见，长目录在中间独立滚动，无需滚到底。点「确认创建课程」才会写入正式课程（`status=active`）；点「取消导入」会删除草稿与已落盘的教材文件。

课程中心展示：课程名、课程简介、图标/教材来源、章节与知识点数量、学习进度、最近学习时间、创建时间，支持搜索与排序（最近学习 / 创建时间 / 最近更新），可编辑名称、简介与图标，可删除课程。

### 扫描 PDF 修复后的使用方式（2026-12-03）

已导入的草稿/课程不会自动重解析或覆盖。如果旧课程正文为空、漏识别或缺少原页快照，更新代码并重启后端后需重新导入原 PDF，先核对新草稿再确认课程。旧课程和学习进度保持不变，新旧课程不会自动合并。

**如果旧课程已经有完整的原页快照，只需使用下方页面筛选和课堂原页功能，不必为了筛选而重新导入。**

解析修复的验证记录与复现命令见 `docs/PDF_SCAN_IMPORT_FIX.md`。该修复解决漏识别、正文未写入知识点和错误章节切分，不代表已实现数学专用 OCR 或自动还原教材知识结构。

### PDF 原页、非教学页面筛选与主动识图（2026-12-03）

- **课堂看原图**：进入 PDF 课程的学习教室，原图面板默认收起；点击顶部「展开原页」才加载当前学习点对应的原始页图，点击「收起原页」恢复讲解区域。点击图片放大；跨页内容可翻页。OCR 文字仅作为折叠的辅助核对内容，加载失败有明确提示。
- **旧课程先预览、再保存**：课程详情 →「PDF 页面教学范围」→「预览 / 调整页面」→「填入建议（尚未保存）」→ 对照原图逐页检查 →「确认保存教学范围」。仅打开预览、填建议或关闭弹窗不会修改旧课。
- **新导入自动采用保守建议**：明确的封面、版权、目录、前言默认不参与教学；定义、例题、导读及无法判断的页面保留。修改页面类型不会自动改变教学开关，可独立调整。
- **排除不是删除**：原页、目录条目、知识点 ID、历史会话和学习记录保留，不重新排序。被排除的页不进入当前课堂导航和学习点/掌握统计，可随时恢复；历史事件及已发生的学习时长仍保留。
- **图片理解需要主动操作**：选择支持图片输入的模型，点击「结合原页讲解」才会发送当前页图片，可能产生 API 费用。成功结果保存到当前学习点，供后续教学参考；不会自动重写旧回答或推进学习阶段。单纯看原页不会触发识图请求；正常文字教学仍按原有流程调用教学模型。

这份 15 页高数教材的实测建议排除原 PDF 第 **1、2、3、4、6** 页；第 **5** 页是前言续页，因标题证据不足被保守保留，请手动核对后关闭教学。第 7–15 页保留。页码均为文件内原始页码，不是书内印刷页码；规则没有硬编码这组页码。

使用细节、最终测试结果和限制见 `docs/PDF_CLASSROOM_PAGES.md`。当前仍为逐页组织，不等于已提取出语义知识点；公式准确性和真实视觉模型效果尚未验收。

## 5. 课程详情、目录管理与学习状态

点课程行的「继续学习」进入课程详情（`/courses/{id}`）：

- 顶部是进度概览：加权进度、四种状态的数量、最近学习的 3 个知识点；
- 左侧是课程目录：章节可折叠，章节显示「知识点数 · 进度%」，侧栏支持章节与知识点的改名、上移/下移、增删；
- 右侧是阅读面板：显示知识点正文（Markdown 渲染，支持代码围栏、列表、表格、引用、链接），底部可「上一个/下一个」翻页；
- 阅读面板可手工切换「未学习 / 学习中 / 待复习」；完成状态需先在教室通过 VERIFY。状态保存后立即重算课程进度。

学习进度计算规则（代码在 `apps/api/app/services/learning.py`，前后端与文档统一）：

```
进度 = round(Σ 状态权重 / 知识点总数 × 100)
权重：未学习 0 · 学习中 0.4 · 待复习 0.7 · 已完成 1
```

知识点总数为 0 时进度为 0（空课程不算「已完成」）。章节进度用同一公式，只在章节内的知识点上计算。
PDF 设置教学范围后，以上当前进度的分子、分母均只计算参与教学的知识点；非教学目录条目仍保留供阅读和恢复。
掌握度（`mastery_level`）不参与计算，P1.2 不写该字段。

进入 AI 学习教室后，需通过本轮 VERIFY 学习验证才能更新完成状态，不能手工跳过验证。旧手工完成记录保留，但不作为教学验证证据；AI 仅生成讲解不会自动标记完成。

## 6. 常用命令

| 目的 | 命令 |
| --- | --- |
| 只启动后端 | `powershell -File scripts\start-api.ps1` |
| 只启动前端 | `powershell -File scripts\start-web.ps1` |
| 停止全部 | `powershell -File scripts\stop.ps1` |
| 强制重装后端依赖 | `powershell -File scripts\start-api.ps1 -Reinstall` |
| 前端类型检查 | `cd apps\web; pnpm run typecheck` |
| 前端生产构建 | `cd apps\web; pnpm run build` |
| 直接跑后端（调试） | `cd apps\api; .venv\Scripts\python.exe -m uvicorn app.main:app --reload` |
| P1.2 后端接口回归 | `python docs\qa\p12_api_check.py`（需后端已启动） |
| P1.2 UI 回归 + 截图 | `python docs\qa\p12_ui_flow.py`（需前后端已启动） |

## 7. 接口一览（P0 + P1.1 + P1.2）

P1.3 教室的 8 个接口及 SSE 事件见 `docs/API_CLASSROOM.md`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/health` | 健康检查（数据库、密钥方案、运行环境） |
| GET/POST | `/api/v1/models` | 模型配置列表 / 新建 |
| GET/PUT/DELETE | `/api/v1/models/{id}` | 模型配置详情 / 修改 / 删除 |
| POST | `/api/v1/models/test` | 连接测试（支持未保存的表单） |
| POST | `/api/v1/courses/upload` | 上传教材 → 解析为课程草稿 |
| GET | `/api/v1/courses?status=&q=&sort=` | 课程列表（`sort` 取 `updated`/`created`/`studied`） |
| GET | `/api/v1/courses/{id}` | 课程详情（章节 + 知识点目录，不含正文） |
| PATCH | `/api/v1/courses/{id}` | 修改课程名/简介/图标 |
| POST | `/api/v1/courses/{id}/confirm` | 确认创建正式课程 |
| DELETE | `/api/v1/courses/{id}` | 删除课程（级联章节/知识点/学习状态 + 清理教材文件） |
| GET | `/api/v1/courses/{id}/progress` | 学习进度总览（整体 + 分章节 + 最近学习） |
| GET | `/api/v1/courses/{id}/chapters` | 获取课程章节（含知识点摘要） |
| POST | `/api/v1/courses/{id}/chapters` | 新增章节 |
| PATCH | `/api/v1/courses/{id}/chapters/reorder` | 调整章节顺序（传全量 ID 排列） |
| PATCH/DELETE | `/api/v1/courses/{id}/chapters/{chapterId}` | 修改 / 删除章节（校验归属） |
| GET | `/api/v1/courses/{id}/knowledge-points?status=&q=` | 课程知识点平铺列表（可按状态过滤、搜索） |
| POST | `/api/v1/courses/{id}/chapters/{chapterId}/knowledge-points` | 新增知识点 |
| PATCH | `/api/v1/courses/{id}/chapters/{chapterId}/knowledge-points/reorder` | 调整知识点顺序 |
| PATCH/DELETE | `/api/v1/courses/{id}/knowledge-points/{pointId}` | 修改 / 删除知识点（校验归属） |
| PATCH | `/api/v1/courses/{id}/knowledge-points/{pointId}/status` | 更新知识点学习状态 |
| GET | `/api/v1/knowledge-points/{pointId}` | 知识点详情（正文 + 前后邻居） |
| PATCH | `/api/v1/courses/{id}/reorder` | 批量调整章节/知识点顺序（导入预览用） |

P1.1 的扁平路径（`/chapters/{id}`、`/knowledge-points/{id}`）继续保留给导入流程使用；
P1.2 的界面一律走带 `courseId` 的课程内路径，服务层会校验章节/知识点确实属于该课程。

## 8. 目录结构

```
Mastery Lab/
├── AGENTS.md                  # P0 任务书
├── README.md
├── plan/                      # 阶段任务书（P1.1 等）
├── apps/
│   ├── api/                   # FastAPI 后端
│   │   ├── app/
│   │   │   ├── main.py        # 应用装配：CORS、统一异常、访问日志
│   │   │   ├── core/          # 配置、统一响应、密钥加密
│   │   │   ├── db/            # 引擎、会话、ORM 模型（模型配置 + 课程三表）
│   │   │   ├── schemas/       # Pydantic 模型（对外 camelCase）
│   │   │   ├── services/      # 模型配置、教材存储、md/pdf/docx 解析、课程业务
│   │   │   └── api/v1/        # health · models · courses
│   │   ├── requirements.txt
│   │   └── .env.example
│   └── web/                   # Vue 3 + Vite 前端
│       ├── src/
│       │   ├── api/           # fetch 封装 + 上传进度（XHR）
│       │   ├── layouts/       # AppShell：侧栏 + 顶栏
│       │   ├── views/         # 概览 / 课程中心 / 导入 / 课程详情 / 模型配置 / 设置 / 404
│       │   ├── stores/        # theme · system · models · courses
│       │   └── styles/        # 设计令牌（深色默认 + 浅色）
│       └── vite.config.ts     # /api → 127.0.0.1:8000
├── runtime/runner/            # P2 代码沙箱占位（未实现）
├── data/                      # SQLite、密钥、上传、教材原文、运行日志
├── docs/                      # PRD / 架构 / 数据库 / 开发计划 / 审查图
└── scripts/                   # check-env · start-api · start-web · dev · stop
```

## 9. 数据与安全

- 所有数据都在本机 `data/` 目录；数据库 `data/mastery_lab.db`（SQLite，WAL）。
- 教材原文按 `data/courses/<随机目录>/source.<扩展名>` 保存，路径只存相对 `data/` 的形式，换机器可用。
- API Key 两种存储方案：Windows 上优先 **DPAPI**（`dpapi:v1:` 前缀，按当前 Windows 用户加密）；
  Windows 加密失败则拒绝保存，不自动降级；非 Windows 使用 **Fernet + 本地主密钥文件**（`data/secrets/master.key`）。旧 Fernet 密文仍支持读取。
- 模型接口不返回密钥字符，也不记录密钥。`apiKeyHint` 只返回 `****`，包括读取旧版记录时。
- 上传安全：只按扩展名白名单接收、单文件 20 MB 上限、文件名只取 basename 并过滤控制字符、
  读写路径必须落在 `data/courses` 内（防目录穿越）、PDF 校验 `%PDF` 魔数、文本校验编码。
- 服务默认只监听 `127.0.0.1`，不对局域网暴露。教材导入和解析在本地完成；使用 AI 教学时，会向用户选定的模型服务发送必要的教材文字、素材说明、对话与作答上下文，原始媒体文件当前不发送。

## 10. 当前未完成（不要误解为已完成）

- Monaco 编辑器、Python 代码执行沙箱、运行结果回传 —— P2（`runtime/runner` 仅占位）。
- 真实运行结果尚未进入教学上下文；v1 PAIR / VERIFY 与 v2 相关活动只有文字、结构化作答和代码示例，不是代码执行验证。
- 学习档案的 AI 学习画像/预测未开发；报告只展示统计事实。
- 课程进度仍按四态学习状态计算，掌握状态单独展示，二者不混为一个百分比。
- 扫描版 PDF 的 OCR —— 当前明确提示无法识别，不做伪解析。
- 后端开发测试使用 `apps/api/requirements-dev.txt` 中的 pytest；前端使用 Node test 与 Playwright，尚未引入 Vitest。P1.7 复现命令和证据分类见 `docs/P17_DELIVERY_REPORT.md`。
- 数据库迁移框架：目前只支持「新增表 / 新增列」，改现有列需要手工处理（见 `docs/DATABASE.md` 第 6 节）。
- 模型配置页的时间字段仍按 naive 本地时间显示（P0 遗留，课程相关接口已在 P1.2 修正为 UTC 带时区）。

更完整的范围、验收记录与风险见 `docs/` 目录：

- P1.1 端到端测试报告：`docs/TEST_REPORT_P1.1.md`（导入页 / Markdown / PDF / 结构编辑 / 课程创建的 8 张截图）。
- P1.2 端到端测试报告：`docs/TEST_REPORT_P1.2.md`（课程中心 / 课程详情 / 目录管理 / 学习状态，14 张截图在 `docs/review/p1-2/`）。

## 12. AI 学习教室（P1.3）

普通 HTTP 部署出现「模型已配置，但待开始 / 发消息无回复」时，排查与更新步骤见 `docs/CLASSROOM_HTTP_FIX.md`。本地修复需要重新构建并发布线上前端，单独重启后端不会更新静态页面。

1. 在模型配置中保存并测试可用模型。导入教材、确认创建课程。
2. 课程中心 → 课程详情 → 选择知识点 →「开始学习」。地址为 `/courses/:id/classroom?point=:pointId`。
3. 新知识点自动开始讲解；老师先解释概念、展示完整案例，再解释代码。代码仅展示，不在浏览器执行。
4. 在下方输入问题，Enter 发送、Shift+Enter 换行；也可使用「再讲一遍」「换个例子」等六个快捷入口。
5.「停止生成」会取消当前请求并保留内容；可继续提问或「重新生成」最后一个回答。刷新或切换知识点后恢复各自的历史。
6. 右侧可选择已保存模型；生成中不允许切模型。教学阶段由后端状态机推进，掌握状态由真实教学证据推导；手工四态学习状态仍可在课程详情调整。
7. 左侧目录顶部可「收起课程目录」，收起后从讲课区左上角的目录按钮重新展开。
8. 下方消息区域可「收起输入区」，保留紧凑提问入口；草稿和正在编辑的回答不会因收起而清空，生成中仍能停止。
9. 点击右上角「专注讲课」，只保留讲解正文和紧凑操作栏；需要时可临时提问/回答。点击「退出专注」或按 Esc 恢复原布局（隐私遮罩优先响应 Esc）。这是网页内最大化，不是浏览器 F11 全屏；用法与验收见 `docs/CLASSROOM_FOCUS.md`。

教材与记录保存在本机，但当前知识点节选和有限对话会发送到所选模型服务。推荐 HTTPS；HTTP 网关无法保证传输保密。密钥只在后端解密，错误不回显上游原文。单本机用户、单 Uvicorn worker，不提供云端账号隔离。

```powershell
# 根目录运行：离线逻辑测试，不访问真实模型，不修改用户数据库
apps\api\.venv\Scripts\python.exe docs\qa\p13_backend_test.py
node --test docs\qa\p13_frontend_test.mjs
npm --prefix apps/web run build

# 需服务已启动、有可用模型额度；会产生真实模型调用费用
apps\api\.venv\Scripts\python.exe docs\qa\p13_real_check.py --keep-course
# Python 环境需已有 playwright 和 Chromium
python docs\qa\p13_ui_flow.py
# 上游限流时可单独跑模拟交互验收，不能替代真实模型测试
python docs\qa\p13_ui_flow.py --mock
```

`--keep-course` 保留专用验收课程供 UI 使用；不传时脚本结束自动清理。UI 脚本仅操作该专用课程。验收结果、参数、截图索引和本轮文件清单见 `docs/TEST_REPORT_P1.3.md`。
- 可复跑脚本在 `docs/qa/`：`p12_api_check.py`（真实数据库 + HTTP 的 52 项断言）、`p12_ui_flow.py`（Playwright 全流程）。

## 13. 学习档案与断点续学（P1.5）

1. 左侧导航「学习档案」进入 `/learning`：总览、本周报告、课程进度、掌握分布、最近历史。
2. 「错题本」进入 `/learning/mistakes`：按课程/知识点/错误类型/状态筛选，点击查看完整上下文与每次发生历史。
3. 概览页「继续学习」回到上次未完成的知识点；等待回答时会恢复同一问题与未提交草稿。
4. 有效学习时长由教室心跳累计，页面隐藏、空闲、关闭浏览器与后端重启都不会虚增。
5. 掌握状态 6 态：未接触 / 已接触 / 理解中 / 引导练习 / 独立完成 / 需要复习；只由讲解、检查、陪练、验证等真实事件推进。

```powershell
# 隔离 SQLite + 真实 API；不访问真实模型
apps\api\.venv\Scripts\python.exe docs\qa\p15_backend_test.py
# 真实浏览器 + 真实构建前端 + 确定性本地网关；自动生成截图与结果 JSON
apps\api\.venv\Scripts\python.exe docs\qa\p15_ui_flow.py
```

截图与结果在 `docs/qa/p15-screenshots/`、`docs/qa/p15-ui-result.json`；交付说明见 `docs/P15_DELIVERY_REPORT.md`。


## DOCX 教材导入（P2.1）

已有项目升级后先更新后端依赖，再按第 2 节启动：

```powershell
apps\api\.venv\Scripts\python.exe -m pip install -r apps\api\requirements.txt
```

1. 打开「课程」→「导入教材」，选择 `.docx`（也继续支持 Markdown、TXT、带文本层 PDF）。
2. 检查解析警告、目录和来源预览；表格可查看合并与嵌套结构，图片按原位置显示。
3. 如需调整，编辑课程/章节/知识点名称，再「确认创建课程」。
4. 进入知识点可阅读/编辑正文，并打开来源预览核对原文。原始来源快照不因正文编辑而改变。
5. 无标题文档按原顺序生成；复杂编号/浮动布局/公式/对象会提示限制。DOCX 内扫描图片**不做 OCR**，图片引用**不代表模型已看懂图像**。

测试资料在 `docs/qa/fixtures/docx/`。本轮不修改数据库 schema，也不自动重导入旧课程。详细安全限额见 `apps/api/.env.example`。


## PPTX 教材导入（P2.2）

选择 `.pptx`（旧版 `.ppt` 不支持）。本地 OOXML reader 限制 ZIP 条目数、解压总量/单项、压缩比、XML 节点和幻灯片网格规模；拒绝路径逃逸、重复 ZIP 名、DTD/实体、含宏文件及不支持压缩方式。每页作为一个来源块和知识点，保留标题/文本、shape 顺序与 EMU 位置、表格网格/合并关系、图片引用位置及备注；同字节图片跨页去重并存入课程素材库。导入预览支持翻页、表格、图片及折叠备注，确认后才创建正式课程。

教学使用当前知识点投影和原始来源页码；图片提供站内素材 ID 与说明，不进行 OCR、图表语义提取或 AI 视觉理解。不能据此宣称模型已看懂图像。详细限制、测试日志及截图见 `docs/P22_DELIVERY_REPORT.md`。

## P3.1 图片理解

课程详情中的图片素材预览提供“讲解此图”和追问入口。用户需选择现有模型配置；后端将原图发送至该 OpenAI 兼容接口，按图片哈希、模型配置和提示词版本缓存衍生结果，并在原图不变的前提下展示文本讲解与经范围校验的模型估算区域。文本模型或不兼容视觉输入的服务会返回明确错误，不会伪装成图像分析。接口及数据结构见 `docs/P31_VISION_ARCHITECTURE.md`、`docs/P31_IMAGE_DATA_MODEL.md` 与 `docs/P31_TEST_REPORT.md`。
