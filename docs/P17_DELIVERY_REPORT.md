# P1.7 通用教学闭环交付记录

实现与测试日期：2026-11-23；交付证据复核：2026-11-25（核对已有记录与文档，并重跑只读配置检查，不表示全套测试当日重跑）。需求：`plan/P1.7 通用教学闭环完善.md`。
基线：`d747c70`；工作分支：`work/p17-teaching-loop`。本轮保留已有 P1.1–P1.6 和 P1.7 核心雏形，增量修复，没有重建项目或升级 schema。

## 1. 完成度与验收边界

| 子阶段 | 实际交付 | 验收状态 |
| --- | --- | --- |
| A 安全与数据完整性 | 课程作用域素材读取/修改/删除；路径/MIME/签名/大小检查；异常删除回滚；防 ID 复用；历史缺失占位 | 已实现并有后端专项回归；文件系统崩溃原子性不在保证内 |
| B 结构化生成 | v2 严格活动、有限规范化、拒绝静默简答降级；服务端绑定来源/阶段/知识点；公开答案脱敏 | 已实现并有协议/生成/API 测试；真实模型生成质量待 E |
| C 活动交互闭环 | 类型化输入、activityId 提交、确定性或模型评价、反馈/重答/刷新恢复、历史接口 | 支持项见矩阵；暂不支持项明确禁用。自动化与真实模型验收分开 |
| D 素材管理 | 课程详情上传/预览/删除、上传说明、素材引用、服务端合法 URL；另有 caption PATCH API | 前后端增量实现；AI 只获得文字说明，不具备本次多模态接入 |
| E 四学科真实验证 | 隔离验收脚本、四学科共同流程、脱敏证据与有限请求预算 | **尚未完成**。当前模型远程 HTTP 未获明文凭据传输同意，未发真实请求；不得标记 P1.7 全部验收通过 |

## 2. 关键修复

1. 新进度默认 v2，旧 v1 保持原版本与五字段兼容。
2. 标准答案不下发前端；开放任务保存 criteria，不接受伪造唯一答案。
3. 选择题全选、重复选项、未知 ID 不再错误通过；排序需完整排列，热点顺序不按集合比较。
4. 数值题只解析完整有限数值或明确答案字段，不从学生推导里抓取第一个数字；零、科学记数法和非法容差有回归。
5. 活动/评价与进度同事务；写入失败不能吞异常推进。v2 首次进入任务阶段生成失败返回原已完成阶段，旧任务和对话保留。
6. 旧活动提交拒绝；当前/最近/历史活动区分，阶段推进后仍能恢复最后反馈。
7. 代码评审发现的旧 NONE/MANUAL/非法标准答案活动解析失败绕过评分限制已修复：保留历史读取，但拒绝评分，不能降级模型考试。失败恢复的辅助档案同步改用 savepoint，防止异常撤销核心失败状态、卡在生成中。新增回归先观察到 4 个失败，再修复通过。
8. 素材删除不删历史活动，单调 ID 避免旧引用指向新文件。课程删除保留原级联语义，不擅自清理其他课程共用教材。
9. 统一 ID 优先规则，防选项 ID 被其他 label 抢占；排序生成规范化与提交解析使用同一规则。严格生成的列表/字符串排序回归先 2 个失败，修复后通过。
10. 同名填空按位置逐次消费答案，不重复使用首个匹配；缺失第二空不能得满分。
11. 公开定义递归过滤 snake_case 等答案别名，避免 accepted_answers / correct_option_ids 等绕过脱敏。
12. NUMERIC 的所有参考答案都必须为有限数值，可匹配任一合法参考值与容差，不再回退文本比较。
13. VERIFY 的任务 REGENERATE 若失败，撤销本次提示计数，保留原任务独立验证资格；成功重生成仍保留既有罚分规则。

以上对应代码复核提出的 7 类问题，均补充回归并经独立限定复核确认关闭（最终复核相关 4 项通过；没有以该结果替代全量 150 项回归）。前端另修复 v2 元数据失败兜底、阶段中文标签、过期草稿、失败提交草稿保留和反馈跨阶段刷新恢复。

