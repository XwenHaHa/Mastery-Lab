# 全局隐私遮罩

更新日期：2026-12-03。

## 问题与范围

旧实现将 `PrivacyShield` 及其快捷键监听挂在 `AppShell` 中。首页、课程列表、设置等共享布局内可用，但 Classroom、登录、初始化、404 等独立路由没有该组件；离开 AppShell 时监听也被卸载。此前「整个窗口」的文案与实际路由覆盖不一致。

本次仅修复前端覆盖范围与入口，不修改后端、用户课程、学习记录、解析或模型配置。

## 实现

- `App.vue` 在路由视图外挂载唯一 `PrivacyShield`，生命周期不再依赖任何页面布局。
- `PrivacyShield.vue` 通过 `Teleport` 挂到 `body`，使用全视口 fixed 层和高于应用弹窗/图片查看器的层级。普通页、课堂、登录及其他路由共用同一开关和监听。
- `PrivacyToggle.vue` 为普通顶部栏和 Classroom 顶部复用同一个开关，提供可访问名称、按下状态和快捷键提示。登录等独立页面可直接使用快捷键。
- 沿用现有本机 localStorage 偏好（开关、快捷键、移入查看），不增加网络写入。刷新保持开关；切路由不重建遮罩。
- 临时查看在路由变化、失焦、页面可见性变化、偏好变化时复位；开启隐私遮罩后不会让下一页沿用透明状态。
- 全局快捷键与遮罩启用时的 Esc 在捕获阶段处理，恢复遮罩不会同时关闭下层弹窗/原图。
- 恢复显示使用快捷键、Esc 或「显示内容」按钮；背景点击不再解除。底部控制栏始终可见，关闭「移入临时查看」只更改该偏好，不关闭遮罩。

边界：这是应用页面内的防窥视觉层，不是系统锁屏，不覆盖浏览器工具栏/其他窗口，也不移除 DOM 中的数据或暂停后台模型请求。真正退出账号或暂停教学仍需相应操作。「移入临时查看」是用户主动开启的例外。

## 实际回归验证

所有浏览器测试使用隔离临时 SQLite、合成教材、临时账号及独立 FastAPI/Vite 端口。未读取/修改日常数据库，未调用真实模型，结束后只终止测试自己启动的服务。

### RED → GREEN

运行命令：

```powershell
apps/api/.venv/Scripts/python.exe docs/qa/privacy_shield_browser.py
```

修复前 `.tmp-privacy-global-red.log`：直接进入 Classroom 后按默认快捷键，遮罩数量应为 1，实际为 0。

修复后 `.tmp-privacy-global-browser.log`：7 组通过，`pageErrors=[]`、`modelRequests=[]`：

1. 直接打开 Classroom，快捷键和课堂按钮均可遮挡/恢复。
2. PDF 放大层（测试故意提升其 z-index 至 100000）上方仍完整遮挡；Esc 不误关下层原图。
3. 真实 PDF 页面筛选弹窗可被遮挡；恢复后保留弹窗。
4. 首页、课程列表、导入、学习记录、薄弱点、模型、设置、修改密码、用户管理、404、课堂共 11 个路由 SPA 往返，保持同一个遮罩 DOM；课堂刷新保持状态，快捷键只切换一次。
5. 设置中改为 Ctrl + Shift + X 后，独立课堂和刷新后均有效，旧快捷键不再触发。
6. 移入查看在切路由/失焦后复位，1440×900、1280×720、390×844 均覆盖全视口；九点命中测试确认遮罩在最上层。
7. 未登录页同样支持快捷键、刷新保持与恢复。

本轮原始结果和截图目录：`%TEMP%/mastery-pdf-browser-8xtafseh/`，包括 `privacy-result.json`、`privacy-over-pdf.png`、`privacy-mobile.png`。桌面/窄屏遮罩截图已人工查看。

### 其他回归

```powershell
cd apps/web
node --test --test-concurrency=1 src/__tests__/*.test.mjs
npm.cmd run build
# 返回项目根目录
cd ../..
apps/api/.venv/Scripts/python.exe docs/qa/pdf_classroom_browser.py
```

