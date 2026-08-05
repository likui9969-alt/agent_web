"""全局配置相关 API。

安全设计：
- 读取配置时自动脱敏（如 llm.api_key 显示为 ***）。
- 更新配置要求传入 ADMIN_API_KEY 请求头；未设置该环境变量时拒绝访问（fail-closed）。
- 嵌套配置使用深合并，避免一次更新丢失同层其他字段。
- llm.api_key 等敏感字段不允许通过 API 修改，始终保留原值。
"""

from __future__ import annotations

import copy
import os
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException

from api.schemas.api_schemas import ConfigResponse, ConfigUpdateRequest
from config import settings
from logger import logger

router = APIRouter(prefix="/api/config", tags=["config"])


# 敏感配置路径（嵌套），读取时脱敏，更新时禁止修改
_SENSITIVE_PATHS: list[tuple[str, ...]] = [("llm", "api_key")]


def _deep_merge(base: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    """递归合并 update 到 base，返回 base 本身。"""
    for key, value in update.items():
        if (
            key in base
            and isinstance(base[key], dict)
            and isinstance(value, dict)
        ):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def _preserve_sensitive(updated: dict[str, Any], original: dict[str, Any]) -> None:
    """把敏感字段恢复为原始值，防止通过 API 覆盖。"""
    for path in _SENSITIVE_PATHS:
        src = original
        dst = updated
        for part in path[:-1]:
            if not isinstance(src, dict) or part not in src:
                break
            src = src[part]
            if not isinstance(dst, dict):
                break
            if part not in dst:
                dst[part] = {}
            dst = dst[part]
        else:
            leaf = path[-1]
            if isinstance(src, dict) and leaf in src and isinstance(dst, dict):
                dst[leaf] = src[leaf]


def _mask_sensitive(config: dict[str, Any]) -> dict[str, Any]:
    """返回脱敏后的配置副本。"""
    masked = copy.deepcopy(config)
    for path in _SENSITIVE_PATHS:
        node = masked
        for part in path[:-1]:
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                break
        else:
            leaf = path[-1]
            if isinstance(node, dict) and leaf in node:
                node[leaf] = "***"
    return masked


def verify_api_key(x_api_key: str | None = Header(None)) -> str | None:
    """配置接口鉴权：校验 X-API-Key 请求头与 ADMIN_API_KEY 环境变量。

    安全策略（fail-closed）：
    - 若 ADMIN_API_KEY 未设置，拒绝所有请求并记录告警，避免生产环境误以为鉴权生效。
    - 开发环境如需放行，请显式设置 ADMIN_API_KEY=dev 占位值。
    """
    expected = os.getenv("ADMIN_API_KEY")
    if not expected:
        logger.warning("ADMIN_API_KEY 环境变量未设置，API 鉴权拒绝访问（fail-closed）")
        raise HTTPException(
            status_code=503,
            detail="服务端未配置 ADMIN_API_KEY，拒绝访问",
        )
    if not x_api_key or x_api_key != expected:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return x_api_key


@router.get("", response_model=ConfigResponse, dependencies=[Depends(verify_api_key)])
def get_config() -> ConfigResponse:
    """获取当前全局配置（敏感字段已脱敏）。"""
    return ConfigResponse(config=_mask_sensitive(settings.to_dict()))


@router.post("", response_model=ConfigResponse, dependencies=[Depends(verify_api_key)])
def update_config(payload: ConfigUpdateRequest) -> ConfigResponse:
    """更新全局配置（深合并）。"""
    if not isinstance(payload.config, dict):
        raise HTTPException(status_code=422, detail="config 必须是字典")

    updated = _deep_merge(copy.deepcopy(settings.to_dict()), payload.config)
    _preserve_sensitive(updated, settings.to_dict())
    settings._config = updated

    return ConfigResponse(config=_mask_sensitive(settings.to_dict()))
