# P3.2 公式数据模型

数据库表：`formula_contents`（ORM：`FormulaContentRecord`）。它独立于 AI 讲解存储，并通过外键回到 `material_documents`、`material_nodes`，可选关联 `materials` 中的源图片素材。

| 字段 | 用途 |
|---|---|
| `document_id` / `node_id` | 教材文档与原始统一节点关联 |
| `source_asset_id` | 可选图片/素材引用；目前不表示已经完成数学 OCR |
| `source_type` / `source_location_json` | 来源格式与页码、段落、幻灯片、bbox 等定位 |
| `original_content` | 提取到的原始 LaTeX 定界表达或 MathML；不得只保留转换结果 |
| `latex` / `mathml` / `plain_text` | 可渲染、原生 MathML、检索辅助文本 |
| `formula_type` | 当前仅粗粒度 `equation`、`expression`、`matrix`、`mathml`、`unknown` |
| `variables_json` / `symbols_json` | 词法候选；不代表语义定义 |
| `semantic_structure_json` | 解析到的命令及分数、根号、上下标、积分等有限结构特征 |
| `confidence` | nullable；没有可靠来源分数时为 `NULL` |
| `recognition_method` / `parse_status` | 来源方式及 `parsed`、`unrecognized`、`unsupported` 等状态 |
| `content_hash` / `parser_version` | 原式内容哈希与解析器版本 |
| `metadata_json` / `created_at` | 扩展信息与创建时间 |

## 边界

当前 `variables_json` 是基于 LaTeX token 的轻量候选，并非完整数学 AST。希腊字母和命令进入 `symbols_json`，但其含义必须依赖学科和章节上下文。识别器不推断单位、化学价态、公式适用条件或证明步骤。

表通过 SQLAlchemy `create_all()` 安全创建；新增内容不要求旧数据库列变更。启动时对已有统一节点做幂等回填。旧教材的缺失原始公式仍无法从被丢弃的数据中恢复。
