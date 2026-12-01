# P2.4 网页资料导入验收报告

验收日期：2026-12-01（Asia/Shanghai）  
范围：仅 P2.4，不进入 P2.5/P2.6。没有新增运行时依赖。

## 实施结果

- 新增单 URL HTTP/HTTPS 导入入口；抓取与 HTML 结构解析位于 API 服务端，生成现有课程草稿，保留来源快照。
- 抓取器限制协议、端口、超时、响应体、重定向和 MIME；每一跳重新校验 DNS 公网地址，并连接到已校验 IP；不使用代理、不执行 JavaScript、不绕过登录/付费墙。
- 解析标题层级、段落、列表、引用、代码块、表格、图片、链接、页面语言/描述及解析警告；HTML 作为结构化文本处理，不注入浏览器 DOM。
- 图片独立经过相同公网目标校验，仅接受签名匹配的 PNG/JPEG/GIF/WebP；失败时保留可追踪链接并记录警告。
- 预览保留原始 URL、最终 URL、抓取时间、章节/内容块、图片和表格；代码块以独立 `<pre><code>` 展示。
- 修复 AI 教学来源上下文此前仅含最终跳转地址的问题：现在会同时引用原始地址和最终地址，并合并重复块引用。

## 六类真实网页记录

以下均由本地 `fetch_url` 抓取器真实联网抓取，并交给 `parse_web_html` 解析；时间为 UTC。页面可变，记录只代表本次验收结果。

| 类别 | 页面 | HTTP/大小 | 解析结果 | 图片/警告 |
|---|---|---:|---|---|
| 普通技术文章 | Python Functional Programming HOWTO — `https://docs.python.org/3/howto/functional.html` | 200 / 167,533 B | 标题 32、列表 71、段落 153、代码 60 | Python 文档 SVG 标志因安全类型白名单被拒，产生图片警告 |
| 多级标题教程 | Python Tutorial: More Control Flow Tools — `https://docs.python.org/3/tutorial/controlflow.html` | 200 / 140,178 B | 标题 30、列表 68、段落 103、代码 55 | SVG 标志被安全策略拒绝并告警 |
| 图文教程 | MDN HTML images — `https://developer.mozilla.org/en-US/docs/Learn/HTML/Multimedia_and_embedding/Images_in_HTML` | 200 / 221,042 B；跳转至 `/Learn_web_development/Core/Structuring_content/HTML_images` | 标题 16、段落 79、代码 14、列表 32 | 提取 5 张图，保存 5 个素材，无警告 |
| 表格文章 | Python Built-in Types — `https://docs.python.org/3/library/stdtypes.html` | 200 / 815,874 B；跳转至 `/builtins/stdtypes.html` | 标题 71、列表 255、段落 710、表格 12、代码 35 | SVG 标志被安全策略拒绝并告警 |
| 代码文档 | Python asyncio — `https://docs.python.org/3/library/asyncio.html` | 200 / 25,411 B | 标题 6、列表 50、段落 26、代码 1 | SVG 标志被安全策略拒绝并告警 |
| 复杂排版知识文章 | MDN JavaScript Functions — `https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide/Functions` | 200 / 231,122 B | 标题 18、段落 74、列表 17、代码 36 | 无警告 |

六次抓取时间依次为：2026-12-01 01:01:21、01:01:22、01:01:24、01:01:27、01:01:30、01:01:31 UTC。

## API 与课程验证

- 在临时隔离目录和临时 SQLite 数据库中，使用真实联网 MDN 图文教程调用 `POST /api/v1/courses/import-url`：返回 201，创建 `draft` 网页课程。
- `GET /api/v1/courses/{id}/source-document` 返回 200；包含标题块、段落、代码块、列表、原始/最终 URL、抓取时间和警告字段。
- 读取教学来源上下文，确认原始 URL 与重定向后的 URL 均可追溯。
- `POST /api/v1/courses/{id}/confirm` 返回 200，状态变为 `active`。
- 没有调用真实模型生成回答：本环境没有提供可用模型配置/API Key。已验证的是课程教学上下文会组装来源信息，不宣称真实模型响应通过。
- API 日志真实摘录：`POST /api/v1/courses/import-url -> 201`、`GET /api/v1/courses/1/source-document -> 200`、`POST /api/v1/courses/1/confirm -> 200`。数据库和素材写入仅发生在临时隔离目录。

## 安全与错误验收

以下负向结果由隔离的自动化单元测试构造响应/套接字验证，不冒充真实外部站点访问记录：

- 拒绝 `file:`、FTP、localhost、环回/内网/链路本地地址；DNS 混合公网和私网应整体拒绝。
- 重定向到 localhost 时不会连接第二跳；重定向计数超限会报错。
- 覆盖 404、403/登录限制、非 HTML 内容类型、DNS 异常、连接超时、响应体超限、内网图片目标、图片 MIME/文件签名不匹配。
- 登录密码表单拒绝；无正文/动态渲染页面不会误判为成功；深层 HTML 超出解析上限时保留明确错误。
- 恶意 `<script>alert('xss')</script>` 不进入解析正文；前端通过 Vue 文本插值渲染代码和正文，不使用 HTML 注入。
- 相同 URL 得到稳定的来源文档 ID；重复导入仍会创建独立课程快照，不做自动合并。

## 回归与构建

- 网页导入专项测试：14 项通过。
- API 全量测试：通过；覆盖已有 DOCX、PPTX、PDF/OCR、Markdown、课程教学闭环等测试。
- 前端 `npm run build`：TypeScript 检查和 Vite 生产构建通过；既有主 bundle 超过 500 kB 的体积警告仍存在。
- 新增运行时依赖：无；图片解析复用标准库与既有素材服务。
- 浏览器自动化验收未执行：默认开发端口 8000/5173 已有进程，尝试隔离备用端口时启动命令被运行策略拦截；未触碰这两个现存服务和其数据。前端构建及真实 API 流程已验证，但未声称真实浏览器截图验收通过。

## 文件变更

P2.4 导入实现涉及 `apps/api/app/api/v1/courses.py`、`apps/api/app/schemas/web_import.py`、`apps/api/app/schemas/source_document.py`、`apps/api/app/services/web_fetcher.py`、`apps/api/app/services/web_parser.py`、`apps/api/app/services/materials.py`、`apps/api/app/services/source_document.py`、`apps/api/tests/test_web_import.py`、`apps/web/src/api/index.ts`、`apps/web/src/api/types.ts`、`apps/web/src/components/SourceDocumentPreview.vue`、`apps/web/src/components/SourceDocumentBlock.vue`、`apps/web/src/utils/sourceTypes.ts`、`apps/web/src/views/CourseImportView.vue`。

## 限制与阶段结论

- 仅抓取公开静态 HTML；不执行 JavaScript，无法解析依赖客户端渲染的正文。
- 不支持登录、付费墙、验证码或访问控制绕过。
- 当前保留语义结构和源快照，但不会做 OCR、图片语义识别或页面全面去噪；解析警告需在预览中审阅。
- 常见 Python 文档站的 SVG 标志会因 SVG 安全策略被拒绝并提示；没有为显示标志而放宽矢量图片处理策略。
- 真实浏览器交互和真实 AI 输出仍待配置可用测试环境后补验。
- P2.4 范围内的后端、真实网页导入和前端构建验收完成；停止在 P2.4，不启动 P2.5/P2.6。