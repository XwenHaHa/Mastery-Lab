"""应用配置：环境变量 > .env > 代码默认值。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# apps/api/app/core/config.py -> apps/api
API_ROOT = Path(__file__).resolve().parents[2]
# apps/api -> 仓库根目录
REPO_ROOT = API_ROOT.parents[1]


class Settings(BaseSettings):
    """全局配置。所有变量使用 MASTERY_LAB_ 前缀。"""

    model_config = SettingsConfigDict(
        env_prefix="MASTERY_LAB_",
        env_file=str(API_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Mastery Lab API"
    app_version: str = "0.1.0"
    api_prefix: str = "/api/v1"

    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "info"
    auth_cookie_secure: bool = False
    auth_cookie_name: str = "mastery_session"
    auth_setup_token: str | None = Field(default=None, min_length=32, max_length=256)
    auth_session_hours: int = Field(default=8, ge=1, le=168)
    auth_login_attempts: int = Field(default=5, ge=3, le=20)
    auth_lock_minutes: int = Field(default=15, ge=1, le=1440)

    data_dir: Path = Field(default=REPO_ROOT / "data")
    database_url: str | None = None

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )
    llm_timeout_seconds: float = 20.0
    # 教学对话是长回答，读超时单独放宽；连接超时仍由 httpx 的 connect 控制。
    llm_stream_timeout_seconds: float = Field(default=180.0, gt=0)
    llm_stream_total_timeout_seconds: float = Field(default=240.0, gt=0)
    llm_reply_max_tokens: int = Field(default=4096, gt=0)
    # 教学上下文预算：知识点正文与历史消息都会按字数裁剪，避免把整本教材发给模型。
    classroom_context_chars: int = Field(default=6000, ge=500)
    classroom_history_messages: int = Field(default=20, ge=2)
    classroom_history_chars: int = Field(default=14000, ge=1000)
    # 单份教材文件上限（字节），超出直接拒绝，不把超大文件读进内存
    max_material_bytes: int = 20 * 1024 * 1024
    # DOCX package / structural resource limits, before loading XML and images.
    docx_max_entries: int = Field(default=2048, ge=1)
    docx_max_uncompressed_bytes: int = Field(default=80 * 1024 * 1024, ge=1)
    docx_max_entry_bytes: int = Field(default=20 * 1024 * 1024, ge=1)
    docx_max_compression_ratio: int = Field(default=200, ge=1)
    docx_max_xml_nodes: int = Field(default=250000, ge=1)
    docx_max_source_bytes: int = Field(default=32 * 1024 * 1024, ge=1)
    docx_max_blocks: int = Field(default=20000, ge=1)
    # PPTX package limits; intentionally no looser than DOCX defaults.
    pptx_max_entries: int = Field(default=2048, ge=1)
    pptx_max_uncompressed_bytes: int = Field(default=80 * 1024 * 1024, ge=1)
    pptx_max_entry_bytes: int = Field(default=20 * 1024 * 1024, ge=1)
    pptx_max_compression_ratio: int = Field(default=200, ge=1)
    pptx_max_xml_nodes: int = Field(default=250000, ge=1)
    pptx_max_blocks: int = Field(default=20000, ge=1)
    # 单份图片/音频/视频素材上限（字节）
    max_asset_bytes: int = 50 * 1024 * 1024
    # P1.6 教学流程版本：1=旧六阶段，2=通用八阶段（默认）。只影响新会话。
    teaching_pipeline_version: int = Field(default=2, ge=1, le=2)

    # ---- 派生路径 ----
    @property
    def secrets_dir(self) -> Path:
        return self.data_dir / "secrets"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def courses_dir(self) -> Path:
        """教材原文目录（P1.1）：data/courses/<uuid>/<原文件名>。"""
        return self.data_dir / "courses"

    @property
    def materials_dir(self) -> Path:
        """课程素材目录（P1.6-G）：data/materials/<course_id>/。"""
        return self.data_dir / "materials"

    @property
    def run_dir(self) -> Path:
        return self.data_dir / "run"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "mastery_lab.db"

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{self.db_path.as_posix()}"

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.secrets_dir, self.uploads_dir, self.courses_dir, self.materials_dir, self.run_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
