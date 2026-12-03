# Classroom 普通 HTTP 下无讲解 / 无回复修复

日期：2026-12-03。范围：前端请求准备兼容性；不迁移数据库、不更改模型配置、不重新导入课程。

## 根因与证据

- 原 `ClassroomView.vue` 在所有教学动作（START、ASK、PAUSE 等）发送前，直接执行 `crypto.randomUUID()`；该调用不在 API 错误处理范围内。
- 本轮只读检查公网入口及公开 JS，实际课堂文件 `ClassroomView-8Mjb_hnm.js` 也包含这处调用。没有登录或修改线上数据，没有调用线上模型。
- 隔离 Chrome 用 `mastery-http.test` 映射至回环测试服务；这是普通 HTTP、不属于 localhost 安全上下文。未通过开关禁用浏览器安全限制，也未用模拟删除 randomUUID 代替 HTTP 复现。
- 修复前实际输出：

```text
HTTP capabilities: {'secure': False, 'randomUUID': 'undefined', 'getRandomValues': 'function'}
pageErrors: ["crypto.randomUUID is not a function"]
actions: []
```

页面停在「待开始、0 条消息」，与报告症状一致。错误发生在请求发出前，因此不能用「模型已配置」或「API 健康检查成功」排除它；只测 localhost 也无法覆盖这个场景。

## 实现

- `apps/web/src/utils/requestId.ts`：可用时使用原生 randomUUID；否则用 getRandomValues 生成符合后端 UUID 校验的 v4 编号。保留安全随机数，不使用时间戳或 Math.random 降级。
- `ClassroomView.vue`：统一使用该工具，捕获请求准备异常，显示可访问的错误提示，并通过现有失败恢复逻辑保留草稿，避免未处理 Promise 导致静默无响应；控制动作重新发送时清除旧错误，避免已成功暂停/恢复却还显示失败。
- 无新依赖，无服务端协议或数据库变化；自动开始的教学时机、收费模型调用次数和教学状态机规则保持不变。

## 验证

在项目根目录运行（Python 环境需已有 Playwright、Chrome 及 PDF 测试依赖）：

```powershell
cd apps/web
node --test --test-concurrency=1 src/__tests__/*.test.mjs
npm run build
cd ../..
apps/api/.venv/Scripts/python.exe docs/qa/classroom_http_browser.py
apps/api/.venv/Scripts/python.exe docs/qa/classroom_http_browser.py --built
```

`--built` 使用已生成的 dist，通过 Vite preview 提供静态文件和同源 API 代理，不是开发态源码测试。脚本复用合成 PDF、临时账号/SQLite 与回环模拟模型；不读写用户数据库、不调用收费服务。仅关闭脚本自己启动的服务；日志与截图保留在输出的临时目录。

本轮结果：

- 前端测试 **40/40**，其中新增请求编号测试 **5/5**（原生方法/调用绑定、HTTP 降级格式、2000 个编号无重复、缺少随机数源、随机数源异常）。
- TypeScript 类型检查与 Vite 生产构建通过；仍有已有的大包超过 500 kB 提醒，不是构建失败。
- 开发态及生产产物的真实浏览器验收 **8/8**：
  1. 非安全 HTTP 下，有模型的新知识点自动讲解。
  2. 发送问题收到 SSE 回复，历史可恢复。
  3. 暂停/继续正常，刷新不重复生成。
  4. 请求准备同步异常有提示、草稿保留、可重发。
  5. HTTP 502 有提示、草稿保留、忙碌状态释放。
  6. 自动开始失败后，点击「开始当前步骤」可恢复。
  7. localhost 安全上下文的原生 UUID 路径也正常。
  8. 暂停动作准备失败可重试，成功后旧错误提示消失。
- 生产产物验收：`pageErrors: []`，10 个教学动作/控制请求，所有 requestId 为不同 UUID v4；通过 API 检查持久化回复均为 completed、无错误，且包含模拟回复的完整结尾，不以「出现了部分文本」冒充生成成功。

本地运行日志：`.tmp-classroom-http-red.log`（原始复现）、`.tmp-classroom-control-red.log`（控制重试旧提示复现）、`.tmp-classroom-web-tests.log`、`.tmp-classroom-build.log`、`.tmp-classroom-http-green.log`、`.tmp-classroom-http-built.log`。日志按仓库规则忽略，不纳入版本控制。

模拟模型仅验证应用请求/回复链路，不等于用户真实模型的鉴权、额度、模型名或网关流式能力已验证。

## 线上如何生效

**本轮仅完成本地修复和隔离验证，未提交、推送或发布公网实例。只刷新旧页面、只重启后端，都不会把本地前端修改带到线上。**

根据仓库当前部署记录，线上 nginx 读取 `/opt/mastery-lab/apps/web/dist/`，Jenkins 从服务器本地 Git 镜像检出 main。实际任务配置若已调整，以运行配置为准。

1. 将本次改动提交并同步到 Jenkins **实际检出的仓库/镜像**；核对构建日志的 commit，不要只确认工作区或远端存在新文件。
2. 执行现有 Jenkins 发布流程，必须重新构建前端，并把完整 `apps/web/dist/`（index.html 和 assets 一起）发布到站点目录。仅改 `.vue` 源码、仅执行 `systemctl restart mastery-lab` 不足以更新网页。
3. 对本次纯前端修复，无需数据库迁移、清空学习数据或重新配置模型；已有流水线若会重启后端，可沿用。若 nginx 路径/配置未变，不需要为了静态文件内容更新单独重载配置。
4. 发布完成后关闭旧课堂标签页重新打开，或 `Ctrl+F5` 强制刷新。用 Network 确认页面加载了新 JS，而不是旧入口引用的资源；不要仅凭 health=200 判定课堂已修复。
5. 用已有模型实际进入「待开始」知识点：应发出 `/api/v1/classroom/sessions/{id}/teaching/actions` 的 START 请求；输入问题应发出 ASK 请求，并显示回复或明确错误。这一步会调用真实模型，需由用户在自己的账号下验证。

若更新后仍失败，提供 Console 错误、该教学请求的 HTTP 状态和页面错误提示即可；不要发送 API Key、Cookie 或完整 Authorization 头。真实上游服务若有鉴权/配额/SSE 问题，需要根据新出现的错误另行排查。本修复兼容普通 HTTP，但公网仍建议通过 HTTPS 提供访问。
