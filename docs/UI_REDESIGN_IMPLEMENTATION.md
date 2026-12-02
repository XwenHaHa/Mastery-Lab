# UI/UX 全局改版实施记录

完成日期：2026-12-02

## 已落地

- 将语义 token 改为微暖白画布、白色内容面板、柔和靛蓝行动色、薄荷绿/暖琥珀状态色，并加入间距、圆角、阴影和字体变量；深色模式保留并共享语义。
- 新用户默认浅色；已保存的浅色、深色或跟随系统偏好继续生效。
- 重整侧栏为“学习 / 偏好设置”，增加错题入口和手机端可关闭导航抽屉；直接移除顶栏 localhost/API 文档等开发者工作台视觉。API 文档仍可从系统设置打开。
- 首页移除开发里程碑、协议地址、技术工作流等实现态内容，优先展示 AI 老师学习方式、真实断点续学、真实档案指标、课程浏览和资料导入入口。没有新增无后端支持的自由聊天输入或虚假推荐。
- 课程列表改为响应式学习卡片，突出课程进度、来源、最近学习和已有管理动作；学习记录/报告及资料导入页采用统一用户文案。
- 统一页面宽度、标题层级、区块面板、按钮/输入框焦点、Element Plus 表格/弹窗及桌面/手机间距；错题、课程详情、课堂抽屉和掌握状态色改为语义 token。
- 更新既有 DOCX 文案测试，使断言符合新首页入口和资料导入位置；新增无偏好新用户默认浅色的主题测试。

## 变更文件

- `apps/web/src/styles/theme.css`、`apps/web/src/styles/base.css`
- `apps/web/src/layouts/AppShell.vue`、`apps/web/src/router/index.ts`、`apps/web/src/stores/theme.ts`
- `apps/web/src/views/DashboardView.vue`、`CoursesView.vue`、`CourseImportView.vue`、`LearningView.vue`、`ClassroomView.vue`、`CourseDetailView.vue`、`SettingsView.vue`
- `apps/web/src/__tests__/theme.test.mjs`、`apps/web/src/__tests__/sourceDocument.test.mjs`
- `docs/UI_REDESIGN_AUDIT.md`、`UI_DESIGN_SYSTEM.md`、`UI_REDESIGN_IMPLEMENTATION.md`、`UI_REDESIGN_TEST_REPORT.md`、`UI_REDESIGN_KNOWN_ISSUES.md`
- `docs/qa/ui_redesign_browser.py` 及桌面/手机首页截图证据。

## 业务保护

未修改后端、数据库、API 协议、模型密钥处理、资料解析器、学习状态机和课堂交互业务。所有首页入口指向已有课程、导入、学习记录、设置和模型配置路由；课程续学使用既有 resume API 与课堂参数。

## 明确未实现

审查确认资料 API 仍按课程读取，项目没有全局资料库路由；也没有用户个人档案实体或独立语音偏好页。因此没有创建静态“资料库/个人中心”入口。本次将课程内资料能力留在原有课程流程；学习报告继续由现有学习档案页面承载。
