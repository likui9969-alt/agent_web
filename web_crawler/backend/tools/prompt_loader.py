"""Prompt 模板加载与缓存工具。

避免每次节点调用都重新读取 Prompt 文件，统一缓存 Jinja2 Template 实例。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from jinja2 import Template

from logger import logger

# prompts 目录位于 backend/prompts
_PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


@lru_cache(maxsize=32)
def load_prompt(name: str) -> Template:
    """加载并缓存 Jinja2 Prompt 模板。

    Args:
        name: Prompt 文件名（不含路径，如 "nav_identify.jinja2"）。

    Returns:
        Jinja2 Template 实例（已缓存）。

    Raises:
        FileNotFoundError: 文件不存在。
    """
    path = _PROMPTS_DIR / name
    if not path.exists():
        logger.error("Prompt 文件不存在: {}", path)
        raise FileNotFoundError(f"Prompt 文件不存在: {path}")
    text = path.read_text(encoding="utf-8")
    return Template(text)


def load_prompt_safe(name: str) -> Template | None:
    """加载 Prompt 模板，失败返回 None（不抛异常）。

    适用于可降级的场景，如 LLM 调用前的 Prompt 加载。
    """
    try:
        return load_prompt(name)
    except (FileNotFoundError, OSError) as e:
        logger.error("加载 Prompt 失败: {} - {}", name, e)
        return None


def clear_prompt_cache() -> None:
    """清空 Prompt 缓存。

    生产环境无需调用（模板不频繁修改）；开发期间修改 .jinja2 文件后调用此函数，
    可让下次 load_prompt 重新读取磁盘，实现模板热重载，无需重启服务。
    """
    load_prompt.cache_clear()
    logger.debug("Prompt 缓存已清空")
