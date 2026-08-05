"""pytest 全局夹具。

核心作用：隔离 settings 全局单例，防止测试间互相污染。

背景：test_m8 等测试会直接修改 settings._config（如设置 llm.api_key="fake-key"），
若不清理会泄漏到后续测试（如 test_m7::test_config_api 期望 llm_api_key == ""）。
本 conftest 用 autouse fixture 在每个测试前后深拷贝/还原 settings._config。
"""

from __future__ import annotations

import copy

import pytest

from config import settings


@pytest.fixture(autouse=True)
def _isolate_settings(monkeypatch):
    """每个测试前后自动备份/还原 settings._config，防止全局单例污染。

    同时统一设置 ADMIN_API_KEY 环境变量，使所有 API 测试的鉴权可用
    （test_m7/test_files_api 等依赖 X-API-Key 鉴权），monkeypatch 会在测试后自动还原。

    autouse=True 意味着无需在测试函数中显式声明即可自动生效，覆盖所有测试。
    """
    snapshot = copy.deepcopy(settings._config)
    # 统一注入 ADMIN_API_KEY，避免测试间 os.environ 污染
    monkeypatch.setenv("ADMIN_API_KEY", "test-api-key")
    yield
    # 测试结束后还原 settings，即便测试中途抛异常也会执行
    # os.environ 由 monkeypatch 自动还原
    settings._config = snapshot
