"""数据库连接、会话管理与轻量增量迁移（P0 使用 SQLite）。"""

from __future__ import annotations

import logging
from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy import inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker, with_loader_criteria
from sqlalchemy.sql.dml import Delete, Update

from ..core.config import settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""


settings.ensure_dirs()

engine = create_engine(
    settings.resolved_database_url,
    echo=False,
    future=True,
    connect_args={"check_same_thread": False} if settings.resolved_database_url.startswith("sqlite") else {},
)


@event.listens_for(engine, "connect")
def _configure_sqlite(dbapi_connection, _connection_record):  # pragma: no cover - 驱动层回调
    if not settings.resolved_database_url.startswith("sqlite"):
        return
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


@event.listens_for(Session, "do_orm_execute")
def _scope_tenant_queries(execute_state) -> None:
    owner_id = execute_state.session.info.get("owner_id")
    if owner_id is None:
        return
    statement = execute_state.statement
    if execute_state.is_select:
        from .models import TenantOwned

        execute_state.statement = statement.options(
            with_loader_criteria(TenantOwned, lambda row: row.owner_id == owner_id, include_aliases=True)
        )
    elif isinstance(statement, (Update, Delete)) and "owner_id" in statement.table.c:
        execute_state.statement = statement.where(statement.table.c.owner_id == owner_id)


@event.listens_for(Session, "before_flush")
def _stamp_tenant_rows(session: Session, _flush_context, _instances) -> None:
    from .models import TenantOwned

    owner_id = session.info.get("owner_id")
    for row in session.new:
        if isinstance(row, TenantOwned):
            if owner_id is not None and row.owner_id not in (None, owner_id):
                raise PermissionError("Cannot create data owned by another account")
            if owner_id is not None:
                row.owner_id = owner_id
    for row in session.dirty:
        if isinstance(row, TenantOwned) and session.is_modified(row, include_collections=False):
            history = inspect(row).attrs.owner_id.history
            if history.has_changes():
                raise PermissionError("Cannot change data ownership")


def _column_names(conn, table: str) -> set[str]:
    rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    return {str(row[1]) for row in rows}


# P1.2 增量迁移：只做「加列」，不改名、不删列，因此不会丢用户数据。
# 键是表名，值是 {列名: ALTER 语句}。create_all() 不会给已存在的表补列，
# 所以老库启动时必须靠这里补齐（新库由 create_all 直接建成完整结构）。
_COLUMN_MIGRATIONS: dict[str, dict[str, str]] = {
    "courses": {
        "icon": "ALTER TABLE courses ADD COLUMN icon VARCHAR(16) NOT NULL DEFAULT ''",
        "last_studied_at": "ALTER TABLE courses ADD COLUMN last_studied_at DATETIME",
    },
    "knowledge_points": {
        "last_studied_at": "ALTER TABLE knowledge_points ADD COLUMN last_studied_at DATETIME",
        "completion_source": "ALTER TABLE knowledge_points ADD COLUMN completion_source VARCHAR(24)",
        "mastery_state": "ALTER TABLE knowledge_points ADD COLUMN mastery_state VARCHAR(24) NOT NULL DEFAULT 'NOT_STARTED'",
        "mastery_updated_at": "ALTER TABLE knowledge_points ADD COLUMN mastery_updated_at DATETIME",
    },
    # P1.6：教学流程版本与活动级计数。旧会话保持 1，不重写历史。
    "teaching_progress": {
        "pipeline_version": "ALTER TABLE teaching_progress ADD COLUMN pipeline_version INTEGER NOT NULL DEFAULT 1",
        "stage_counters": "ALTER TABLE teaching_progress ADD COLUMN stage_counters TEXT NOT NULL DEFAULT '{}'",
    },
    # P1.6-F：长期掌握证据与错题活动类型。
    "mastery_history": {
        "evidence_type": "ALTER TABLE mastery_history ADD COLUMN evidence_type VARCHAR(32) NOT NULL DEFAULT 'STATE_CHANGE'",
        "stage": "ALTER TABLE mastery_history ADD COLUMN stage VARCHAR(32) NOT NULL DEFAULT ''",
        "activity_type": "ALTER TABLE mastery_history ADD COLUMN activity_type VARCHAR(32)",
        "verdict": "ALTER TABLE mastery_history ADD COLUMN verdict VARCHAR(24)",
        "hint_count": "ALTER TABLE mastery_history ADD COLUMN hint_count INTEGER NOT NULL DEFAULT 0",
        "round_number": "ALTER TABLE mastery_history ADD COLUMN round_number INTEGER NOT NULL DEFAULT 0",
        "pipeline_version": "ALTER TABLE mastery_history ADD COLUMN pipeline_version INTEGER NOT NULL DEFAULT 1",
    },
    "mistake_records": {
        "activity_type": "ALTER TABLE mistake_records ADD COLUMN activity_type VARCHAR(32)",
    },
}

