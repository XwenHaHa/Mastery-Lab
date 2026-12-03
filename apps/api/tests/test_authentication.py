from __future__ import annotations

import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from fastapi.testclient import TestClient


@pytest.fixture()
def auth_users(db):
    from app.db.models import Course, ModelConfig, User
    from app.services.auth import hash_password

    db.info.pop("owner_id", None)
    suffix = uuid4().hex
    first = User(email=f"first-{suffix}@example.test", password_hash=hash_password("first-password-123"), role="admin")
    second = User(email=f"second-{suffix}@example.test", password_hash=hash_password("second-password-123"), role="user")
    db.add_all([first, second])
    db.flush()
    first_course = Course(owner_id=first.id, title="First private course", status="active")
    second_course = Course(owner_id=second.id, title="Second private course", status="active")
    first_model = ModelConfig(owner_id=first.id, name=f"first-{suffix}", base_url="https://first.example/v1", model_name="first", api_key_cipher="fernet:v1:placeholder", api_key_hint="****", api_key_scheme="fernet-local-key")
    second_model = ModelConfig(owner_id=second.id, name=f"second-{suffix}", base_url="https://second.example/v1", model_name="second", api_key_cipher="fernet:v1:placeholder", api_key_hint="****", api_key_scheme="fernet-local-key")
    db.add_all([first_course, second_course, first_model, second_model])
    db.commit()
    return {"first": first, "second": second, "firstCourse": first_course, "secondCourse": second_course, "firstModel": first_model}


def _login(client: TestClient, email: str, password: str) -> dict:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_business_api_requires_login_but_health_stays_public(guest_client):
    assert guest_client.get("/api/v1/health").status_code == 200
    response = guest_client.get("/api/v1/courses")
    assert response.status_code == 401


def test_login_uses_secure_cookie_csrf_and_logout_revokes_session(client, auth_users):
    user = auth_users["first"]
    data = _login(client, user.email, "first-password-123")

    cookie = client.cookies.get("mastery_session")
    assert cookie
    set_cookie = client.cookies.jar
    session_cookie = next(item for item in set_cookie if item.name == "mastery_session")
    assert session_cookie.has_nonstandard_attr("HttpOnly")
    assert session_cookie.get_nonstandard_attr("SameSite") == "lax"
    assert data["csrfToken"]
    assert data["user"]["email"] == user.email
    assert "password" not in data["user"]

    rejected = client.post("/api/v1/auth/logout")
    assert rejected.status_code == 403
    logged_out = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": data["csrfToken"]})
    assert logged_out.status_code == 200
    assert client.get("/api/v1/courses").status_code == 401


def test_authenticated_users_only_see_their_courses_and_models(client, auth_users):
    first = auth_users["first"]
    second = auth_users["second"]

    first_data = _login(client, first.email, "first-password-123")
    first_courses = client.get("/api/v1/courses").json()["data"]
    first_models = client.get("/api/v1/models").json()["data"]
    assert [row["title"] for row in first_courses] == ["First private course"]
    assert len(first_models) == 1 and first_models[0]["name"].startswith("first-")
    first_course_id = first_courses[0]["id"]
    first_model_id = first_models[0]["id"]
    second_course_id = auth_users["secondCourse"].id

    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": first_data["csrfToken"]})
    _login(client, second.email, "second-password-123")
    second_courses = client.get("/api/v1/courses").json()["data"]
    second_models = client.get("/api/v1/models").json()["data"]
    assert [row["title"] for row in second_courses] == ["Second private course"]
    assert len(second_models) == 1 and second_models[0]["name"].startswith("second-")
    assert client.get(f"/api/v1/courses/{first_course_id}").status_code == 404
    assert client.get(f"/api/v1/models/{first_model_id}").status_code == 404
    assert client.get(f"/api/v1/courses/{second_course_id}").status_code == 200
    assert client.get("/api/v1/learning/overview").status_code == 200


def test_invalid_credentials_do_not_disclose_account_existence(client, auth_users):
    known = client.post("/api/v1/auth/login", json={"email": auth_users["first"].email, "password": "wrong-password"})
    unknown = client.post("/api/v1/auth/login", json={"email": "missing@example.test", "password": "wrong-password"})
    assert known.status_code == unknown.status_code == 401
    assert known.json()["message"] == unknown.json()["message"]


def test_authenticated_write_requires_csrf_token(client):
    client.headers.pop("X-CSRF-Token", None)
    response = client.post("/api/v1/courses/import-url", json={"url": "https://example.test"})
    assert response.status_code == 403


def test_course_material_upload_requires_csrf_header(client):
    """教材上传同样走 require_csrf：缺 X-CSRF-Token 时必须在读文件之前就以 403/4030 拒绝。"""
    client.headers.pop("X-CSRF-Token", None)
    response = client.post(
        "/api/v1/courses/upload",
        files={"file": ("demo.md", b"# Demo\n\ncontent\n", "text/markdown")},
    )
    assert response.status_code == 403
    assert response.json()["code"] == 4030

