# P2.6 实现审计

审计范围：P2.1–P2.5 导入、解析、规范化、持久化、预览/教学读取、安全及既有回归。审计基于当前工作区源码和自动化测试；非自动化的版面/AI判断在已知问题中明确标出。

## 结论摘要

- 支持的文件上传后缀由 `materials.py` 显式限制为 Markdown/TXT、PDF、DOCX、PPTX；检查字节数上限、空文件和格式特征，Office 文件由解析器继续校验 ZIP/OOXML。存储名由服务端生成，原始显示名先净化。
- Markdown、DOCX、PPTX、PDF 均有独立解析器；网页由 URL 安全抓取器和 HTML 解析器处理。P2.5 `unified_material.py` 负责统一树、来源位置、状态和结构化原始内容；课程知识点正文仍为兼容旧编辑流程的投影。
- PDF 页面结果含页码、页面类型、文本/OCR 块、候选公式、表格和质量标签；OCR 使用本地 OCR 能力，失败和低置信情况有警告，不等同于人工校对。
- DOCX/PPTX 提取嵌入图片并形成素材引用；测试覆盖重复引用、嵌套表格/合并单元格、演讲者备注和格式异常。该能力不提供图片内容理解。
- 网页抓取有协议/地址解析、私网地址、重定向、响应类型/大小和图片目标校验；自动化测试通过注入响应验证安全分支，未对真实外站进行探测。
- 教学上下文读取统一节点并附带来源定位。此次发现 PDF 失败/低置信质量被统一转换为普通 `parsed` 的缺陷；修复后失败标 `unparsed`、低置信/部分/结构不确定标 `needs_review`，提示要求模型披露不确定性。
- 数据层已通过 P2.5 schema 10 建立教材文档、节点及知识点关联；当前自动回归验证旧数据迁移幂等和学习记录保留。未在用户生产数据库执行迁移。

## 分层审计记录

| 层 | 证据与观察 | 结果 |
|---|---|---|
| 导入 | `tests/test_materials.py`、`test_docx_import.py`、`test_pptx_import.py` 覆盖类型、签名、大小、损坏包、清理与失败回滚；`test_web_import.py` 覆盖 SSRF/重定向/非 HTML | 自动化通过；人工网络策略验收未做 |
| 解析 | `test_docx_parser.py`、`test_pptx_parser.py`、`test_pdf_deep_parser.py`、`test_pdf_p23_samples.py`、`test_web_import.py`；新增 P2.6 样本测试 | 关键结构/内容路径通过；复杂版面仍需人工抽检 |
| 统一模型 | `test_unified_material.py` 验证五类适配、schema、节点/素材/定位、未知类型和质量状态 | 此次质量误标已修复并有回归测试 |
| 存储 | `test_unified_material.py` 旧文档迁移幂等；导入、删除、跨课程素材和失败回滚用例 | 测试库通过；删除节点时出现 SQLAlchemy 已知重复 DELETE 警告，详见 `P26_KNOWN_ISSUES.md` |
| 教学读取 | `teaching_prompt.py` 组装统一节点定位；教学 API 循环回归及质量提示单测 | 离线组装通过；没有真实模型凭据，不得宣称模型回答准确 |
| 预览/浏览器 | 本阶段自动化断言 API 预览/节点读取；无本次人工浏览器逐格式复核 | 未做 UI 视觉验收 |

## 修复记录

- 缺陷：`adapt_source_document` 对所有非未知节点无条件赋值 `parse_status="parsed"`，即使位置质量为 `failed`、`low_confidence` 等。
- 复现：构造带明确质量标记的 PDF 页节点并执行统一适配；修复前 `failed-page` 实际得到 `parsed`，违反“失败内容不得伪装已解析”。
- 修复：统一适配按质量映射 `unparsed` / `needs_review` / `parsed`；教学提示对失败及待复核节点追加明确限制。
- 验证：新增映射及教学提示测试通过；完整 API 后端测试通过。
