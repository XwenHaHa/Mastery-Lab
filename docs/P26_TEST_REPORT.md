# P2.6 全格式教材质量测试报告

## 结论

- 自动化后端回归：**314 passed, 0 failed**，约 34 秒；3 条 warning（Starlette deprecation 1 条、课程/素材删除期间 `material_nodes` DELETE 行数不匹配 `SAWarning` 2 条）。
- 五种格式均以有效文件执行了解析样本验证；文件上传/统一节点持久化/教学上下文自动化回归包含 Markdown、DOCX、PPTX、PDF，网页通过隔离的抓取响应注入覆盖导入和节点读取。
- 修复 1 项 P1 质量误标：PDF `failed`、`low_confidence` 等质量节点此前会被统一适配标成 `parsed`。现改为 `unparsed` / `needs_review`，并让教学提示要求如实披露。
- **P2.6 最终验收仍有明确限制**：真实模型回答未测（没有 API 凭据）；本机前后端关闭/重启后五格式逐一续学、网页 UI 人工验收和复杂版式人工抽检未做。不要将这些项目计作通过。

## 环境

| 项目 | 实测环境 |
|---|---|
| OS | Windows 10 专业版 10.0.19045（Build 19045） |
| CPU | Intel Core i7-11800H，8 核 / 16 线程 |
| 内存 | 31.7 GiB |
| Python | 3.13.1（项目 `apps/api/.venv`） |
| Node.js | v22.18.0（本任务未运行前端构建） |
| 测试数据库 | `tests/conftest.py` 建立的临时隔离 SQLite；未触碰用户数据库 |
| OCR | RapidOCR CPU 依赖；本机 Windows Arial 字体可用；真实本地 OCR 回归通过 |
| 模型凭据 | 未检测到模型/API Key 环境变量；未发送外网模型请求 |

## 样本结果

样本路径和逐项预期在 `apps/api/tests/fixtures/materials/` 与 `apps/api/tests/fixtures/expected/`。文件来源和合成范围已在 `P26_TEST_CASES.md` 说明。

| 格式/样本 | 大小 | 实际观察 | 结果 |
|---|---:|---|---|
| Markdown `python-basics.md` | 907 B | 1 章、3 知识点、3 代码块；关键变量/列表/条件样例断言通过 | PASS |
| DOCX `structure-and-media.docx` | 37,501 B | 2 表格（含嵌套/合并结构）、1 图片素材；图片节点资产引用有效 | PASS |
| DOCX `basic.docx` | 37,003 B | 标题层级、段落/格式运行和链接适配回归通过 | PASS |
| PPTX `complex.pptx` | 39,797 B | 2 图片、1 表格、幻灯片定位；上传后统一节点进入教学上下文 | PASS |
| PDF `native-text.pdf` | 1,430 B | 1 页；页码/块定位、代码文本和节点持久化通过；解析器报告 1 条警告 | PASS_WITH_WARNINGS |
| PDF `scanned.pdf` | 29,541 B | 2 页 OCR 输入；OCR 与页保留/质量状态回归通过；解析器报告 1 条警告 | PASS_WITH_WARNINGS |
| PDF `two-column.pdf` | 1,475 B | 1 页、多栏内容保留；解析器发出 2 条结构警告 | PASS_WITH_WARNINGS |
| Web `python-functions.html` | 604 B | 本地 HTML 快照；标题、代码块、表格、URL/块节点断言通过 | PASS |

样本数量为 8 个本地文件（DOCX 2、PDF 3、Markdown 1、PPTX 1、HTML 1），真实格式文件数 8；网页测试不会将 HTML 文件上传为用户文档，而是送入网页解析/隔离抓取链路。

## 修复前后与自动化结果

| 验证项 | 修复前 | 修复后 |
|---|---|---|
| PDF 页质量 `failed` | 统一节点状态为 `parsed`（新增用例复现） | `unparsed`；教学提示禁止宣称已读/已理解 |
| `low_confidence` / `partial` / `uncertain` / `structure_uncertain` | 普通 `parsed` | `needs_review`；教学提示要求披露不确定性 |
| 正常质量内容 | `parsed` | 保持 `parsed` |
| 未知节点类型 | `unrecognized` | 保持 `unrecognized` |
| 全量后端测试 | P2.6 修改前基线 310 passed | 修改后 314 passed, 0 failed |

测试用例总数 314，失败 0，不支持用例数未单独统计（不以 unsupported 行为虚报 PASS）。分文件/样本用例 ID 见 `P26_TEST_CASES.md`；历史学习/状态机/API/安全测试纳入全量结果。

## 性能与内存

解析使用本机有效样本，每种运行 3 次，报告中位数；冷启动依赖加载会抬高首轮值。内存为单次解析 `tracemalloc` 峰值，仅统计 Python 跟踪分配，不包括 RapidOCR 原生运行时/子进程完整 RSS。

| 样本 | 大小/页数 | 3 次中位耗时 | Python 跟踪峰值 |
|---|---|---:|---:|
| Markdown | 907 B | 0.16 ms | 0.03 MiB |
| DOCX | 37,501 B | 29.85 ms | 28.07 MiB |
| PPTX | 39,797 B | 6.60 ms | 0.29 MiB |
| PDF 原生文本 | 1,430 B / 1 页 | 13.55 ms | 9.64 MiB |
| PDF 扫描 OCR | 29,541 B / 2 页 | 1,249.70 ms | 131.94 MiB |
| Web HTML 解析 | 604 B | 0.79 ms | 0.03 MiB |

这些小样本数据不代表大教材或高并发性能；OCR 峰值需用包含子进程的系统级 RSS 另测。

## 验收状态

- PASS：解析缺陷回归；五类样本结构/关键内容；统一节点来源/素材断言；异常、安全和历史功能全量自动化测试。
- PASS_WITH_WARNINGS：PDF 结构/OCR 样本保留警告，不假装完全解析；删除回归中的 ORM 重复 DELETE warning 仍待单独根因排查。
- NOT YET VERIFIED：AI 实际回答与原文引用；五格式关闭/重启后的完整续学；浏览器 UI 人工验收；不同来源生产文档/倾斜低清扫描复杂内容人工抽检。
- 修复优先级：自动化覆盖下 P0/P1 缺陷为 0；ORM 删除 warning 和坐标系契约作为 P2 跟进，见 `P26_KNOWN_ISSUES.md`。

## 执行命令

```powershell
cd apps/api
.\.venv\Scripts\python.exe -m pytest -q
```

最终结果以该命令的真实输出为准；未运行真实模型、完整服务进程重启和浏览器 UI 验收。
