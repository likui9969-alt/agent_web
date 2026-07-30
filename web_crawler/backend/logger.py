"""结构化日志模块。

基于 loguru 封装，支持文件和控制台双输出。
"""

from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger

from config import BASE_DIR, settings


def setup_logger(
    level: str | None = None,
    log_file: Path | str | None = None,
    rotation: str = "10 MB",
    retention: str = "7 days",
) -> None:
    """初始化日志配置。

    Args:
        level: 日志级别，默认从 config.yaml 读取。
        log_file: 日志文件路径，默认从 config.yaml 读取。
        rotation: 日志文件轮转大小。
        retention: 日志保留时间。
    """
    # 移除默认 handler
    logger.remove()

    _level = level or settings.log_level
    _log_file = Path(log_file) if log_file else settings.log_file
    _log_file.parent.mkdir(parents=True, exist_ok=True)

    # 控制台输出：带颜色，适合开发调试
    logger.add(
        sys.stdout,
        level=_level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
        "<level>{message}</level>",
        colorize=True,
    )

    # 文件输出：JSON 格式，便于后续日志分析
    logger.add(
        str(_log_file),
        level=_level,
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}",
        rotation=rotation,
        retention=retention,
        encoding="utf-8",
    )

    logger.info("日志模块初始化完成，级别: {}", _level)


# 默认初始化一次
setup_logger()
