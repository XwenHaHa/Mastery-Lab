# P2.1 开发前检查与基线测试报告

日期：2026-11-26（Asia/Shanghai）  
检查代码：分支 `work/p17-teaching-loop`，HEAD `5f5d94a`。  
**本报告只覆盖现有系统基线，不代表 DOCX 功能已完成。**

## 1. 环境检查

| 项目 | 实测结果 |
| --- | --- |
| Node.js | v22.18.0 |
| npm | 10.9.3 |
| Python | 3.13.1 |
| Git | 2.42.0.windows.2 |
| API 虚拟环境 | `apps/api/.venv/Scripts/python.exe` 存在且可运行 |
| pytest | 9.2.0 |
| 前端依赖 | `apps/web/node_modules` 存在 |
| DOCX 依赖 | python-docx、lxml 未安装；尚未改动 requirements |
| 默认端口 | 检查时未发现 8000/5173 监听；此轮未启动持久运行的前后端服务 |

工作区原有两个未跟踪文件：`pelican-dusk-ride.html`、`plan/P2 教材格式扩展与知识解析增强.md`；未覆盖、未删除、未提交。

初次递归目录检查遇到历史 `docs/qa`、`apps/web/tests/artifacts` 内个别临时目录的访问拒绝。后续改用受控目录和文件清单检查；没有改 ACL 或尝试删除这些目录。

## 2. 后端基线

实际执行：

```powershell
# 执行前显式设置这两项，覆盖测试 conftest 的 setdefault 行为。
$env:MASTERY_LAB_DATA_DIR = '<新建临时目录>/data'
$env:MASTERY_LAB_DATABASE_URL = 'sqlite:///<新建临时目录>/baseline.db'
$env:PYTHONUTF8 = '1'
cd apps/api
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m pytest --collect-only -o addopts='' -q
```

- 新建隔离根目录：`%LOCALAPPDATA%/Temp/mastery-p21-baseline-1ca8e67a5e654d378be00e75bc93b004`。
- 完整运行退出码：**0**；收集数量：**150 tests collected**；150 项全部通过。
- 一条现有弃用警告：Starlette TestClient 使用的 `anyio.abc.BlockingPortal` 别名被弃用。
- 数据库访问仅针对临时 SQLite；没有对项目 `data/` 中正式课程执行测试。
- 原始运行日志：`docs/qa/p21-baseline-backend-20261126-153204.log`。

## 3. 前端基线

实际执行：`cd apps/web; npm run build`。

- `vue-tsc --noEmit` 和 Vite production build 均通过，退出码 **0**。
- 实际 Vite 版本：6.4.6；转换 1677 个模块。
- Vite 构建阶段输出：`built in 25.77s`（不含 TypeScript 检查等总命令时间）。
- 存在现有 bundle 大小警告：主 JS 约 1097.85 kB，超过默认 500 kB 警告阈值；不属于构建失败，本轮没有顺便优化包体。
- PowerShell 将原生命令 stderr 的警告显示为 `NativeCommandError`，但 npm 退出码为 0，并已输出 dist 产物。
- 原始运行日志：`docs/qa/p21-baseline-web-build-20261126.log`。

## 4. Markdown/PDF 解析基线

直接调用现有解析函数并断言，无数据库操作；没有重写历史 `parse-result.json`。

| 测试资料 | 实测结果 |
| --- | --- |
| `docs/qa/fixtures/advanced-python.md` | 3 章、8 知识点、5 代码块；对应计数断言通过 |
| `docs/qa/fixtures/pdf-asyncio-textlayer.pdf` | 2 页、2 章、4 知识点、1 代码块；章节和有效正文断言通过 |
| `docs/qa/fixtures/pdf-scanned-like.pdf` | 抛出 `PdfNoTextError`，明确提示无可提取文本层；没有伪造课程 |

原始结果：`docs/qa/p21-baseline-parsers-20261126.log`。

## 5. 本次文件变化

新增文档：

- `docs/superpowers/specs/2026-11-26-p21-docx-design.md`
- `docs/TEST_REPORT_P2.1_PREFLIGHT.md`

另产生上述基线日志及被忽略的 build/test 产物。日志依现有 `.gitignore` 不纳入 Git，摘要报告可纳入版本控制。

**没有修改业务代码、依赖清单、数据库模型、迁移机制或用户原始教材。没有执行 Git commit。**

## 6. 尚未执行

- DOCX 依赖安装、解析器、事务接入、结构化预览及来源接口。
- 三份代表性 DOCX 资料和安全异常用例。
- DOCX 的实际上传/图片显示/课程创建浏览器测试。
- 真实 AI 模型调用；未读取或使用正式模型凭据。
- P2.1 功能交付验收以及 P2.2 后续工作。

下一步：确认设计后进入测试先行的实现；最终需重新跑完整回归，不能拿本次基线替代功能测试。
