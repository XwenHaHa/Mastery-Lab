# P2.6 测试用例与样本清单

样本位于 `apps/api/tests/fixtures/materials/`；逐样本人工作预期记录在 `apps/api/tests/fixtures/expected/`。DOCX/PPTX/PDF QA 文件为本地构造的有效二进制文档，不是伪造解析输出；原始文件、生成器及刻意限制见原 P2.1/P2.2/P2.3 QA 说明。网页样本是本地静态 HTML 快照，不访问外站。Markdown 为仓库策划的教学文档。测试预期在解析前按原始样本/生成规则登记，不从解析输出反向生成。

## 代表样本测试

| ID | 样本 | 用例 | 自动验收要点 | 结果 |
|---|---|---|---|---|
| MD-01 | `markdown/python-basics.md` | `test_p26_real_material_samples_preserve_expected_structure_and_content` | 3 个代码块、关键代码顺序/文本；Markdown 统一节点适配 | PASS |
| DX-01 | `docx/structure-and-media.docx` | 同上；`test_docx_image_nodes_link_to_persisted_course_assets` | 两张表（含嵌套/合并结构）、1 个图片素材、统一节点资产外键有效 | PASS |
| DX-02 | `docx/basic.docx` | `test_representative_local_material_fixtures_adapt_to_canonical_nodes` | 标题、段落、链接和格式运行片段适配 | PASS |
| PX-01 | `pptx/complex.pptx` | P2.6 样本测试；`test_pptx_and_pdf_*` 相关回归 | 两图片、一表格、幻灯片位置；统一节点及教学上下文定位 | PASS |
| PDF-01 | `pdf/native-text.pdf` | P2.6 样本测试；`test_pptx_pdf_and_markdown_uploads_persist_nodes_for_teaching` | 原生文本、页码、代码片段、持久化节点和来源 | PASS_WITH_WARNINGS（解析器自身发出 1 条警告） |
| PDF-02 | `pdf/scanned.pdf` | PDF 深度解析/P2.3 样本回归 | 两页保留、OCR 置信状态可检查；质量不足不得伪装正常 | PASS_WITH_WARNINGS（OCR/页面限制按原始测试记录） |
| PDF-03 | `pdf/two-column.pdf` | `test_representative_local_material_fixtures_adapt_to_canonical_nodes` | 多栏布局明确告警并保留页面/块引用 | PASS_WITH_WARNINGS（2 条解析警告） |
| WEB-01 | `web/python-functions.html` | P2.6 样本测试；`test_web_import_persists_nodes_and_teaching_reader_filters_by_point` | 标题、代码、表格、URL 快照和节点读取；测试抓取响应为隔离注入 | PASS |
| Q-01 | 内存构造质量状态单元样本 | `test_source_adapter_does_not_mark_failed_or_uncertain_content_as_parsed` | failed→unparsed、low_confidence→needs_review、normal→parsed | PASS |
| Q-02 | 内存构造统一节点 | `test_teaching_context_discloses_unreliable_source_nodes` | AI 提示明确不声称读取失败内容/披露不确定性 | PASS |

内存构造用例仅用于验证状态机边界，不替代上述五类真实文件样本。

## 异常/安全/兼容回归

| 领域 | 可追溯测试 | 覆盖概要 |
|---|---|---|
| DOCX | `test_docx_parser.py`, `test_docx_import.py` | 损坏 ZIP/XML、空文档、限制、外链、宏/路径与删除回滚 |
| PPTX | `test_pptx_parser.py`, `test_pptx_import.py` | 损坏包、签名不匹配、复杂图表/图片/表格和导入限制 |
| PDF | `test_pdf_deep_parser.py`, `test_pdf_p23_samples.py` | 原生、扫描、混合、双栏、表格公式、损坏/空/加密文件与 OCR 失败 |
| 网页 | `test_web_import.py` | 非公网目标、重定向、超时/状态码、类型、大小、恶意或过深 HTML、图片 SSRF |
| 统一模型/旧课程 | `test_unified_material.py`, P1.7 回归 | 节点归属、来源定位、旧数据迁移幂等、学习记录保留、删除权限 |
| 教学闭环 | `test_p17_api_loop.py`, `test_p17_activity_integrity.py` | API/教学与活动完整性离线回归；不包含真实模型服务验证 |

## 端到端范围

自动测试覆盖 Markdown、DOCX、PPTX、PDF 上传→解析→统一节点持久化→教学上下文组装；网页测试通过安全抓取响应注入覆盖 URL 导入→解析→统一节点读取。跨进程关闭/重启后再继续教学的五格式真实运行验收、本地浏览器 UI 人工验收和模型实际回答均未完成，不能计作 PASS。
