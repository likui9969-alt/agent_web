"""files API DELETE 端点测试。

覆盖：
- DELETE /api/files/delete_dir：删除子目录 + 同步 DB 记录
- DELETE /api/files/clear_all：清空所有 + 同步 DB 记录
- 路径穿越防护
- 拒绝删除根目录
- 有运行中任务时拒绝
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from config import settings
from main import app
from models.db import Database
from models.db import db as global_db
from services.task_manager import task_manager

# 鉴权 header（ADMIN_API_KEY 由 conftest.py 的 autouse fixture 统一注入）
AUTH_HEADERS = {"X-API-Key": "test-api-key"}


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch):
    """隔离环境：临时输出目录 + 临时数据库 + mock 无运行中任务。"""
    # 临时输出目录
    output_root = tmp_path / "outputs"
    output_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "_config", {
        **settings._config,
        "output": {"root_dir": str(output_root)},
    })

    # 临时数据库
    test_db = Database(tmp_path / "test_files.db")
    monkeypatch.setattr(global_db, "engine", test_db.engine)
    monkeypatch.setattr(global_db, "SessionLocal", test_db.SessionLocal)
    monkeypatch.setattr(global_db, "db_path", test_db.db_path)

    # mock 无运行中任务
    monkeypatch.setattr(task_manager, "has_running_tasks", lambda: False)

    client = TestClient(app)
    yield client, output_root


def test_delete_dir_success(isolated_env):
    """DELETE /api/files/delete_dir 删除目录并返回结果。"""
    client, output_root = isolated_env
    company_dir = output_root / "测试公司"
    company_dir.mkdir()
    (company_dir / "page.html").write_text("<html>test</html>", encoding="utf-8")

    # 预置 DB 记录
    global_db.add_or_update_page(
        url="http://example.com/page",
        task_id="t1",
        gsmc="测试公司",
        title="page",
        status="done",
    )

    resp = client.delete("/api/files/delete_dir", params={"path": "测试公司"}, headers=AUTH_HEADERS)

    assert resp.status_code == 200
    data = resp.json()
    assert data["company_name"] == "测试公司"
    assert data["deleted_db_rows"] == 1
    assert not company_dir.exists()


def test_delete_dir_reject_root(isolated_env):
    """空 path 拒绝删除根目录。"""
    client, _ = isolated_env
    resp = client.delete("/api/files/delete_dir", params={"path": ""}, headers=AUTH_HEADERS)
    assert resp.status_code == 400


def test_delete_dir_not_found(isolated_env):
    """不存在的路径返回 404。"""
    client, _ = isolated_env
    resp = client.delete("/api/files/delete_dir", params={"path": "不存在的目录"}, headers=AUTH_HEADERS)
    assert resp.status_code == 404


def test_delete_dir_path_traversal_blocked(isolated_env):
    """路径穿越被拦截。"""
    client, _ = isolated_env
    resp = client.delete("/api/files/delete_dir", params={"path": "../../../etc"}, headers=AUTH_HEADERS)
    assert resp.status_code == 400


def test_clear_all_success(isolated_env):
    """DELETE /api/files/clear_all 清空所有目录和 DB 记录。"""
    client, output_root = isolated_env
    (output_root / "公司A").mkdir()
    (output_root / "公司A" / "a.html").write_text("a", encoding="utf-8")
    (output_root / "公司B").mkdir()
    (output_root / "loose.json").write_text("{}", encoding="utf-8")

    global_db.add_or_update_page(
        url="http://a.com/1", task_id="t1", gsmc="公司A", status="done"
    )
    global_db.add_or_update_page(
        url="http://b.com/1", task_id="t1", gsmc="公司B", status="done"
    )

    resp = client.delete("/api/files/clear_all", headers=AUTH_HEADERS)

    assert resp.status_code == 200
    data = resp.json()
    # 3 个子项：公司A、公司B、loose.json
    assert data["deleted_dirs"] == 3
    assert data["deleted_db_rows"] == 2
    # output_root 保留，但其下应空
    assert output_root.exists()
    assert not any(output_root.iterdir())


def test_clear_all_with_running_task_rejected(isolated_env, monkeypatch):
    """有运行中任务时 clear_all 返回 409。"""
    client, _ = isolated_env
    monkeypatch.setattr(task_manager, "has_running_tasks", lambda: True)

    resp = client.delete("/api/files/clear_all", headers=AUTH_HEADERS)
    assert resp.status_code == 409


def test_delete_dir_with_running_task_rejected(isolated_env, monkeypatch):
    """有运行中任务时 delete_dir 返回 409。"""
    client, output_root = isolated_env
    (output_root / "公司A").mkdir()

    monkeypatch.setattr(task_manager, "has_running_tasks", lambda: True)

    resp = client.delete("/api/files/delete_dir", params={"path": "公司A"}, headers=AUTH_HEADERS)
    assert resp.status_code == 409
    # 目录应仍存在
    assert (output_root / "公司A").exists()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