## 3. 自动化与实际运行证据

后端测试、前端浏览器测试、验收工具自测分别记录，不混为真实模型教学。

| 验证 | 实际结果 | 证据 |
| --- | --- | --- |
| 后端全量 pytest | **150 passed**，7.46 秒；1 个 Starlette / AnyIO 弃用警告 | `docs/qa/p17-backend-tests.log` |
| 前端类型检查 | 退出码 0 | `apps/web/tests/artifacts/typecheck.log` |
| 前端生产构建 | 退出码 0，6.95 秒；主包约 1,097.85 kB，有 >500 kB 警告 | `apps/web/tests/artifacts/build.log` |
| Node P1.3 + P1.7 回归 | **11 passed / 0 failed** | `apps/web/tests/artifacts/node-tests.log` |
| Vue 浏览器交互与真实本机素材流程 | **44 passed / 0 failed / pageErrors 0** | `apps/web/tests/artifacts/result.json`、`browser.log`、`api.log` |
| 真实模型工具离线自检 | **11/11 通过**；不访问源课程、不调用模型 | `docs/qa/p17-self-test.json` |
| 浏览器驱动离线契约 | **4/4 通过**；导入、接口、隔离、SSE 与 HTTP 门禁 | `docs/qa/fixtures/p17-browser-test.py` |
| 浏览器驱动真实 Vue + API 离线集成 | **16 项检查通过 / 0 页面异常**；真实评价/落库/刷新，模型生成被主动拦截 | `docs/qa/p17-browser-offline.json` |
| 只读模型预检 | 凭据存在且 Windows DPAPI 可解密；`blocked-remote-http`，**不具备真实验收条件** | `docs/qa/p17-readiness.json` |

浏览器 44 项内含 10 条实际 UI 序列化答案交给当前后端确定性 evaluator 的断言，不另加计数。教学交互采用真实 Vue 组件与 HTTP/SSE fixture；阶段 meta 从真实本机后端读取。素材部分不 mock HTTP，实际启动隔离 FastAPI / SQLite，验证图片、音频、视频的上传、预览/播放、引用、刷新、跨课程拒绝和删除失效。所有这些测试都**没有调用真实模型**。

最终复跑发现测试脚本为浏览器路径探测额外启停一次 Playwright，造成退出时 pending-task 警告；用最小离线复现确认后，改为复用正式浏览器生命周期，重新跑完 44 项，最终日志无该警告。没有隐藏 stderr 或跳过失败检查。

### 可复现命令

在项目根目录运行。前端依赖、后端虚拟环境、pytest 开发依赖，以及 Python Playwright 与本机 Chromium 需已安装；脚本不会静默下载浏览器。

```powershell
& apps/api/.venv/Scripts/python.exe -m pytest apps/api/tests -p no:cacheprovider --tb=short -o addopts='' -q
npm run typecheck --prefix apps/web
npm run build --prefix apps/web
node --test docs/qa/p13_frontend_test.mjs docs/qa/p17_frontend_test.mjs
python docs/qa/p17_frontend_test.py
& apps/api/.venv/Scripts/python.exe docs/qa/p17_real_teaching.py --self-test
& apps/api/.venv/Scripts/python.exe docs/qa/fixtures/p17-browser-test.py
& apps/api/.venv/Scripts/python.exe docs/qa/fixtures/p17-browser-offline.py
& apps/api/.venv/Scripts/python.exe docs/qa/p17_real_teaching.py --readiness
```

浏览器脚本优先读取 `PLAYWRIGHT_CHROMIUM_EXECUTABLE`，其次读取 Playwright 的默认安装路径，最后尝试已安装 Chromium 回退。缺失时明确报错。日常启动仍使用 `powershell -ExecutionPolicy Bypass -File scripts/dev.ps1`；本轮测试自动启动/停止独立端口、独立库，不需要修改用户日常实例。

### 截图与证据分类

全部位于本地忽略目录 `apps/web/tests/artifacts/`：

