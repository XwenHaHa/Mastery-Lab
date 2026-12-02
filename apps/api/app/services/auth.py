"""Account password, session and invitation primitives."""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from ..core.config import settings
from ..db.models import AuthSession, LoginThrottle, User

_HASHER = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1)
_DUMMY_HASH = _HASHER.hash(secrets.token_urlsafe(32))
_EMAIL_PATTERN = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,}$")
_TENANT_TABLES = (
    "model_configs", "courses", "chapters", "knowledge_points", "learning_sessions", "chat_messages",
    "teaching_progress", "teaching_operations", "teaching_events", "teaching_evaluations", "materials",
    "material_documents", "material_nodes", "material_node_points", "diagrams", "formula_contents",
    "teaching_activity_instances", "learning_activities", "mastery_history", "mistake_records",
    "mistake_occurrences", "learning_breakpoints", "learning_events", "vision_analyses",
)


class AccountError(ValueError):
    pass


class LoginThrottled(RuntimeError):
    pass


def normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if len(normalized) > 254 or not _EMAIL_PATTERN.fullmatch(normalized):
        raise AccountError("请输入有效的邮箱地址")
    return normalized


def validate_password(password: str) -> None:
    if len(password) < 12 or len(password) > 256:
        raise AccountError("密码长度必须为 12 到 256 个字符")


def hash_password(password: str) -> str:
    validate_password(password)
    return _HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _HASHER.verify(password_hash, password)
    except (InvalidHashError, VerificationError, VerifyMismatchError):
        return False


def create_initial_admin(session: Session, email: str, password: str) -> User:
    session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    if session.scalar(select(User.id).limit(1)) is not None:
        raise AccountError("管理员已初始化；请登录后通过用户管理创建账号")
    validate_password(password)
    user = User(email=normalize_email(email), password_hash=hash_password(password), role="admin")
    session.add(user)
    session.flush()
    for table in _TENANT_TABLES:
        session.execute(text(f"UPDATE {table} SET owner_id=:owner_id WHERE owner_id IS NULL"), {"owner_id": user.id})
    session.commit()
    session.refresh(user)
    return user


def create_invited_user(session: Session, email: str, role: str = "user") -> tuple[User, str]:
    normalized = normalize_email(email)
    if role not in {"admin", "user"}:
        raise AccountError("用户角色无效")
    if session.scalar(select(User.id).where(User.email == normalized)) is not None:
        raise AccountError("该邮箱已注册")
    temporary_password = secrets.token_urlsafe(18)
    user = User(
        email=normalized,
        password_hash=hash_password(temporary_password),
        role=role,
        must_change_password=True,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user, temporary_password


def reset_user_password(session: Session, user: User) -> str:
    temporary_password = secrets.token_urlsafe(18)
    user.password_hash = hash_password(temporary_password)
    user.must_change_password = True
    user.updated_at = datetime.now(timezone.utc)
    revoke_user_sessions(session, user.id)
    session.commit()
    return temporary_password


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def session_expired(expires_at: datetime) -> bool:
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at <= datetime.now(timezone.utc)


def issue_session(session: Session, user: User) -> tuple[AuthSession, str]:
    token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    record = AuthSession(
        user_id=user.id,
        token_hash=_digest(token),
        csrf_token=csrf_token,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.auth_session_hours),
    )
    session.add(record)
    session.commit()
    return record, token


def find_session(session: Session, token: str | None) -> tuple[AuthSession, User] | None:
    if not token:
        return None
    record = session.scalar(select(AuthSession).where(AuthSession.token_hash == _digest(token)))
    if record is None or session_expired(record.expires_at):
        if record is not None:
            session.delete(record)
            session.commit()
        return None
    user = session.get(User, record.user_id)
    if user is None or not user.is_active:
        session.delete(record)
        session.commit()
        return None
    return record, user


def revoke_user_sessions(session: Session, user_id: int) -> None:
    session.execute(delete(AuthSession).where(AuthSession.user_id == user_id))


def _throttle_keys(email: str, address: str) -> tuple[str, str]:
    return _digest("email:" + email), _digest("address:" + address)


def is_login_throttled(session: Session, email: str, address: str) -> bool:
    now = datetime.now(timezone.utc)
    for key in _throttle_keys(email, address):
        row = session.get(LoginThrottle, key)
        if row is not None and row.locked_until is not None:
            locked_until = row.locked_until
            if locked_until.tzinfo is None:
                locked_until = locked_until.replace(tzinfo=timezone.utc)
            if locked_until > now:
                return True
    return False


def record_login_failure(session: Session, email: str, address: str) -> bool:
    now = datetime.now(timezone.utc)
    locked = False
    for key in _throttle_keys(email, address):
        row = session.get(LoginThrottle, key)
        if row is None:
            row = LoginThrottle(key=key, failed_attempts=0)
            session.add(row)
        row.failed_attempts += 1
        if row.failed_attempts >= settings.auth_login_attempts:
            row.locked_until = now + timedelta(minutes=settings.auth_lock_minutes)
            locked = True
    session.commit()
    return locked


def clear_login_failures(session: Session, email: str, address: str) -> None:
    for key in _throttle_keys(email, address):
        row = session.get(LoginThrottle, key)
        if row is not None:
            session.delete(row)
    session.commit()


def verify_login(session: Session, email: str, password: str, address: str) -> User | None:
    normalized = email.strip().lower()[:254]
    if is_login_throttled(session, normalized, address):
        raise LoginThrottled("登录尝试过多，请稍后再试")
    user = session.scalar(select(User).where(User.email == normalized))
    password_ok = verify_password(user.password_hash if user else _DUMMY_HASH, password)
    if user is None or not user.is_active or not password_ok:
        record_login_failure(session, normalized, address)
        return None
    clear_login_failures(session, normalized, address)
    return user
