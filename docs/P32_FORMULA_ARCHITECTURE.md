# P3.2 公式能力架构

## 当前实现路径

```text
教材原始文本 / 统一 MaterialNode
  -> Formula Recognition（确定性定界符与 MathML 抽取）
  -> FormulaContentRecord（独立公式记录，关联 document/node/asset）
  -> Markdown/结构化源文档预览中的 KaTeX
  -> 教学上下文保留原文和来源节点，并附加公式解释约束
```

识别层不会把没有显式数学定界符的普通字符猜成数学公式。PDF 已有的数学字符候选仍是解析器诊断数据，不会自动升级成确认公式。

## 组件职责

- `FormulaRecognizer / app.services.formula_recognition`：抽取 `$...$`、`$$...$$`、`\[...\]` 与 `<math>...</math>`，保留原始表达、产生内容哈希和有限结构特征；不调用模型。
- `FormulaContentRecord`：保存原始文本、LaTeX/MathML、检索文本、符号/结构 JSON、来源、识别状态、哈希和解析器版本。
- `unified_material`：在导入时关联公式到对应统一教材节点；启动期为旧节点做幂等回填。
- 前端 KaTeX：`trust: false`；渲染错误显示原文；Markdown 与结构化教材预览均使用现有 KaTeX 依赖。
- `teaching_prompt`：遇到定界公式时要求模型结合章节解释符号、披露不确定性、分步说明变换。它是提示约束，不是语义准确性保障。

## 版本与缓存

`content_hash` 对原始公式字节计算 SHA-256，`parser_version` 独立记录解析版本；数据库唯一约束为 `(node_id, content_hash)`。同一节点同一原式不会在回填时重复插入。当前尚未实现模型语义分析缓存、识别模型/提示词版本缓存，也没有公式更新/重新识别 API；未来实现时须以新版本记录替换或并存，而不能把旧解释静默挂到新公式。

## 成本与性能

当前公式识别为本地正则/字符串处理，不调用外部 API，因此公式识别 API 成本为零。没有针对大文档公式数量的性能基准；文档导入会增加公式记录写入和数据库空间，需在真实大教材上测量。AI 教学仍按既有模型调用计费，本次没有进行真实模型调用或成本基准。