- `classroom-result.png`：v2 八阶段、中文恢复提示和历史反馈；**模型结果为 fixture**。
- `classroom-readonly-answer.png`：历史答案可读且不可重复提交；**模型结果为 fixture**。
- `rich-activity.png`：富文本、公式、代码与素材安全渲染；**组件夹具**。
- `real-materials.png`：真实隔离 API 的三类素材管理。
- `real-image-preview.png`、`real-audio-preview.png`、`real-video-preview.png`：真实本机素材预览。

补充的 `p17_browser.py` 已实现实际 Vue 操作、HTTP SSE 采集、截屏和刷新/档案恢复，并经离线集成验证。最新工具离线证据位于 `docs/qa/mastery-p17-20261123-185633-17cd1885/evidence/`，包含 `screenshots/002-offline-partial-feedback.png`、`screenshots/003-offline-restored.png`、`screenshots/007-offline-learning-archive.png` 等 7 张不重名截图。该用例使用人工写入的隔离活动，随后通过真实页面提交、后端评价与 SQLite 落盘；两次自动后续生成在网络调用前被刻意阻断，验证错误事件不会被伪装为成功。不是模型生成质量测试。

上述截图不是四学科真实教学截图。原始 JSON/日志/图片和隔离数据库按已有规则忽略；正式测试脚本和本报告可纳入版本管理。验收目录中的 `private/` 含隔离数据库与私有配置，禁止作为证据分发；仅审查过的 `evidence/` 可导出。

### 四学科真实验收

2026-11-25 重新执行仅本机读取的 `--readiness`：配置仍为远程 HTTP（`blocked-remote-http`），凭据可在进程内解密，前端构建与浏览器已就绪，但未获得明文传输风险授权，`ready=false`。本次检查未发送网络请求，未修改源课程或模型配置；真实模型调用仍为 0。证据：`docs/qa/p17-readiness.json`。

| 学科 / 知识点 | 真实教学请求 | 完整记录 / 截图 | 结论 |
| --- | --- | --- | --- |
| Python / 变量与赋值 | 0 | 尚无 | 未完成 |
| 数学 / 一元一次方程 | 0 | 尚无 | 未完成 |
| 英语 / 一般过去时 | 0 | 尚无 | 未完成 |
| 机械设计 / 齿轮传动基础 | 0 | 尚无 | 未完成 |

预检文件 `docs/qa/p17-readiness.json` 是本地忽略文件，只记录配置存在、凭据可解密及 transport 分类，不含 Key 或提供商地址。当前判定 `blocked-remote-http`。不自动把 HTTP 改成 HTTPS，不改提供商、不测试未配置模型。

继续真实验收优先在模型设置中改为提供商支持的 HTTPS 地址并保存；如果必须沿用远程 HTTP，需要用户明确了解并同意 Key 在网络传输中可能明文暴露。验收调用可能产生费用。网络/浏览器权限另按环境授权。

## 4. API 与数据库

完整 API、字段、14 类支持矩阵见 `P17_ACTIVITIES.md`；Classroom 入口补充在 `API_CLASSROOM.md`。

- 新增课程作用域素材元数据/内容/删除与 caption PATCH。旧裸素材地址需 course_id 查询参数；历史 material://ID 不变。
- ANSWER 增加可选 activityId；教学视图增加 lastActivity；新增 `/teaching/activities` 历史。
- **数据库 schema 仍为 9，活动 schemaVersion 仍为 1。** 无新表列。既有 app_settings 增加 material_id_high_water；定义/结果沿用 JSON 字段。
- 升级前备份数据库与素材目录；本轮验收不修改日常用户课程与学习记录。

## 5. 不支持与风险

