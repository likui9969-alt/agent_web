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
        self._config = config_dict if config_dict is not None else load_config()

    def get(self, key: str, default: Any = None) -> Any:
        """支持点号路径访问，例如 'llm.model'。

        若 key 存在但值为 None（YAML 显式写 null），返回 default，
        避免 float(None)/int(None) 崩溃。
        """
        keys = key.split(".")
        value = self._config
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        return default if value is None else value

    @property
    def output_root_dir(self) -> Path:
        root_dir = self.get("output.root_dir", BASE_DIR / "output")
        if root_dir is None:
            return BASE_DIR / "output"
        p = Path(root_dir)
        return p if p.is_absolute() else BASE_DIR / p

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
    def max_batch_size(self) -> int:
        return int(self.get("limits.max_batch_size", 20))

    @property
    def playwright_browser_reuse(self) -> bool:
        return bool(self.get("fetch.playwright_browser_reuse", True))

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
        # 测试隔离钩子：conftest 通过此环境变量把全局 db 重定向到临时文件，
        # 避免"后端运行中跑 pytest"时模块级 Database() 打开生产 crawler.db
        # 与运行中后端写库撞锁（曾导致间歇性 pytest collection error）。
        # 生产不设置该变量，行为不变。
        env_path = os.getenv("CRAWLER_DB_PATH")
        return Path(env_path) if env_path else BASE_DIR / "crawler.db"

    # ──────────────────────────────────────────────────────────────────────
    # 多智能体配置（方向 B 新增）
    #
    # 通过 agents.enabled 总开关控制，false 时全部回退到原逻辑。
    # 每个 Agent 独立开关，支持单独回退。
    # ──────────────────────────────────────────────────────────────────────

    @property
    def agents_enabled(self) -> bool:
        return bool(self.get("agents.enabled", False))

    @property
    def agents_max_llm_calls_per_page(self) -> int:
        """单页 LLM 调用全局上限（防止 Agent 失控导致成本飙升）。"""
        return int(self.get("agents.max_llm_calls_per_page", 5))

    @property
    def site_arch_agent_enabled(self) -> bool:
        return bool(self.get("agents.site_arch_agent.enabled", True))

    @property
    def site_arch_nav_threshold(self) -> int:
        """nav_nodes 超过此值才触发站点架构 Agent。"""
        return int(self.get("agents.site_arch_agent.nav_threshold", 50))

    @property
    def anti_crawl_agent_enabled(self) -> bool:
        return bool(self.get("agents.anti_crawl_agent.enabled", True))

    @property
    def anti_crawl_max_retries(self) -> int:
        """反爬 Agent 重试上限。"""
        return int(self.get("agents.anti_crawl_agent.max_retries", 2))

    @property
    def content_quality_agent_enabled(self) -> bool:
        return bool(self.get("agents.content_quality_agent.enabled", True))

    @property
    def content_quality_accept_threshold(self) -> float:
        """缺失比例 < 此值时接受（默认 0.2）。"""
        return float(self.get("agents.content_quality_agent.accept_threshold", 0.2))

    @property
    def content_quality_degraded_threshold(self) -> float:
        """缺失比例 20%-50% 降级标注（默认 0.5）。"""
        return float(self.get("agents.content_quality_agent.degraded_threshold", 0.5))

    @property
    def content_quality_max_retry_extract(self) -> int:
        """内容质量 Agent 触发 retry_extract 的上限（防死循环）。"""
        return int(self.get("agents.content_quality_agent.max_retry_extract", 1))

    def to_dict(self) -> dict[str, Any]:
        return self._config


# 全局默认配置实例
settings = Config()