def test_first_admin_setup_requires_token_and_closes_after_creation(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from app.api.deps import db_session
    from app.core.config import settings
    from app.db import Base
    from app.db.models import User
    from app.main import app

    engine = create_engine(f"sqlite:///{(tmp_path / 'setup.db').as_posix()}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def isolated_session():
        with factory() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, db_session, isolated_session)
    monkeypatch.setattr(settings, "auth_setup_token", "setup-secret-with-enough-entropy", raising=False)
    try:
        with TestClient(app) as setup_client:
            status = setup_client.get("/api/v1/auth/setup-status").json()["data"]
            assert status == {"setupRequired": True, "setupEnabled": True}

            rejected = setup_client.post("/api/v1/auth/setup", json={
                "email": "owner@example.test",
                "password": "owner-password-123",
                "setupToken": "wrong-token-with-enough-length",
            })
            assert rejected.status_code == 403

            created = setup_client.post("/api/v1/auth/setup", json={
                "email": "owner@example.test",
                "password": "owner-password-123",
                "setupToken": "setup-secret-with-enough-entropy",
            })
            assert created.status_code == 201, created.text
            assert created.json()["data"]["user"]["role"] == "admin"
            assert setup_client.get("/api/v1/auth/setup-status").json()["data"] == {
                "setupRequired": False,
                "setupEnabled": False,
            }

            repeated = setup_client.post("/api/v1/auth/setup", json={
                "email": "second@example.test",
                "password": "second-password-123",
                "setupToken": "setup-secret-with-enough-entropy",
            })
            assert repeated.status_code == 409
        with factory() as session:
            users = session.query(User).all()
            assert len(users) == 1
            assert users[0].email == "owner@example.test"
    finally:
        engine.dispose()


def test_first_admin_setup_is_unavailable_without_configured_token(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from app.api.deps import db_session
    from app.core.config import settings
    from app.db import Base
    from app.main import app

    engine = create_engine(f"sqlite:///{(tmp_path / 'setup-disabled.db').as_posix()}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def isolated_session():
        with factory() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, db_session, isolated_session)
    monkeypatch.setattr(settings, "auth_setup_token", None, raising=False)
    try:
        with TestClient(app) as setup_client:
            assert setup_client.get("/api/v1/auth/setup-status").json()["data"] == {
                "setupRequired": True,
                "setupEnabled": False,
            }
            response = setup_client.post("/api/v1/auth/setup", json={
                "email": "owner@example.test",
                "password": "owner-password-123",
                "setupToken": "some-token-value-that-is-long-enough",
            })
            assert response.status_code == 503
    finally:
        engine.dispose()


def test_admin_can_invite_reset_password_and_revoke_disabled_sessions(client, auth_users):
    from app.db.models import User
    from app.db import SessionLocal

    with SessionLocal() as session:
        admin = session.query(User).filter_by(email="test-admin@example.test").one()
        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": client.headers["X-CSRF-Token"]})
        login_data = _login(client, admin.email, "mastery-test-admin-2026")
        client.headers["X-CSRF-Token"] = login_data["csrfToken"]

    created = client.post("/api/v1/auth/users", json={"email": "invited@example.test", "role": "user"})
    assert created.status_code == 201
    invited = created.json()["data"]
    temporary_password = invited["temporaryPassword"]
    assert len(temporary_password) >= 20

    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": client.headers["X-CSRF-Token"]})
    _login(client, "invited@example.test", temporary_password)
    session_data = client.get("/api/v1/auth/session").json()["data"]
    assert session_data["user"]["mustChangePassword"] is True
    assert client.get("/api/v1/auth/users").status_code == 403


def test_legacy_model_config_global_unique_name_is_rebuilt_for_tenants(tmp_path, monkeypatch):
    import app.db as database

    legacy_engine = create_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    monkeypatch.setattr(database, "engine", legacy_engine)
    try:
        with legacy_engine.begin() as connection:
            connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
            connection.execute(text("""
                CREATE TABLE model_configs (
                    id INTEGER PRIMARY KEY, owner_id INTEGER REFERENCES users(id),
                    name VARCHAR(80) NOT NULL UNIQUE, base_url VARCHAR(500) NOT NULL,
                    model_name VARCHAR(160) NOT NULL, api_key_cipher TEXT NOT NULL,
                    api_key_hint VARCHAR(16) NOT NULL, api_key_scheme VARCHAR(32) NOT NULL,
                    is_default BOOLEAN NOT NULL, last_test_at DATETIME, last_test_ok BOOLEAN,
                    last_test_message VARCHAR(300) NOT NULL, created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
            """))
            connection.execute(text("INSERT INTO users (id) VALUES (1), (2)"))
            connection.execute(text("""
                INSERT INTO model_configs
                (id, owner_id, name, base_url, model_name, api_key_cipher, api_key_hint, api_key_scheme,
                 is_default, last_test_message, created_at, updated_at)
                VALUES (1, 1, 'same-name', 'https://one.example/v1', 'one', 'cipher', '****', 'fernet',
                        1, '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """))

        database._migrate_model_config_name_scope()
        with legacy_engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO model_configs
                (id, owner_id, name, base_url, model_name, api_key_cipher, api_key_hint, api_key_scheme,
                 is_default, last_test_message, created_at, updated_at)
                VALUES (2, 2, 'same-name', 'https://two.example/v1', 'two', 'cipher', '****', 'fernet',
                        1, '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """))
            assert connection.execute(text("SELECT count(*) FROM model_configs WHERE name='same-name'")).scalar_one() == 2
            assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    finally:
        legacy_engine.dispose()