_TENANT_TABLES = (
    "model_configs", "courses", "chapters", "knowledge_points", "learning_sessions", "chat_messages",
    "teaching_progress", "teaching_operations", "teaching_events", "teaching_evaluations", "materials",
    "material_documents", "material_nodes", "material_node_points", "diagrams", "formula_contents",
    "teaching_activity_instances", "learning_activities", "mastery_history", "mistake_records",
    "mistake_occurrences", "learning_breakpoints", "learning_events", "vision_analyses",
)

_TENANT_OWNER_BACKFILLS = (
    ("chapters", "courses", "course_id", "id"),
    ("knowledge_points", "chapters", "chapter_id", "id"),
    ("learning_sessions", "courses", "course_id", "id"),
    ("chat_messages", "learning_sessions", "session_id", "id"),
    ("teaching_progress", "learning_sessions", "session_id", "id"),
    ("teaching_operations", "learning_sessions", "session_id", "id"),
    ("teaching_events", "learning_sessions", "session_id", "id"),
    ("teaching_evaluations", "learning_sessions", "session_id", "id"),
    ("materials", "courses", "course_id", "id"),
    ("material_documents", "courses", "course_id", "id"),
    ("material_nodes", "material_documents", "document_id", "id"),
    ("material_node_points", "material_nodes", "node_id", "id"),
    ("diagrams", "material_documents", "document_id", "id"),
    ("formula_contents", "material_documents", "document_id", "id"),
    ("teaching_activity_instances", "learning_sessions", "session_id", "id"),
    ("learning_activities", "learning_sessions", "session_id", "id"),
    ("mastery_history", "courses", "course_id", "id"),
    ("mistake_records", "courses", "course_id", "id"),
    ("mistake_occurrences", "learning_sessions", "session_id", "id"),
    ("learning_breakpoints", "learning_sessions", "session_id", "id"),
    ("learning_events", "courses", "course_id", "id"),
    ("vision_analyses", "materials", "material_id", "id"),
)


def _backfill_tenant_owners() -> None:
    """Keep lazily generated legacy child rows inside their parent's account."""
    with engine.begin() as conn:
        for table, parent, foreign_key, parent_key in _TENANT_OWNER_BACKFILLS:
            conn.execute(text(
                f"UPDATE {table} SET owner_id=(SELECT owner_id FROM {parent} "
                f"WHERE {parent}.{parent_key}={table}.{foreign_key}) "
                f"WHERE owner_id IS NULL AND EXISTS (SELECT 1 FROM {parent} "
                f"WHERE {parent}.{parent_key}={table}.{foreign_key} AND owner_id IS NOT NULL)"
            ))

# P1.2 把旧的两种状态并入四态模型（learning → in_progress，mastered → completed）。
_STATUS_ALIASES = {"learning": "in_progress", "mastered": "completed"}


def _ensure_columns() -> None:
    """给已存在的表补上 P1.2 新增的列（幂等）。"""
    with engine.begin() as conn:
        for table, columns in _COLUMN_MIGRATIONS.items():
            existing = _column_names(conn, table)
            if not existing:
                continue  # 表还不存在，交给 create_all
            for column, ddl in columns.items():
                if column in existing:
                    continue
                conn.execute(text(ddl))
                logger.info("增量迁移：%s 表新增列 %s", table, column)
        for table in _TENANT_TABLES:
            existing = _column_names(conn, table)
            if existing and "owner_id" not in existing:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN owner_id INTEGER REFERENCES users(id) ON DELETE CASCADE"))
                logger.info("增量迁移：%s 表新增列 owner_id", table)
            if existing:
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_owner_id ON {table}(owner_id)"))
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_model_configs_owner_default ON model_configs(owner_id) WHERE is_default = 1 AND owner_id IS NOT NULL"))
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_model_configs_owner_default ON model_configs(owner_id) WHERE is_default = 1 AND owner_id IS NOT NULL"))


def _migrate_learning_status() -> None:
    """把历史状态值归一到 P1.2 的四态命名（幂等）。"""
    with engine.begin() as conn:
        if not _column_names(conn, "knowledge_points"):
            return
        for old, new in _STATUS_ALIASES.items():
            result = conn.execute(
                text("UPDATE knowledge_points SET learning_status = :new WHERE learning_status = :old"),
                {"new": new, "old": old},
            )
            if result.rowcount:
                logger.info("增量迁移：learning_status %s → %s（%s 行）", old, new, result.rowcount)


