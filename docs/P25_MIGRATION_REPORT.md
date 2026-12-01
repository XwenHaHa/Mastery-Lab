# P2.5 数据迁移方案与执行报告

## 迁移方案

- 当前数据库 schema：9。P2.5 目标 schema：10。
- 本仓库未引入 Alembic；迁移遵循现有 SQLAlchemy `create_all` + SQLite 加表/索引的幂等升级习惯，并通过 `app_settings.schema_version` 记录完成版本。
- 新表 `material_documents`、`material_nodes`、`material_node_points` 由 SQLAlchemy metadata `create_all()` 幂等创建；仅增表/索引，不删除、不改写旧列、表或 `parse_meta`。素材外键复用现有 `materials` 表。
- 历史课程按 course_id 幂等补全规范文档；含 snapshot 的节点保留原始定位/内容/质量/point_sources；不含 snapshot 的历史记录从课程教学结构只读投影并标为 legacy。每门课程在事务中完成文档与节点写入。
- 新导入时规范结构和原 source snapshot 同一导入事务提交；失败回滚 DB，原有素材补偿清理逻辑照旧。
- 学习状态、课程目录、会话、消息、活动、掌握历史不参与迁移。

## 执行结果

- 数据库版本：FastAPI lifespan 记录 `app_settings.schema_version=10`；统一文档自身 `schema_version=1`，两者含义不同。
- 迁移方式：`init_db()` 先建缺失表，再在 SQLAlchemy session 事务中为缺少规范文档的课程回填；存在文档的课程跳过。损坏或非对象格式的 `parse_meta` 降级到 `legacy_unlocated` 迁移，不覆盖原始字段。
- 幂等验证：`test_legacy_document_migration_is_idempotent_and_keeps_learning_rows` 连续调用回填两次，最终每门课程仍只有一份文档，原 `LearningSession` 仍存在。
- 历史记录验证：上述用例验证学习会话保留；规范迁移只新增教材表数据，不更新 `Course.parse_meta`、课程章节/知识点或会话内容。
- 事务验证：新导入在现有导入事务调用 `persist_unified_document()`；完整回归包含上传失败/事务补偿测试。未对正在使用的用户数据库执行迁移或做生产库校验和对比。
- 限制：测试数据库由 pytest 临时目录提供；未采集用户生产库迁移前后计数。SQLite `create_all()` 与回填不是一条跨 DDL 的数据库事务，失败时 SQLite 新表可能已创建，但旧表数据不被重写，重启可安全重试。
