# 课堂收起与专注讲课

日期：2026-12-04。范围：现有课堂的前端布局；不改后端协议、数据库、教材或教学规则，不新增依赖。

## 使用方法

| 操作 | 入口与结果 |
| --- | --- |
| 收起课程目录 | 目录左栏顶部的折叠图标；收起后讲课区左上角保留「展开课程目录」按钮，正文占用释放的宽度。 |
| 收起消息输入区 | 输入区右上角「收起输入区」；普通模式保留紧凑的「向老师提问 / 回答老师的问题」入口、草稿提示和必要的停止生成按钮。 |
| 专注讲课 | 讲课区右上角「专注讲课」；隐藏目录、教材原页、学习信息、完整教学流程和输入区，让正文使用网页视口。正文限宽居中，避免大屏上一行过长。 |
| 专注中互动 | 顶部保留当前知识点、允许的主要推进操作、提问/回答、隐私遮罩和退出。可临时展开输入区；生成中仍可停止。教学动作遵守既有 allowedActions 与禁用规则，不跳过待回答状态。 |
| 恢复布局 | 点击「退出专注」或按 Esc。恢复进入前面板开关；专注中临时展开/收起输入区不会覆盖正常模式偏好。 |

这是**网页内专注模式**，不调用浏览器 Fullscreen API，不隐藏浏览器标签页或地址栏；如需浏览器级全屏可另用浏览器自身功能。

### 状态与键盘行为

- 收起时保留输入区、学习活动编辑器与已打开 PDF 的 DOM，不清空草稿或重置 PDF 页码。原页首次仍惰性加载，不因新增功能提前请求图片。
- 进出专注时尽量把当前阅读的正文块保持在相同可视位置；继续往下阅读后，退出不会回到最初进入时的旧位置。适配桌面左右分栏和窄屏上下排列 PDF 时不同的滚动容器。
- 收起/展开按钮有可访问名称与展开状态，操作后恢复到相应按钮或输入框的键盘焦点。
- Esc 优先交给隐私遮罩、可见弹窗、图片预览或下拉选择层；输入法组合输入时不处理退出。
- 布局切换不新增教学动作请求，不取消正在进行的 SSE。原有草稿自动保存、学习心跳继续沿用，不能将其理解为页面不再产生任何网络请求。
- 本次不增加布局偏好持久化。刷新/重新进入课堂后按窗口宽度恢复默认布局；草稿续学仍使用原有机制。

## 实现文件

- `apps/web/src/composables/useClassroomLayout.ts`：普通面板开关与专注临时状态分离，计算实际可见性。
- `apps/web/src/views/ClassroomView.vue`：控件、视口布局、阅读锚点、键盘焦点和 Esc 生命周期。
- `apps/web/src/components/TeachingFlowPanel.vue`：复用已有教学动作规则的 compact 视图。
- `apps/web/src/__tests__/classroomLayout.test.mjs`：六项布局状态单元测试。
- `docs/qa/classroom_focus_browser.py`：隔离浏览器回归，支持开发版与 `--built` 生产产物。

## 复现验证

在项目根目录运行；前后端开发依赖、Python Playwright、Chrome 及现有 PDF 测试依赖需已安装。无需先停掉日常使用的服务，脚本使用独立临时目录、SQLite 和随机端口。

```powershell
$env:PYTHONIOENCODING = 'utf-8'
node --test --test-concurrency=1 apps/web/src/__tests__/*.test.mjs
npm.cmd --prefix apps/web run typecheck
npm.cmd --prefix apps/web run build
apps/api/.venv/Scripts/python.exe docs/qa/classroom_focus_browser.py
apps/api/.venv/Scripts/python.exe docs/qa/classroom_focus_browser.py --built
apps/api/.venv/Scripts/python.exe docs/qa/pdf_classroom_browser.py
apps/api/.venv/Scripts/python.exe docs/qa/classroom_http_browser.py --built
git diff --check
```

### 本次实际结果