def _backfill_mastery() -> None:
    """把已有教学进度回填为掌握状态（幂等，只填补 NOT_STARTED）。

    - 已有 teaching_progress 的知识点复制其 mastery_state；
    - 通过 VERIFY 的已完成知识点补为 INDEPENDENT。
    历史手工完成（legacy_manual）没有教学证据，不推断为已掌握。
    """
    with engine.begin() as conn:
        if not _column_names(conn, "knowledge_points"):
            return
        has_progress = bool(_column_names(conn, "teaching_progress"))
        if has_progress:
            conn.execute(text("""
                UPDATE knowledge_points
                   SET mastery_state = (
                       SELECT tp.mastery_state
                         FROM teaching_progress tp
                         JOIN learning_sessions ls ON ls.id = tp.session_id
                        WHERE ls.knowledge_point_id = knowledge_points.id
                        ORDER BY tp.last_activity_at DESC
                        LIMIT 1
                   ),
                   mastery_updated_at = CURRENT_TIMESTAMP
                 WHERE mastery_state = 'NOT_STARTED'
                   AND EXISTS (
                       SELECT 1 FROM teaching_progress tp
                         JOIN learning_sessions ls ON ls.id = tp.session_id
                        WHERE ls.knowledge_point_id = knowledge_points.id
                          AND tp.mastery_state != 'NOT_STARTED'
                   )
            """))
        conn.execute(text("""
            UPDATE knowledge_points
               SET mastery_state = 'INDEPENDENT', mastery_updated_at = CURRENT_TIMESTAMP
             WHERE mastery_state = 'NOT_STARTED'
               AND learning_status = 'completed'
               AND completion_source = 'verified'
        """))
        if _column_names(conn, "mastery_history"):
            conn.execute(text("""
                INSERT INTO mastery_history
                    (course_id, knowledge_point_id, session_id, activity_id, from_state, to_state,
                     evidence_type, stage, hint_count, round_number, pipeline_version, reason, evidence, created_at)
                SELECT ch.course_id, kp.id, NULL, NULL, 'NOT_STARTED', kp.mastery_state,
                       'STATE_CHANGE', '', 0, 0, 1,
                       '迁移：根据已有教学进度或已验证完成记录回填', '{}', CURRENT_TIMESTAMP
                  FROM knowledge_points kp
                  JOIN chapters ch ON ch.id = kp.chapter_id
                 WHERE kp.mastery_state != 'NOT_STARTED'
                   AND NOT EXISTS (SELECT 1 FROM mastery_history mh WHERE mh.knowledge_point_id = kp.id)
            """))


def init_db() -> None:
    """建库建表 + 增量迁移（幂等）。仍不引入迁移框架，见 docs/DATABASE.md 第 5 节。"""
    settings.ensure_dirs()
    from . import models  # noqa: F401  - 导入以注册表结构

    Base.metadata.create_all(bind=engine)
    _ensure_columns()
    _migrate_model_config_name_scope()
    _migrate_learning_status()
    with engine.begin() as conn:
        conn.execute(text("UPDATE knowledge_points SET completion_source='legacy_manual' WHERE learning_status='completed' AND completion_source IS NULL"))
    _backfill_mastery()
    from ..services.unified_material import ensure_diagram_records, ensure_formula_records, ensure_unified_documents
    with SessionLocal() as session:
        migrated = ensure_unified_documents(session)
        formula_count = ensure_formula_records(session)
        diagram_count = ensure_diagram_records(session)
        session.commit()
        if migrated:
            logger.info("unified material backfill: %s courses", migrated)
        if formula_count:
            logger.info("formula content backfill: %s formulae", formula_count)
        if diagram_count:
            logger.info("diagram structure backfill: %s diagrams", diagram_count)
    _backfill_tenant_owners()
    logger.info("数据库就绪: %s", settings.resolved_database_url)


def _migrate_model_config_name_scope() -> None:
    """Replace the legacy global name constraint with per-owner uniqueness."""
    with engine.connect() as conn:
        indexes = conn.execute(text("PRAGMA index_list(model_configs)")).fetchall()
        global_unique = any(
            row[2]
            and [column[2] for column in conn.execute(text(f"PRAGMA index_info('{row[1]}')")).fetchall()] == ["name"]
            for row in indexes
        )
        if not global_unique:
            return
        conn.commit()
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
        conn.commit()
        try:
            with conn.begin():
                from .models import ModelConfig
                from sqlalchemy import MetaData

                replacement_metadata = MetaData()
                from .models import User

                User.__table__.to_metadata(replacement_metadata)
                replacement = ModelConfig.__table__.to_metadata(replacement_metadata, name="model_configs_new")
                replacement.indexes.clear()
                replacement.create(bind=conn)
                columns = [column.name for column in ModelConfig.__table__.columns]
                existing = _column_names(conn, "model_configs")
                selected = [name if name in existing else "NULL AS " + name for name in columns]
                conn.execute(text("INSERT INTO model_configs_new (" + ", ".join(columns) + ") SELECT "
                    + ", ".join(selected) + " FROM model_configs"))
                conn.execute(text("DROP TABLE model_configs"))
                conn.execute(text("ALTER TABLE model_configs_new RENAME TO model_configs"))
                for index in ModelConfig.__table__.indexes:
                    index.create(bind=conn, checkfirst=True)
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            conn.commit()
        except Exception:
            conn.rollback()
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            conn.commit()
            raise


def get_session() -> Iterator[Session]:
    """FastAPI 依赖：每个请求一个 Session，结束后自动关闭。"""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def tenant_session(owner_id: int) -> Session:
    session = SessionLocal()
    session.info["owner_id"] = owner_id
    return session


def check_database() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - 健康检查只关心可用性
        logger.exception("数据库健康检查失败")
        return False
