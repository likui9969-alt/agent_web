"""配置加载模块。

支持从 YAML 文件加载配置，并替换 ${ENV_VAR} 形式的环境变量。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml


# 项目根目录：backend 的父目录
BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.yaml"


def _resolve_env_vars(value: Any) -> Any:
    """递归解析字符串中的 ${ENV_VAR} 或 ${ENV_VAR:default}。"""
    if isinstance(value, str):
        pattern = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::([^}]*))?\}")

        def replacer(match: re.Match) -> str:
            env_name = match.group(1)
            default = match.group(2)
            return os.getenv(env_name, default if default is not None else "")

        return pattern.sub(replacer, value)
    if isinstance(value, dict):
        return {k: _resolve_env_vars(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_env_vars(v) for v in value]
    return value


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    """加载 YAML 配置文件并解析环境变量。

    Args:
        path: 配置文件路径，默认使用 backend/config.yaml。

    Returns:
        解析后的配置字典。
    """
    config_path = Path(path) if path else CONFIG_PATH
    if not config_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    return _resolve_env_vars(raw)


class Config:
    """配置访问封装，提供常见配置项的便捷访问。"""

    def __init__(self, config_dict: dict[str, Any] | None = None):
        self._config = config_dict or load_config()

    def get(self, key: str, default: Any = None) -> Any:
        """支持点号路径访问，例如 'llm.model'。"""
        keys = key.split(".")
        value = self._config
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        return value

    @property
    def output_root_dir(self) -> Path:
        return Path(self.get("output.root_dir", BASE_DIR / "output"))

    @property
    def naming_template(self) -> str:
        return self.get("output.naming_template", "{lowest_level}")

    @property
    def llm_provider(self) -> str:
        return self.get("llm.provider", "openai")

    @property
    def llm_model(self) -> str:
        return self.get("llm.model", "gpt-4o")

    @property
    def llm_api_key(self) -> str:
        return self.get("llm.api_key", "")

    @property
    def llm_base_url(self) -> str | None:
        return self.get("llm.base_url")

    @property
    def llm_temperature(self) -> float:
        return float(self.get("llm.temperature", 0.1))

    @property
    def llm_max_tokens(self) -> int:
        return int(self.get("llm.max_tokens", 4096))

    @property
    def fetch_timeout(self) -> int:
        return int(self.get("fetch.httpx_timeout", 15))

    @property
    def playwright_timeout(self) -> int:
        return int(self.get("fetch.playwright_timeout", 30))

    @property
    def user_agent(self) -> str:
        return self.get(
            "fetch.user_agent",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        )

    @property
    def request_interval(self) -> float:
        return float(self.get("fetch.request_interval", 1.0))

    @property
    def retry_times(self) -> int:
        return int(self.get("fetch.retry_times", 3))

    @property
    def js_reader_fallback(self) -> bool:
        return bool(self.get("fetch.js_reader_fallback", True))

    @property
    def max_pagination_pages(self) -> int | None:
        val = self.get("limits.max_pagination_pages")
        return int(val) if val is not None else None

    @property
    def max_depth(self) -> int | None:
        val = self.get("limits.max_depth")
        return int(val) if val is not None else None

    @property
    def max_workers(self) -> int:
        return int(self.get("limits.max_workers", 4))

    @property
    def validation_enabled(self) -> bool:
        return bool(self.get("validation.enabled", True))

    @property
    def validation_retry_once(self) -> bool:
        return bool(self.get("validation.retry_once_on_fail", True))

    @property
    def log_level(self) -> str:
        return self.get("logging.level", "INFO")

    @property
    def log_file(self) -> Path:
        return BASE_DIR / self.get("logging.file", "logs/crawler.log")

    @property
    def db_path(self) -> Path:
        return BASE_DIR / "crawler.db"

    def to_dict(self) -> dict[str, Any]:
        return self._config


# 全局默认配置实例
settings = Config()