- `.tmp-privacy-global-tests.log`：35 个前端测试通过、0 失败。
- `.tmp-privacy-global-build.log`：类型检查与生产构建成功。仍有既有的部分 chunk 大于 500 kB 提示，不是构建失败。
- `.tmp-privacy-global-pdf-regression.log`：既有 8 组 PDF/导入易用性用例通过，`pageErrors=[]`、真实模型调用为 0。
- PDF 回归产物：`%TEMP%/mastery-pdf-browser-8mcsyye6/`；课堂顶部新增按钮截图已人工查看。
- 本次独立审查服务因限流未返回审查结论；没有把它算作通过。已进行本地 diff 检查与上述实际回归。

测试产物位于临时目录/忽略的本地日志中，不提交私有教材或真实账号凭据。本轮无需后端迁移、重启或重新导入课程。


## 后续修复：临时查看的关闭操作（2026-12-03）

### 根因与行为调整

先前 `.shield.is-peeking { opacity: 0 }` 把开关连同整个根遮罩一起变透明，而根节点绑定 `click → reveal()`。用户想找回并关闭临时查看时容易解除整个遮罩。

本次修复：

- 分离 `.shield-backdrop`、提示卡和 `.shield-controls`：只淡出背景和提示卡，底部控制栏保持可见且可点击。
- 鼠标进入控制栏、键盘聚焦控制栏即恢复遮挡；开关始终在固定位置。
- 关闭「移入临时查看」保持 `enabled=true`、写入 `peekOnHover=false`；刷新后仍保持这两个偏好。
- 移除背景解除行为，临时查看时背景点击也不会穿透到底层页面。完整解除需要显式「显示内容」、快捷键或 Esc。
- 仅鼠标指针可触发移入查看；触屏点按不被当作悬停。取消待触发的 140 ms 查看计时器，避免刚返回控制栏又变透明。
- 更新设置页与 README，区分「停止临时查看」和「解除遮罩」。

### 实际验证

- RED：`.tmp-privacy-peek-red.log`，真实浏览器开启临时查看后，关闭开关的祖先链有效透明度为 `0`（预期 `1`），复现不可见控制。
- GREEN：`.tmp-privacy-peek-browser.log`，9 组浏览器验证通过，`pageErrors=[]`、`modelRequests=[]`。
  - 保留前轮 7 组全局/跨路由/弹窗/PDF 大图/快捷键验证。
  - 新增开关在查看时有效透明度为 1、背景不解除/不穿透、关闭只恢复遮挡、刷新保持、Space 键操作、取消待触发计时器、窄屏可操作、触摸指针不触发查看。
  - 使用独立 `has_touch=True, is_mobile=True` 的浏览器上下文做真实触屏模拟点按：开关能开能关，背景触摸不解除，显示内容按钮可以解除。不是物理手机测试。
- `.tmp-privacy-peek-tests.log`：35 个前端测试通过。
- `.tmp-privacy-peek-build.log`：类型检查与生产构建成功；仍有既有的大 chunk 提示。
- 最新结果与截图：`%TEMP%/mastery-pdf-browser-vhptlxgq/`，包含 `privacy-result.json`、`privacy-controls-1440.png`、`privacy-controls-390.png`、`privacy-peeking-controls.png` 等。相同布局的首轮 GREEN 产物在 `%TEMP%/mastery-pdf-browser-gtegor2c/`，已人工检查临时查看和窄屏控制栏截图。

本轮未修改后端、用户课程或模型配置，未调用真实模型。测试仍使用独立临时数据和服务，不要求用户重启或重新导入课程。

运行态核验：当前 `127.0.0.1:5173` 返回新控制栏/独立背景组件及更新后的设置文案，组件请求与代理健康检查均为 200，证据为 `.tmp-privacy-peek-runtime.json`。原服务未重启，刷新页面即可载入本轮修复。

独立只读复核未发现本轮产品修复的阻断问题；指出触屏测试缺少第一次点击确实开启的中间态断言。已补上首次 `aria-checked=true` 与关闭后 `false` 的断言并重新运行，9 组浏览器验证全部通过。
