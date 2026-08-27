"""pytest 全局夹具。

核心作用：隔离 settings 全局单例，防止测试间互相污染。

背景：test_m8 等测试会直接修改 settings._config（如设置 llm.api_key="fake-key"），
若不清理会泄漏到后续测试（如 test_m7::test_config_api 期望 llm_api_key == ""）。
本 conftest 用 autouse fixture 在每个测试前后深拷贝/还原 settings._config。

另：模块级重定向全局数据库到临时文件（见下方 CRAWLER_DB_PATH 注释）。
"""

from __future__ import annotations

import copy
import os
import tempfile
from pathlib import Path

import pytest

from config import settings

# ── 全局 DB 重定向（必须发生在任何测试模块 import models.db 之前） ──
# models.db 模块级 `db = Database()` 会在 import 时打开生产 crawler.db
# （create_all + PRAGMA）。若本机后端正在运行且写库，pytest 收集阶段
# import 测试模块就会撞 SQLite 锁 → 间歇性 collection error。
# conftest 先于测试模块 import，此处把默认 db 路径指到临时文件；
# 各测试文件随后自行 swap 到自己的测试库，行为不受影响。
_TMP_DB = Path(tempfile.gettempdir()) / f"crawler_test_global_{os.getpid()}.db"
os.environ.setdefault("CRAWLER_DB_PATH", str(_TMP_DB))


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
