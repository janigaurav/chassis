"""Configuration loading and Pydantic validation for Chassis."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.core.exceptions import ConfigurationError

_LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class AppSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(default=8787, ge=1, le=65535)
    log_level: LogLevel = "INFO"

    @field_validator("host")
    @classmethod
    def validate_host(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("app.host cannot be empty")
        return cleaned

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: Any) -> str:
        if isinstance(value, str):
            return value.strip().upper()
        return str(value)


class GatewaySettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(default=4000, ge=1, le=65535)
    api_key_required: bool = True
    auto_activate_alias: bool = True


class StorageSettings(BaseModel):
    database: str = "data/chassis.db"
    models_directory: str = "models"
    logs_directory: str = "logs"

    @field_validator("database", "models_directory", "logs_directory")
    @classmethod
    def validate_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("storage paths cannot be empty")
        return cleaned


class LlamaCppRuntimeSettings(BaseModel):
    enabled: bool = True
    executable: str = "auto"
    default_host: str = "127.0.0.1"
    port_range_start: int = Field(default=8081, ge=1024, le=65000)
    shutdown_timeout_seconds: float = Field(default=10.0, ge=1.0, le=60.0)
    default_device: str = "auto"
    presets_file: str | None = None

    @field_validator("default_host")
    @classmethod
    def validate_default_host(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("runtimes.llama_cpp.default_host cannot be empty")
        return cleaned


class OllamaRuntimeSettings(BaseModel):
    enabled: bool = True
    endpoint: str = "http://127.0.0.1:11434"

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint(cls, value: str) -> str:
        cleaned = value.strip()
        parsed = urlparse(cleaned)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("runtimes.ollama.endpoint must be a valid http(s) URL")
        return cleaned


class RuntimesSettings(BaseModel):
    llama_cpp: LlamaCppRuntimeSettings = Field(default_factory=LlamaCppRuntimeSettings)
    ollama: OllamaRuntimeSettings = Field(default_factory=OllamaRuntimeSettings)


class DefaultsSettings(BaseModel):
    runtime: Literal["llama_cpp", "ollama"] = "llama_cpp"
    context_length: int = Field(default=8192, ge=256, le=1048576)
    parallel_slots: int = Field(default=1, ge=1, le=64)


class SecuritySettings(BaseModel):
    external_access: bool = False


class ChassisConfig(BaseModel):
    """Validated runtime configuration for Chassis."""

    repo_root: Path
    app: AppSettings = Field(default_factory=AppSettings)
    gateway: GatewaySettings = Field(default_factory=GatewaySettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    runtimes: RuntimesSettings = Field(default_factory=RuntimesSettings)
    defaults: DefaultsSettings = Field(default_factory=DefaultsSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)

    def resolve_path(self, raw_path: str) -> Path:
        path = Path(raw_path)
        if path.is_absolute():
            return path
        return (self.repo_root / path).resolve()

    @property
    def database_path(self) -> Path:
        return self.resolve_path(self.storage.database)

    @property
    def models_dir(self) -> Path:
        return self.resolve_path(self.storage.models_directory)

    @property
    def logs_dir(self) -> Path:
        return self.resolve_path(self.storage.logs_directory)

    @property
    def data_dir(self) -> Path:
        return self.database_path.parent

    @property
    def pid_file(self) -> Path:
        return self.data_dir / "chassis.pid"

    @property
    def frontend_dist_dir(self) -> Path:
        return self.repo_root / "apps" / "frontend" / "dist"

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)


def find_repo_root(start: Path | None = None) -> Path:
    """Locate the repository root containing config/default.yaml or apps/backend."""
    env_home = os.environ.get("CHASSIS_HOME")
    if env_home:
        return Path(env_home).expanduser().resolve()

    origin = (start or Path(__file__)).resolve()
    for candidate in [origin, *origin.parents]:
        if (candidate / "config" / "default.yaml").is_file():
            return candidate
    return Path.cwd().resolve()


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"Invalid YAML in {path}: {exc}") from exc
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ConfigurationError(f"Configuration file {path} must contain a YAML mapping")
    return loaded


def _apply_env_overrides(data: dict[str, Any]) -> dict[str, Any]:
    env_map: list[tuple[str, tuple[str, str], Any]] = [
        ("CHASSIS_APP_HOST", ("app", "host"), str),
        ("CHASSIS_APP_PORT", ("app", "port"), int),
        ("CHASSIS_LOG_LEVEL", ("app", "log_level"), str),
        ("CHASSIS_GATEWAY_HOST", ("gateway", "host"), str),
        ("CHASSIS_GATEWAY_PORT", ("gateway", "port"), int),
        ("CHASSIS_DATABASE", ("storage", "database"), str),
        ("CHASSIS_MODELS_DIR", ("storage", "models_directory"), str),
        ("CHASSIS_LOGS_DIR", ("storage", "logs_directory"), str),
    ]
    result = dict(data)
    for env_key, (section, field), caster in env_map:
        raw = os.environ.get(env_key)
        if raw is None or raw == "":
            continue
        section_dict = dict(result.get(section, {}))
        try:
            section_dict[field] = caster(raw)
        except ValueError as exc:
            raise ConfigurationError(f"Invalid value for {env_key}: {raw!r}") from exc
        result[section] = section_dict
    return result


def load_config(config_path: Path | None = None, repo_root: Path | None = None) -> ChassisConfig:
    """Load default config, optional override file, and environment overrides."""
    root = (repo_root or find_repo_root()).resolve()
    merged = _read_yaml(root / "config" / "default.yaml")

    explicit = config_path or (
        Path(os.environ["CHASSIS_CONFIG"]).expanduser()
        if os.environ.get("CHASSIS_CONFIG")
        else None
    )
    if explicit is not None:
        resolved_override = explicit if explicit.is_absolute() else (root / explicit)
        if not resolved_override.is_file():
            raise ConfigurationError(f"Configuration file not found: {resolved_override}")
        merged = _deep_merge(merged, _read_yaml(resolved_override))
    else:
        local_yaml = root / "config" / "local.yaml"
        if local_yaml.is_file():
            merged = _deep_merge(merged, _read_yaml(local_yaml))

    merged = _apply_env_overrides(merged)

    try:
        config = ChassisConfig(repo_root=root, **merged)
    except ValidationError as exc:
        raise ConfigurationError(f"Configuration validation failed: {exc}") from exc

    if not config.security.external_access:
        if config.app.host not in _LOCAL_HOSTS:
            raise ConfigurationError(
                "app.host must remain local unless security.external_access is true"
            )
        if config.gateway.host not in _LOCAL_HOSTS:
            raise ConfigurationError(
                "gateway.host must remain local unless security.external_access is true"
            )
        if config.runtimes.llama_cpp.default_host not in _LOCAL_HOSTS:
            raise ConfigurationError(
                "runtimes.llama_cpp.default_host must remain local unless "
                "security.external_access is true"
            )
        ollama_host = urlparse(config.runtimes.ollama.endpoint).hostname
        if ollama_host not in _LOCAL_HOSTS:
            raise ConfigurationError(
                "runtimes.ollama.endpoint must remain local unless "
                "security.external_access is true"
            )

    return config
