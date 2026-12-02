# Mastery Lab UI/UX 现状审查

审查日期：2026-12-02  
范围：`apps/web` 前端源码、路由、全局样式、课程/学习/模型相关接口。审查期间工作区仅包含待执行的视觉改版任务书，没有此前未提交的产品代码改动。

## 页面与路由

| 路由 | 页面 | 已有能力与入口 |
| --- | --- | --- |
| `/` | `DashboardView.vue` | 后端状态、模型状态、断点续学、学习档案统计、交付状态 |
| `/courses` | `CoursesView.vue` | 真实课程列表、搜索排序、进度、打开/编辑/删除、导入教材 |
| `/courses/import` | `CourseImportView.vue` | 多格式资料导入、解析预览、课程结构编辑及确认创建 |
| `/courses/:id` | `CourseDetailView.vue` | 章节与知识点维护、课程学习入口、源资料/多模态内容入口 |
| `/courses/:id/classroom` | `ClassroomView.vue` | 教学状态机、课程目录、讲解/演示/互动/练习、来源与辅助区、模型选择、语音及多模态组件入口 |
| `/learning` | `LearningView.vue` | 真实学习档案、报告、课程进度、掌握分布、学习历史和详情 |
| `/learning/mistakes` | `MistakesView.vue` | 错题筛选、详情、重新练习、掌握状态维护 |
| `/models` | `ModelsView.vue` | 模型配置 CRUD、连通测试、默认模型；前端只消费密钥掩码 |
| `/settings` | `SettingsView.vue` | 主题偏好、本地存储与服务信息 |
| `*` | `NotFoundView.vue` | 无效路由提示与返回首页 |

页面标题由路由 `meta.title` 提供。课堂路由使用独立全屏布局，不经过通用 `AppShell`。

## 技术实现

- Vue 3、TypeScript、Vite、Element Plus、Pinia、Vue Router；图标来自 Element Plus Icons；公式样式使用 KaTeX。
- `base.css` 引入全局 token 并覆盖 Element Plus；`theme.css` 提供 dark/light 两套 CSS 变量；多数页面仍包含各自的 scoped CSS。
- 全局 `AppShell.vue` 当前是固定宽度侧栏 + 顶栏 + 页面内容；课堂独立使用课程导航、教学内容、辅助信息区域，并有自己的窄屏断点。
- API/业务状态集中于 `src/api` 和 `src/stores`；视图消费学习、课程、模型、健康检查等真实接口。
- 已有 Node 内置测试：资料块/来源渲染、公式预览、PPTX 能力等；没有 Playwright/Cypress 依赖或现成 E2E 配置。

## 主要问题与风格差异

1. 首次启动默认深色，强调开发工作台；与面向学生、教师、自学者的轻阅读学习空间定位不符。
2. 侧栏文案“概览/课程中心/学习档案/模型配置”等将内部功能平铺；资料导入嵌在课程入口，学习报告也嵌入学习档案，没有独立资料库、报告、个人资料路由。
3. 首页将模型、后端、开发里程碑、阶段工作流与续学并列，缺少明确欢迎语和以 AI 老师/学习行动为中心的主视觉；部分内容显示产品开发阶段，不适合作为长期用户首页重点。
4. 课程中心采用横向密集列表，数据字段较多；学习档案、错题、设置、模型页各自采用列表/统计/表格/说明块，缺少统一的页头节奏、面板和响应式规则。
5. 全局页面容器最大宽度和间距有基础，但 shell 在窄屏没有移动导航；部分视图仅有零散 900–1200px 断点。课堂是已有较完整断点的例外。
6. 主题 token 已避免大量硬编码，但缺少统一间距/阴影/焦点令牌；Element Plus 输入、表格、弹窗和页面 scoped 样式的状态仍有差异。

## 现有能力边界

- 有课程内资料：`materialApi.list(courseId)` 按课程查询；没有全局资料库查询接口/页面。课程列表可显示源文件元信息，课程详情/预览承载相关资料能力。
- 有学习记录与报告数据，但目前同在 `/learning`，不是两个独立页面。
- 有模型设置和系统设置；没有个人中心/用户档案实体，也未发现独立语音设置页面。语音交互入口在课堂上下文中。
- 首页上的学习统计及最近学习恢复来自学习 API；不得以占位或静态样本补齐。

## 可复用实现

- 设计 token：`src/styles/theme.css`；Element Plus 全局兼容层和通用 `.ml-*` 类：`src/styles/base.css`。
- 主应用导航/系统状态/主题切换：`src/layouts/AppShell.vue`。
- 主题持久化：`src/stores/theme.ts`；课程/模型/系统数据：对应 Pinia store；学习数据由 `learningApi` 查询。
- 资料预览：`SourceDocumentPreview.vue`、`SourceDocumentInline.vue`、`SourceDocumentBlocks.vue`、`PptxSlidePreview.vue`；课堂活动与图表：`ActivityRenderer.vue`、`DiagramStudyPanel.vue`、`TeachingFlowPanel.vue`。

## 本次修改范围

- 修改全局 token、基础样式、应用导航和响应式 shell；重塑学习首页的信息层级与真实学习行动入口。
- 逐页统一课程、导入、课程详情、课堂、学习档案/报告、错题、模型和系统设置的字体、色彩、空间、边界、焦点及窄屏规则；业务数据流与按钮行为不变。
- 新建本审查报告、设计系统、实施记录、测试报告和已知问题记录。
- 不新增服务端路由、数据库字段、虚构资料库/个人中心入口，不改教学状态机、模型密钥处理和资料解析。

## 保护项与风险

- 课堂和课程详情组件规模较大且包含多模态、流式交互；仅进行 token/展示 CSS 和局部布局调整，回归重点核查。
- 测试仓库没有浏览器自动化依赖；浏览器级视觉和设备实测能力受环境限制，报告必须标为未测/受限，而不能以构建代替。
- 既有用户可能已在 localStorage 选择深色或系统主题；改为浅色默认只作用于无保存偏好的新用户，尊重已有选择。
- 小屏幕需要新增可访问移动导航；避免影响独立课堂布局与页面滚动。
