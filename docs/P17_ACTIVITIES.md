# P1.7 活动与素材 API、支持矩阵

更新：2026-11-23。代码事实来源：`activity_protocol.py`、`activities.py`、`teaching_state.py`、`ActivityRenderer.vue`。复用既有 schema 1 活动协议与数据库 schema 9，不另建协议。

## 1. 闭环与共同契约

新教学进度默认 v2：UNDERSTAND → TEACH → DEMONSTRATE → INTERACT → PRACTICE → VERIFY → CONSOLIDATE → NEXT。旧 v1 会话不被强制升级。

讲解/示范仍以 Markdown 消息为主。可答阶段生成结构化活动，经一次本地规范化和严格校验后保存，页面收集输入，后端确定性或模型评价，状态机依据结果推进，写入既有学习档案。**并非所有讲解消息都持久化为活动实例。**

- 模型返回 `TeachingTask`：`instruction/question/rubric/hint/summary/activity`。v2 必须含合法 activity；v1 保留五字段适配。
- `activity` 包含 `schemaVersion/type/stage/knowledgePointId/source/title/content/interaction/evaluation`。详尽字段和约束以 Pydantic 模型为准。
- `stage`、知识点、课程素材归属及来源由服务端绑定或校验，模型无权改进度、长期掌握等级。
- `EXACT/NORMALIZED/NUMERIC` 的标准答案只存服务端。开放式 `RUBRIC_AI` 必须有 criteria，不能伪造唯一答案。
- 公开投影移除标准答案、内部 rubric 和隐藏提示；不是把数据库 definition_json 原样返回。
- 无效结构、无标准答案、非法素材、暂不支持的输入/评价模式均明确失败，不静默变成 SHORT_ANSWER。失败保留已有对话、活动；v2 CONTINUE 首次生成失败恢复原阶段。请求 revision 可以变化，不等于回滚所有审计记录。
- NONE、MANUAL、PRACTICAL_TASK、AUDIO_RESPONSE 不能成为新生成的待评价活动；旧定义仍可读，前端显示阅读态或不支持提示。已有定义若无法安全解析，拒绝评分并要求重新生成，不退回模型自由评价；无活动实例的旧文字任务继续兼容。

## 2. 十四类实际支持矩阵

以下“输入”最终通过统一 ANSWER 的 `content` 字符串提交，不存在十四套专用提交 API。表中“支持”表示实现和可测试能力，不代表均已完成真实模型端到端验收。

| 活动类型 | 浏览器展示与实际输入 | 服务端评价与边界 |
| --- | --- | --- |
| TEXT_EXPLANATION | Markdown/公式等内容，NONE 阅读态 | 不作为新掌握评价活动；REFLECTION + NONE 不允许评分提交 |
| IMAGE_ANALYSIS | 当前课程图片预览 + 文字分析 | RUBRIC_AI；必须引用图片，模型仅收到说明文字 |
| FORMULA_DERIVATION | 公式展示 + 分步输入，序列化 `1. …\n2. …` | RUBRIC_AI，评价过程；不是符号代数引擎 |
| DIAGRAM_WALKTHROUGH | 课程图片（新生成必须引用）/历史文本图表 + HOTSPOT_ORDER 标签顺序，`[a]、[b]` | EXACT 或 RUBRIC_AI；NONE 仅展示；无坐标热点编辑器、任意 SVG/Mermaid 执行 |
| CODE_DEMO | 代码展示 + PREDICT_OUTPUT 预测输出文本 | EXACT；NONE 仅展示；无代码执行、编辑器或终端 |
| MULTIPLE_CHOICE | 选择选项，`[A]、[B]` | EXACT；拒绝未知/重复 ID；多选要求精确集合，不能全选碰运气 |
| FILL_IN_BLANK | 每空独立输入，`标签：答案；标签：答案` | EXACT 或 NORMALIZED；公开定义不带 acceptedAnswers；答案不能包含分号、换行或竖线分隔符 |
| SHORT_ANSWER | 文字回答 | RUBRIC_AI，criteria 评价，无唯一答案 |
| STEP_ORDERING | 上下调整完整排列，`[a]、[b]` | EXACT；必须是完整且无重复的序列 |
| CALCULATION | 有限数值输入，`答案：2` | NUMERIC，所有参考答案须为有限数值，匹配任一参考值和容差；不回退文本比较、不执行表达式、不评价推导。过程任务使用 FORMULA_DERIVATION |
| CONVERSATION | 文本情景对话回答 | RUBRIC_AI；不是语音会话，NONE 不作为评分任务 |
| PRACTICAL_TASK | 可读历史题面，明确不支持交付物提交 | 新生成拒绝；无文件交付、实际操作验证或人工评价工作流，不用文本伪装 |
| AUDIO_EXERCISE | 课程音频播放 + CHOICE 选项或 DICTATION 听写 | EXACT / NORMALIZED / 合法 RUBRIC_AI；AUDIO_RESPONSE 录音/转写不支持，不能用普通文本替代 |
| VIDEO_ANALYSIS | 课程视频播放 + SHORT_TEXT 或时间点与分析 | RUBRIC_AI 或合法 EXACT；时间格式校验；模型不能声称观看过视频 |

