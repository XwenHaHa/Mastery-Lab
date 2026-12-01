# P3.2 测试报告

## 自动化测试集

- `apps/api/tests/test_formula_recognition.py`：人工编写并核对的 LaTeX 标准字符串，覆盖方程、分数、根号、上下标、嵌套括号、求和、积分、极限、导数、矩阵、希腊字母、物理量/单位标记、化学表达式标记、MathML、原文保留、哈希、识别器适配和未知图像状态。
- `apps/api/tests/test_formula_persistence.py`：真实 HTTP Markdown 上传，检查公式记录、统一节点关联、来源位置、空置信度、代码块排除及旧节点幂等回填。
- `apps/web/src/__tests__/sourceDocument.test.mjs`：KaTeX 行内/块级 Markdown 渲染与错误回退。
- `apps/web/src/__tests__/formulaPreview.test.mjs`：结构化教材预览公式渲染及非法 LaTeX 原文回退。

人工表达式标准答案只验证确定性文本保留/粗结构标签，不代表真实教材 OCR 准确率，也不作为模型推导的唯一标准答案。

## 验收状态

| 项目 | 状态 |
|---|---|
| Markdown LaTeX/原始 MathML 抽取及原文保留 | 自动化测试通过 |
| 公式记录关联统一教材节点、哈希与幂等回填 | 自动化测试通过 |
| KaTeX 行内、独立公式显示和错误回退 | 自动化测试通过 |
| DOCX/PPT 原生 OMML | 未实现、未验收 |
| PDF 原生结构/扫描公式 OCR | 未实现、未验收；PDF 候选仅是原文字符及 bbox |
| 图片公式识别及置信度标定 | 未实现；明确标记 unsupported |
| 真实五格式教材端到端人工核验 | 未完成 |
| AI 符号解释、推导正确性和真实模型响应 | 未进行真实模型/API 验收 |
| 安全符号运算/等价性验证 | 未实现；不声称证明能力 |
| P2/P3.1 API 回归 | 本轮 API 全量测试通过 |

## 本轮命令结果

- API 全量：330 项测试全部通过；仍有既存 Starlette 弃用警告和 SQLAlchemy 删除行数警告。
- 前端 Node/Vite 测试：21 项全部通过；测试进程报告 HMR WebSocket 端口 24678 已被占用，未影响断言。
- `npm run build`：类型检查与生产构建通过；Vite 报告主 bundle 超过 500 KB 的体积警告。
- `git diff --check`：通过。
- 真实模型测试：未执行；本轮未调用外部模型 API，故不对模型语义准确性作验收结论。
