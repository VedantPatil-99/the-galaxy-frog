"""Typed configuration for the Galaxy Frog application."""

import re
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import EmailStr, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from galaxy_frog.domain.providers import GEMINI_TEXT_MODELS
from galaxy_frog.domain.workspace_gemini import WorkspaceGeminiTerms

_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
_REPOSITORY_ENV_FILE = _REPOSITORY_ROOT / ".env"


class Settings(BaseSettings):
    """Configuration loaded from environment variables and an optional local .env file."""

    model_config = SettingsConfigDict(
        env_file=(_REPOSITORY_ENV_FILE, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )

    app_env: Literal["development", "test", "production"] = "development"
    database_url: SecretStr | None = None
    workspace_auth_enabled: bool = False
    supabase_url: str | None = None
    supabase_publishable_key: SecretStr | None = None
    workspace_creator_emails: tuple[EmailStr, ...] = ()
    workspace_auth_timeout_seconds: float = Field(default=5, gt=0, le=15)
    workspace_preview_storage: Literal["local", "supabase"] = "local"
    supabase_storage_secret_key: SecretStr | None = None
    workspace_document_root: Path = _REPOSITORY_ROOT / "tmp" / "workspace-documents"
    workspace_document_ocr_enabled: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    embedding_model: str = "bge-m3"
    embedding_model_revision: str = "ollama"
    generation_model: str = "qwen3:4b"
    generation_model_revision: str | None = None
    ingestion_worker_id: str | None = None
    ingestion_lease_seconds: int = Field(default=120, ge=30)
    ingestion_poll_seconds: float = Field(default=1.0, gt=0)
    job_dispatcher: Literal["local", "qstash"] = "local"
    qstash_token: SecretStr | None = None
    qstash_callback_url: str | None = None
    qstash_current_signing_key: SecretStr | None = None
    qstash_next_signing_key: SecretStr | None = None
    media_workspace_root: Path = _REPOSITORY_ROOT / "tmp" / "media"
    media_max_duration_seconds: int = Field(default=7200, ge=1)
    media_max_download_bytes: int = Field(default=268_435_456, ge=1)
    media_max_output_bytes: int = Field(default=268_435_456, ge=1)
    media_timeout_seconds: float = Field(default=600, gt=0)
    media_max_concurrency: int = Field(default=1, ge=1, le=4)
    media_retain_on_success: bool = False
    ffmpeg_executable: str = "ffmpeg"
    ffprobe_executable: str = "ffprobe"
    yt_dlp_js_runtime: Literal["node", "deno"] = "node"
    asr_provider: Literal["faster-whisper"] = "faster-whisper"
    asr_model: str = "small"
    asr_model_revision: str = "536b0662742c02347bc0e980a01041f333bce120"
    asr_device: Literal["cpu", "cuda"] = "cuda"
    asr_compute_type: Literal["int8", "int8_float16", "float16", "float32"] = "int8_float16"
    asr_max_concurrency: int = Field(default=1, ge=1, le=4)
    reranker_python: Path | None = None
    reranker_timeout_seconds: float = Field(default=120, gt=0, le=600)
    retrieval_fusion_limit: int = Field(default=30, ge=1, le=30)
    llama_cloud_api_key: SecretStr | None = None
    llama_cloud_base_url: str = "https://api.cloud.llamaindex.ai"
    ocr_timeout_seconds: float = Field(default=60.0, gt=0, le=300)
    ocr_poll_interval_seconds: float = Field(default=1.0, gt=0, le=10)
    ocr_max_poll_seconds: float = Field(default=120.0, gt=0, le=600)
    vision_ingestion_enabled: bool = True
    vision_workspace_root: Path = _REPOSITORY_ROOT / "tmp" / "vision"
    vision_max_frames: int = Field(default=120, ge=1, le=720)
    vision_timeout_seconds: float = Field(default=180, gt=0, le=600)
    visual_embedding_enabled: bool = False
    visual_python: Path | None = None
    visual_device: Literal["cpu", "cuda"] = "cuda"
    visual_timeout_seconds: float = Field(default=120, gt=0, le=600)
    external_frame_processing_enabled: bool = False
    ocr_external_frames_permitted: bool = False
    vlm_provider: Literal["disabled", "ollama", "gemini"] = "disabled"
    vlm_timeout_seconds: float = Field(default=120, gt=0, le=300)
    qwen_visual_revision: str = "afc393e3572c07db0bc84aa460d928a16c75f3fbb9ca9e0dccc4fbd2dafb573e"
    workspace_gemini_terms: WorkspaceGeminiTerms | None = None
    workspace_gemini_automatic_fallback: bool = False
    gemini_api_key: SecretStr | None = None
    gemini_project_id: str | None = None
    gemini_study_api_key: SecretStr | None = None
    gemini_study_project_id: str | None = None
    gemini_visual_api_key: SecretStr | None = None
    gemini_visual_project_id: str | None = None
    workspace_gemini_embedding_enabled: bool = False
    gemini_embedding_api_key: SecretStr | None = None
    gemini_embedding_project_id: str | None = None
    workspace_cohere_embedding_enabled: bool = False
    cohere_embedding_api_key: SecretStr | None = None
    cohere_embedding_mode: Literal["trial", "production"] = "trial"
    cohere_embedding_usd_per_million_tokens: Decimal | None = Field(default=None, gt=0)
    gemini_generation_enabled: bool = False
    gemini_study_enabled: bool = False
    gemini_generation_model: str | None = None
    gemini_generation_revision: str | None = None
    gemini_study_model: str | None = None
    gemini_study_revision: str | None = None
    gemini_generation_thinking: Literal["low", "medium", "high"] = "low"
    gemini_study_thinking: Literal["low", "medium", "high"] = "low"
    gemini_generation_max_output_tokens: int = Field(default=4096, ge=256, le=16_384)
    gemini_study_max_output_tokens: int = Field(default=4096, ge=256, le=16_384)
    gemini_study_evidence_characters: int = Field(default=12_000, ge=1400, le=48_000)
    gemini_study_excerpt_characters: int = Field(default=1200, ge=320, le=4000)
    gemini_timeout_seconds: float = Field(default=75, gt=0, le=120)
    gemini_requests_per_minute: int = Field(default=5, ge=1, le=10_000)
    gemini_input_tokens_per_minute: int = Field(default=64_000, ge=1, le=2_000_000)
    gemini_requests_per_day: int = Field(default=50, ge=1, le=1_000_000)
    gemini_visual_input_token_reservation: int = Field(default=16_384, ge=1, le=131_072)
    gemini_visual_model: str | None = None
    gemini_visual_revision: str | None = None
    cloudflare_asr_enabled: bool = False
    cloudflare_account_id: str | None = None
    cloudflare_api_token: SecretStr | None = None
    bedrock_text_enabled: bool = False
    bedrock_region: Literal["us-east-1", "us-east-2", "us-west-2"] = "us-east-1"
    aws_bearer_token_bedrock: SecretStr | None = None

    def gemini_credentials(
        self, role: Literal["generation", "study", "vision"]
    ) -> tuple[SecretStr | None, str | None]:
        if role == "study":
            return self.gemini_study_api_key, self.gemini_study_project_id
        if role == "vision" and self.gemini_visual_api_key is not None:
            return self.gemini_visual_api_key, self.gemini_visual_project_id
        return self.gemini_api_key, self.gemini_project_id

    @property
    def workspace_auth_required(self) -> bool:
        """Production cannot opt back into the unauthenticated local-development API."""

        return self.workspace_auth_enabled or self.app_env == "production"

    @property
    def cohere_embedding_rate(self) -> Decimal | None:
        if not self.workspace_cohere_embedding_enabled or self.cohere_embedding_api_key is None:
            return None
        if self.cohere_embedding_mode == "trial":
            return None if self.app_env == "production" else Decimal(0)
        return self.cohere_embedding_usd_per_million_tokens

    def verified_workspace_gemini(self) -> WorkspaceGeminiTerms | None:
        terms = self.workspace_gemini_terms
        if (
            terms is not None
            and self.gemini_api_key is not None
            and terms.credential_sha256
            == sha256(self.gemini_api_key.get_secret_value().encode()).hexdigest()
            and terms.project_id == self.gemini_project_id
            and terms.model == self.gemini_generation_model
            and terms.model in GEMINI_TEXT_MODELS
            and terms.active(datetime.now(UTC))
        ):
            return terms
        return None

    @field_validator("supabase_url")
    @classmethod
    def validate_supabase_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().rstrip("/")
        parsed = urlsplit(normalized)
        port = parsed.port
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or any(character.isspace() for character in normalized)
            or port == 0
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("SUPABASE_URL must be an HTTPS origin without credentials or a path.")
        return normalized

    @field_validator("supabase_publishable_key")
    @classmethod
    def validate_supabase_publishable_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        key = value.get_secret_value().strip()
        if not key.startswith("sb_publishable_") or not 15 < len(key) <= 4096:
            raise ValueError("Use a Supabase publishable key, not a secret or service-role key.")
        return SecretStr(key)

    @field_validator(
        "gemini_api_key",
        "gemini_study_api_key",
        "gemini_visual_api_key",
        "gemini_embedding_api_key",
        "cohere_embedding_api_key",
    )
    @classmethod
    def normalize_provider_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None or not value.get_secret_value().strip():
            return None
        return SecretStr(value.get_secret_value().strip())

    @field_validator("supabase_storage_secret_key")
    @classmethod
    def validate_supabase_storage_secret_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        key = value.get_secret_value().strip()
        if re.fullmatch(r"sb_secret_[A-Za-z0-9_-]{1,256}", key) is None:
            raise ValueError("Use a modern Supabase secret key for server storage.")
        return SecretStr(key)

    @field_validator(
        "gemini_project_id",
        "gemini_study_project_id",
        "gemini_visual_project_id",
        "gemini_embedding_project_id",
    )
    @classmethod
    def validate_gemini_project(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        if re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", value) is None:
            raise ValueError("Gemini project IDs must be valid Google Cloud project IDs")
        return value

    @model_validator(mode="after")
    def validate_gemini_visual_override(self) -> Self:
        if (self.gemini_visual_api_key is None) != (self.gemini_visual_project_id is None):
            raise ValueError(
                "GEMINI_VISUAL_API_KEY and GEMINI_VISUAL_PROJECT_ID require each other"
            )
        return self

    @field_validator("cloudflare_account_id")
    @classmethod
    def validate_cloudflare_account_id(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if re.fullmatch(r"[a-fA-F0-9]{32}", value.strip()) is None:
            raise ValueError("CLOUDFLARE_ACCOUNT_ID must be a 32-character account ID")
        return value.strip()

    @field_validator("llama_cloud_api_key")
    @classmethod
    def validate_llama_cloud_api_key(cls, value: SecretStr | None) -> SecretStr | None:
        """Normalize empty or whitespace API key to None."""
        if value is None:
            return None
        if not value.get_secret_value().strip():
            return None
        return value

    @field_validator("llama_cloud_base_url")
    @classmethod
    def validate_llama_cloud_base_url(cls, value: str) -> str:
        """Require an absolute HTTP(S) origin and discard trailing slash, query, or fragment."""
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or parsed.hostname is None:
            msg = "LLAMA_CLOUD_BASE_URL must be an absolute HTTP(S) URL"
            raise ValueError(msg)
        if (
            parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            msg = "LLAMA_CLOUD_BASE_URL must not include credentials, a query, or a fragment"
            raise ValueError(msg)
        return value.rstrip("/")

    @field_validator("reranker_python")
    @classmethod
    def validate_reranker_python(cls, value: Path | None) -> Path | None:
        if value is None:
            return None
        return (value if value.is_absolute() else _REPOSITORY_ROOT / value).resolve()

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        """Require the async PostgreSQL driver used by the backend."""

        if value is None:
            return value

        scheme = urlsplit(value.get_secret_value()).scheme
        if scheme != "postgresql+asyncpg":
            msg = "DATABASE_URL must use the postgresql+asyncpg scheme"
            raise ValueError(msg)

        return value

    @field_validator("ollama_base_url")
    @classmethod
    def validate_ollama_base_url(cls, value: str) -> str:
        """Require an explicit HTTP origin and discard a trailing slash."""

        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or parsed.hostname is None:
            msg = "OLLAMA_BASE_URL must be an absolute HTTP(S) URL"
            raise ValueError(msg)
        if (
            parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            msg = "OLLAMA_BASE_URL must not include credentials, a path, query, or fragment"
            raise ValueError(msg)
        return value.rstrip("/")

    @field_validator("ingestion_worker_id")
    @classmethod
    def validate_ingestion_worker_id(cls, value: str | None) -> str | None:
        """Normalize an optional operator-supplied durable lease owner."""

        if value is None:
            return None
        worker_id = value.strip()
        if not worker_id:
            msg = "INGESTION_WORKER_ID must not be blank"
            raise ValueError(msg)
        return worker_id

    @field_validator("qstash_callback_url")
    @classmethod
    def validate_qstash_callback_url(cls, value: str | None) -> str | None:
        """Require the exact absolute destination whose subject QStash signs."""

        if value is None:
            return None
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or parsed.hostname is None:
            msg = "QSTASH_CALLBACK_URL must be an absolute HTTP(S) URL"
            raise ValueError(msg)
        if parsed.query or parsed.fragment:
            msg = "QSTASH_CALLBACK_URL must not include a query or fragment"
            raise ValueError(msg)
        return value.rstrip("/")

    @field_validator("media_workspace_root")
    @classmethod
    def validate_media_workspace_root(cls, value: Path) -> Path:
        """Resolve local media beneath an explicit non-filesystem-root directory."""

        resolved = (value if value.is_absolute() else _REPOSITORY_ROOT / value).resolve()
        if resolved == Path(resolved.anchor):
            msg = "MEDIA_WORKSPACE_ROOT must not be a filesystem root"
            raise ValueError(msg)
        return resolved

    @field_validator("ffmpeg_executable", "ffprobe_executable")
    @classmethod
    def validate_media_executable(cls, value: str) -> str:
        """Reject blank executable configuration while allowing absolute paths."""

        executable = value.strip()
        if not executable:
            msg = "media executable paths must not be blank"
            raise ValueError(msg)
        return executable

    @field_validator("asr_model", "asr_model_revision")
    @classmethod
    def validate_asr_model_identity(cls, value: str) -> str:
        """Require explicit non-empty model identity and provenance."""

        identity = value.strip()
        if not identity:
            msg = "ASR model identity must not be blank"
            raise ValueError(msg)
        return identity

    @model_validator(mode="after")
    def validate_qstash_configuration(self) -> Self:
        """Keep hosted dispatch optional but complete when explicitly selected."""

        if self.job_dispatcher == "local":
            return self
        required = {
            "QSTASH_TOKEN": self.qstash_token,
            "QSTASH_CALLBACK_URL": self.qstash_callback_url,
            "QSTASH_CURRENT_SIGNING_KEY": self.qstash_current_signing_key,
            "QSTASH_NEXT_SIGNING_KEY": self.qstash_next_signing_key,
        }
        missing = [name for name, value in required.items() if value is None]
        if missing:
            msg = f"QStash dispatch requires: {', '.join(missing)}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def validate_asr_device_compute_pair(self) -> Self:
        """Reject CTranslate2 compute modes that are invalid on the selected device."""

        if self.asr_device == "cpu" and self.asr_compute_type in {"float16", "int8_float16"}:
            msg = "CPU ASR does not support float16 compute; use int8 or float32"
            raise ValueError(msg)
        return self