- PRACTICAL_TASK 交付物、AUDIO_RESPONSE 录音/转写、MANUAL 人工批改、Monaco/Runner/终端均未实现。
- TEXT_EXPLANATION 等阅读活动不作为掌握评价；讲解仍主要是 Markdown 消息，不声称每次讲解都有结构化活动实例。
- DIAGRAM_WALKTHROUGH 支持图片和标签顺序，不是任意 SVG/Mermaid 或坐标热点编辑器。
- CALCULATION 评价数值，不评价推导；过程使用 FORMULA_DERIVATION + 模型 rubric。
- 模型只接收素材名称和描述，不宣称听取音频或观看视频。图片/音频/视频签名检查不是完整解码或安全扫描。
- SQLite 与文件系统没有跨资源崩溃原子性。提交后清理失败可能留下 `.pending-delete`，需人工检查；接口不能读取暂存文件。
- 当前本地单用户、单 worker。课程作用域不是账号鉴权；不要直接暴露公网。
- 自动作答的真实模型验收也只能证明软件流程，不能作为真人独立掌握证据；真实提供商路径未实跑，不能以工具存在代替验收通过。
- 前端尚无已有素材说明编辑入口、完整活动历史浏览页；后端已有对应 PATCH / activities API。上传时可写说明，当前/最近活动可刷新恢复。
- EXACT 按现有后端约定不区分首尾空白，不是逐字节代码输出判定；填空字符串分隔符仍有限制，详见支持矩阵。
- 生产主包体积告警与后端依赖弃用警告尚未消除，不影响本轮测试通过，但需后续维护。

## 6. 本轮新增与修改文件

以下相对 `d747c70` 的变更清单不含忽略的构建产物、日志、图片和隔离数据。2026-11-25 经用户确认，将已完成的 A–D 代码、测试与文档作为阶段性成果提交到本地分支；E 仍待真实模型验收，不代表 P1.7 全部完成，不推送远程。

### 后端（修改）

```text
apps/api/.env.example
apps/api/app/api/v1/materials.py
apps/api/app/api/v1/teaching.py
apps/api/app/core/config.py
apps/api/app/schemas/teaching.py
apps/api/app/services/activities.py
apps/api/app/services/activity_protocol.py
apps/api/app/services/course_service.py
apps/api/app/services/material_library.py
apps/api/app/services/prompt_assembler.py
apps/api/app/services/teaching_protocol.py
apps/api/app/services/teaching_state.py
apps/api/tests/test_activity_generation.py
apps/api/tests/test_materials.py
apps/api/tests/test_pipeline_versions.py
apps/api/tests/test_prompt_assembler.py
```

### 前端（修改；materials.ts 为新增）

```text
apps/web/src/api/index.ts
apps/web/src/api/types.ts
apps/web/src/components/ActivityRenderer.vue
apps/web/src/stores/teachingMeta.ts
apps/web/src/utils/markdown.ts
apps/web/src/utils/materials.ts
apps/web/src/views/ClassroomView.vue
apps/web/src/views/CourseDetailView.vue
```

### 回归测试与验收工具（新增）

```text
apps/api/tests/test_p17_activity_integrity.py
apps/api/tests/test_p17_api_loop.py
apps/api/tests/test_p17_material_security.py
apps/web/tests/.gitignore
apps/web/tests/p17-harness.ts
apps/web/tests/p17.html
docs/qa/p17_frontend_test.mjs
docs/qa/p17_frontend_test.py
docs/qa/p17_real_teaching.py
docs/qa/p17_browser.py
docs/qa/fixtures/p17-browser-test.py
docs/qa/fixtures/p17-browser-offline.py
```

### 文档

修改：`README.md`、`task_plan.md`、`docs/API_CLASSROOM.md`、`docs/ARCHITECTURE.md`、`docs/DATABASE.md`、`docs/DEVELOPMENT_PLAN.md`、`docs/PRD.md`。

新增：`docs/P17_ACTIVITIES.md`、`docs/P17_DELIVERY_REPORT.md`。

## 7. 下一步

1. 解决真实提供商 HTTPS/明确授权前置条件，完成四门真实教学及数学/英语错误分支，检查脱敏记录和截图。
2. 根据真实模型输出修复契约不兼容，但不恢复“所有异常都降级简答”的旧行为。
3. 扩展材料解码和崩溃恢复、活动结构化作答格式，减少文本分隔歧义。
4. P1.7 真实验收完成后再设计 P2 的代码执行安全隔离；不顺带运行任意代码。