| 检查 | 结果 |
| --- | --- |
| 全量前端 Node 测试 | **46 通过，0 失败**，含新增布局状态测试 6 项。 |
| TypeScript / vue-tsc | 通过，退出码 0。 |
| Vite 生产构建 | 通过，退出码 0；仍有压缩后 chunk 超过 500 kB 的提醒，主包约 1.11 MB，未将警告隐藏或当作已解决。 |
| 专注模式浏览器回归（开发版） | **11/11**，`pageErrors: []`。 |
| 专注模式浏览器回归（构建版） | **11/11**，`pageErrors: []`。 |
| 原有 PDF 课堂浏览器回归 | **8/8**，`pageErrors: []`。 |
| 原有课堂 HTTP 浏览器回归（构建版） | **8/8**，`pageErrors: []`。 |
| 差异格式检查 | `git diff --check` 通过。 |

新浏览器脚本覆盖：

1. 桌面目录收起不留空白列，能重新打开并恢复焦点。
2. 输入区收起释放高度，保留同一 textarea、草稿与焦点。
3. 专注占用网页视口、隐藏干扰面板，正文行宽与阅读锚点正常。
4. 隐私遮罩优先处理 Esc；退出恢复原面板、PDF 第 3 页与草稿，布局操作不新增教学动作。
5. 820 px 窄屏打开 PDF 时，切换滚动容器仍保持当前阅读锚点，退出不回跳。
6. 真实 PAUSE/RESUME 接口与专注中的允许操作一致，不绕过教学限制。
7. 原先收起的面板在退出专注后仍收起。
8. CONTINUE/ASK 走真实 API 和 SSE；布局不打断流，停止生成按钮始终可达。
9. 1440×900 浅色、1920×1080 深色、820×900 与 390×844 窗口无横向溢出，退出入口可见。
10. 等待回答时保留回答入口及同一学习活动输入框，不清空未提交答案。
11. 窄屏在讲解下方阅读 PDF 时，持续的 SSE 输出不会把用户拉回讲解末尾。

其中等待回答状态使用浏览器拦截的确定性教学夹具，只验证真实 ActivityRenderer 的可见性和挂载状态；不声称该夹具验证了后端教学状态迁移。

### 日志与截图

根目录本地日志（按仓库规则忽略，不纳入版本控制）：

- `.tmp-classroom-focus-web-tests.log`
- `.tmp-classroom-focus-typecheck.log`
- `.tmp-classroom-focus-build.log`
- `.tmp-classroom-focus-browser-green.log`
- `.tmp-classroom-focus-browser-built.log`
- `.tmp-classroom-focus-pdf-regression.log`
- `.tmp-classroom-focus-http-regression.log`

新增测试先观察到失败再实现/修复；保留 `.tmp-classroom-focus-unit-red.log`、`.tmp-classroom-focus-browser-red.log`、`.tmp-classroom-focus-keyboard-red.log` 、`.tmp-classroom-focus-narrow-red.log` 与 `.tmp-classroom-focus-pdf-stream-red.log`。窄屏锚点测试复现了窄屏打开 PDF 时读取了错误滚动容器，导致进入专注后正文跳动的问题，已增加回归并修复。独立只读代码复核另指出共享滚动容器将负向距离误判为接近讲解底部；已用真实浏览器复现 PDF 阅读被流式输出拉回的问题，修正距离判断后开发版与构建版均通过。

构建版截图与 `focus-result.json` 已复制到本地 `docs/review/classroom-focus/`（该目录已被仓库规则忽略）。包含 `focus-before.png`、`focus-1440-light.png`、`focus-1920-dark.png`、`focus-820.png`、`focus-390.png`；内容都是合成教材和模拟讲解。每次重跑还会输出新的临时 artifacts 路径，保留该次服务日志与图片。

## 验证边界与发布

- 浏览器访问真实 Vue 页面、FastAPI 与隔离 SQLite；模型是回环地址模拟网关，`realModelCalls: 0`。没有调用用户真实模型，没有读写用户课程数据库；不将本次测试作为真实模型质量或上游可用性验收。
- 测试仅关闭自己启动的服务，保留原有 5173 / 8000 服务。已生成本地 `apps/web/dist`，没有提交 Git 或发布到远程站点。
- 本地开发页面刷新后可使用；如果访问的是线上静态站点，需要将更新后的完整前端构建产物发布后再刷新，单独重启后端不会出现新按钮。
- 未改动原有教学阶段推进、历史持久化、付费模型设置或后端权限逻辑。尚未做浏览器级真全屏与跨刷新布局偏好保存，它们不属于本次确认范围。
