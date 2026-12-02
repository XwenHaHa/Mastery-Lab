"""Invite-only authentication endpoints."""

from __future__ import annotations

import hmac
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core.config import settings
from ...core.response import ApiResponse, success
from ...db.models import AuthSession, User
from ...services.auth import (
    AccountError,
    create_initial_admin,
    create_invited_user,
    find_session,
    issue_session,
    LoginThrottled,
    revoke_user_sessions,
    reset_user_password,
    validate_password,
    verify_login,
    verify_password,
)
from ..deps import db_session

router = APIRouter(prefix="/auth", tags=["authentication"])


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=256)


class InitialAdminSetupRequest(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=12, max_length=256)
    setup_token: str = Field(min_length=24, max_length=256, alias="setupToken")


class PasswordChangeRequest(BaseModel):
    current_password: str | None = Field(default=None, max_length=256, alias="currentPassword")
    new_password: str = Field(min_length=12, max_length=256, alias="newPassword")


class UserCreateRequest(BaseModel):
    email: str = Field(max_length=254)
    role: str = Field(default="user", pattern="^(admin|user)$")


def user_payload(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "isActive": user.is_active,
        "mustChangePassword": user.must_change_password,
        "createdAt": user.created_at.isoformat() if user.created_at else None,
    }


def optional_current_user(request: Request, session: Session = Depends(db_session)) -> User | None:
    auth_session = find_session(session, request.cookies.get(settings.auth_cookie_name))
    if auth_session is None:
        return None
    record, user = auth_session
    session.info["owner_id"] = user.id
    request.state.current_user = user
    request.state.auth_session = record
    return user


def require_current_user(user: User | None = Depends(optional_current_user)) -> User:
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    return user


def require_admin(user: User = Depends(require_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return user


def require_csrf(request: Request, user: User = Depends(require_current_user)) -> User:
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return user
    auth_session: AuthSession = request.state.auth_session
    supplied = request.headers.get("X-CSRF-Token", "")
    if not supplied or not hmac.compare_digest(supplied, auth_session.csrf_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF 校验失败")
    return user


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        settings.auth_cookie_name,
        token,
        max_age=settings.auth_session_hours * 3600,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )


@router.get("/session", response_model=ApiResponse[dict])
def get_session(request: Request, user: User | None = Depends(optional_current_user)) -> ApiResponse:
    if user is None:
        return success({"user": None, "csrfToken": None})
    return success({"user": user_payload(user), "csrfToken": request.state.auth_session.csrf_token})


@router.get("/setup-status", response_model=ApiResponse[dict])
def get_setup_status(session: Session = Depends(db_session)) -> ApiResponse:
    setup_required = session.scalar(select(User.id).limit(1)) is None
    return success({"setupRequired": setup_required, "setupEnabled": setup_required and bool(settings.auth_setup_token)})


@router.post("/setup", response_model=ApiResponse[dict], status_code=status.HTTP_201_CREATED)
def setup_initial_admin(payload: InitialAdminSetupRequest, session: Session = Depends(db_session)) -> ApiResponse:
    configured_token = settings.auth_setup_token
    if not configured_token:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="??????????")
    if not hmac.compare_digest(configured_token, payload.setup_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="???????")
    try:
        user = create_initial_admin(session, payload.email, payload.password)
    except AccountError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="??????????????") from exc
    return success({"user": user_payload(user)}, message="??????")


@router.post("/login", response_model=ApiResponse[dict])
def login(payload: LoginRequest, request: Request, response: Response, session: Session = Depends(db_session)) -> ApiResponse:
    address = request.client.host if request.client else "unknown"
    try:
        user = verify_login(session, payload.email, payload.password, address)
    except LoginThrottled as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc), headers={"Retry-After": str(settings.auth_lock_minutes * 60)}) from exc
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="邮箱或密码错误，或登录暂时受限")
    record, token = issue_session(session, user)
    _set_cookie(response, token)
    return success({"user": user_payload(user), "csrfToken": record.csrf_token})


@router.post("/logout", response_model=ApiResponse[None], dependencies=[Depends(require_csrf)])
def logout(request: Request, response: Response, session: Session = Depends(db_session)) -> ApiResponse:
    record: AuthSession = request.state.auth_session
    session.delete(record)
    session.commit()
    response.delete_cookie(settings.auth_cookie_name, path="/", httponly=True, secure=settings.auth_cookie_secure, samesite="lax")
    return success(None, message="已退出登录")


@router.put("/password", response_model=ApiResponse[None], dependencies=[Depends(require_csrf)])
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    response: Response,
    user: User = Depends(require_current_user),
    session: Session = Depends(db_session),
) -> ApiResponse:
    if not user.must_change_password and (
        payload.current_password is None or not verify_password(user.password_hash, payload.current_password)
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前密码不正确")
    try:
        validate_password(payload.new_password)
    except AccountError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    from ...services.auth import hash_password

    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    user.updated_at = datetime.now(timezone.utc)
    revoke_user_sessions(session, user.id)
    session.commit()
    response.delete_cookie(settings.auth_cookie_name, path="/", httponly=True, secure=settings.auth_cookie_secure, samesite="lax")
    return success(None, message="密码已更新，请重新登录")


@router.get("/users", response_model=ApiResponse[list[dict]])
def list_users(_admin: User = Depends(require_admin), session: Session = Depends(db_session)) -> ApiResponse:
    users = session.scalars(select(User).order_by(User.created_at, User.id)).all()
    return success([user_payload(user) for user in users])


@router.post("/users", response_model=ApiResponse[dict], status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_csrf)])
def create_user(
    payload: UserCreateRequest,
    _admin: User = Depends(require_admin),
    session: Session = Depends(db_session),
) -> ApiResponse:
    try:
        user, temporary_password = create_invited_user(session, payload.email, payload.role)
    except AccountError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return success({"user": user_payload(user), "temporaryPassword": temporary_password})


@router.patch("/users/{user_id}/disable", response_model=ApiResponse[dict], dependencies=[Depends(require_csrf)])
def disable_user(
    user_id: int,
    admin: User = Depends(require_admin),
    session: Session = Depends(db_session),
) -> ApiResponse:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if user.id == admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能停用当前管理员账号")
    if user.role == "admin" and user.is_active:
        active_admins = session.scalar(select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True)))
        if active_admins <= 1:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="至少保留一个启用的管理员")
    user.is_active = False
    revoke_user_sessions(session, user.id)
    session.commit()
    return success(user_payload(user))


@router.post("/users/{user_id}/reset-password", response_model=ApiResponse[dict], dependencies=[Depends(require_csrf)])
def reset_password(
    user_id: int,
    admin: User = Depends(require_admin),
    session: Session = Depends(db_session),
) -> ApiResponse:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if user.id == admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请使用账号安全页面修改自己的密码")
    temporary_password = reset_user_password(session, user)
    return success({"user": user_payload(user), "temporaryPassword": temporary_password})