未知活动只安全展示提示，不启用通用文本提交绕过支持限制。Markdown 外部活动链接和外部媒体不能成为任意导航或网络加载；媒体只接受服务端解析的当前课程素材。

## 3. 提交、结果和刷新恢复

前缀 `/api/v1/classroom/sessions/{session_id}/teaching`：

| 方法 / 路径 | 内容 |
| --- | --- |
| GET 基础路径 | 教学视图，含 `currentActivity`（当前待答）与 `lastActivity`（最近活动，便于通过后的反馈恢复） |
| POST `/actions` | 统一教学动作；流式动作返回既有 SSE 协议 |
| GET `/activities` | 按时间正序返回最近最多 100 个活动；公开投影，不返回内部答案 |

```json
{
  "requestId": "367dfb9a-9c46-49f3-a18f-f18aa0d38790",
  "expectedRevision": 7,
  "action": "ANSWER",
  "activityId": 12,
  "content": "[A]"
}
```

`activityId` 对旧客户端是可选字段；新前端发送，服务端拒绝提交非当前会话待答活动。`expectedRevision` 和 requestId 保持既有并发/幂等机制。`content` 原始长度最多 8000 字；前端 ANSWER 不统一 trim，后端现有 schema 会去首尾空白。EXACT 比较保留大小写和内部空白，但不区分首尾空白；NORMALIZED 另作文本规范化。

公开活动视图：

```text
id, activityType, stage, status, attemptNo, hintCount,
definition, materials, studentInput, result, aiFeedback
```

`result` 保留 TeachingJudgment 的 evaluation/reason/misconceptions/feedback/evidence_quote 等字段，并带 `evaluatedBy: server | model`、最终 `verdict`；确定性结果还带 score。界面区分确定性评价和模型反馈。NONE 不会因“读过”而当作独立掌握。

定义、最后一次回答、评价及反馈写入 `teaching_activity_instances`；与状态机推进同一事务提交。重答增加 attempt_no，但每次历史回答仍通过既有聊天/操作记录保存，不新建逐次尝试表。页面刷新通过 currentActivity/lastActivity 恢复，不依赖前端内存；另有 activities 历史 API，但本轮没有完整活动历史浏览 UI。草稿不是掌握证据。长期等级仍由原有掌握证据规则控制，单轮通过不等于稳定掌握。

## 4. 课程素材 API

前缀 `/api/v1`；除文件内容外，成功响应为 `{code:0,message,data}`。

| 方法 | 路径 | 输入 / 返回 |
| --- | --- | --- |
| POST | `/courses/{course_id}/materials` | multipart `file`、可选 `caption`（≤2000 字），201 素材元数据 |
| GET | `/courses/{course_id}/materials` | 素材列表 |
| GET | `/courses/{course_id}/materials/{material_id}` | 元数据 |
| GET | `/courses/{course_id}/materials/{material_id}/content` | 文件响应，nosniff + private/no-store |
| PATCH | `/courses/{course_id}/materials/{material_id}` | `{"caption":"可用文字说明或转写"}`，返回更新元数据 |
| DELETE | `/courses/{course_id}/materials/{material_id}` | 删除素材行和文件；保留历史活动 |

旧 `/materials/{material_id}` 及 `/content` 接口要求 `?course_id=...`；不提供返回 422，归属不符返回 404。旧 material://ID 活动引用仍可读，前端通过服务端重新解析到课程作用域地址。旧硬编码裸素材 URL 需更新。

课程详情页可上传、预览和删除，上传时可填写说明，并显示文件名、类型、大小和时间。支持复制/插入 `material://ID`，没有单独常驻 ID 字段；已有说明可通过 PATCH API 更新，UI 暂无编辑入口。活动只以 `material://ID` 引用；服务端校验属于当前课程，前端只加载服务端合法作用域 URL。当前是本地单用户应用，课程作用域检查不是多账号授权，禁止直接公网部署。

允许 PNG/JPEG/GIF/WebP、MP3/WAV/OGG/M4A、MP4/WebM，默认单文件上限 50 MiB（`MASTERY_LAB_MAX_ASSET_BYTES`，见服务端配置）。扩展名、MIME、签名、流式大小都校验；拒绝穿越、绝对路径、ADS、目录重定向。不是完整媒体解码或病毒扫描。

删除后历史活动保留缺失占位，不能偷偷关联后续同 ID 素材。`app_settings.material_id_high_water` 保留最高 ID，首次会扫描现存素材及历史嵌套引用。无需 schema 10。

删除先暂存文件、提交数据库、再清理；普通异常会恢复文件。SQLite 与文件系统无法保证进程崩溃原子性；提交后清理失败可能留 `.pending-delete` 文件，素材 API 不可读取，需要人工检查处理，不能宣称具备完整崩溃恢复机制。
