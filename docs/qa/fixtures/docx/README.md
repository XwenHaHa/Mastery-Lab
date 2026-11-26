# P2.1 合成 DOCX 测试资料

全部由 `make_docx.py` 使用 python-docx 1.2.0 生成，无真实用户内容、密钥或外部资源下载。

```powershell
apps/api/.venv/Scripts/python.exe docs/qa/fixtures/docx/make_docx.py
```

| 文件 | 内容与关键预期 |
| --- | --- |
| `01-basic.docx` | 标题 Python 基础教材；开篇与章节介绍不能丢失；Heading 1/2/4 保留层级；粗体、斜体、下划线、官方链接；中文、Ω、🚀、字面 `<script>` 不执行 |
| `02-lists-tables-images.docx` | 2 个有序、2 个无序/嵌套项目；3×3 表格有横/纵合并及嵌套表格；图前→1px PNG→图后；同图重复出现，存储只保留一份并保存两个位置 |
| `03-layout-boundaries.docx` | 无常规标题；页眉、浮动锚点、嵌入对象、OMML 公式 x²；需明确警告，末尾文字不能丢失 |

自动测试另在临时目录生成损坏 ZIP/XML、DTD、路径穿越、压缩炸弹、宏、空文档、资源超限、外部图片、不安全链接、兼容性备选表示等输入；不会修改上述参考文档。

这是提取功能测试，不代表 Word 页面布局还原或模型图像理解测试。浮动图与对象示例刻意只提供测试所需 OOXML 结构，不代表可完美往返编辑的 Office 文档。
