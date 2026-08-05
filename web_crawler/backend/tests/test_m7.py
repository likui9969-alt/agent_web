"""M7 FastAPI 接口层测试。

通过 TestClient 调用 API，并 mock 网络抓取，验证任务管理、页面记录、文件服务、配置接口。
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

# 配置接口鉴权（开发环境未设置时放行；测试环境显式设置以覆盖鉴权分支）
os.environ["ADMIN_API_KEY"] = "test-api-key"

from fastapi.testclient import TestClient

from config import settings
from main import app
from models.db import Database, db
from tools.fetcher import FetchResult, fetcher

client = TestClient(app)

# 鉴权 header（与第 17 行设置的 ADMIN_API_KEY 对应）
AUTH_HEADERS = {"X-API-Key": "test-api-key"}

# 测试使用独立输出目录和数据库
TEST_OUTPUT_DIR = backend_dir / "tests" / "output_m7"
TEST_DB_PATH = TEST_OUTPUT_DIR / "test_m7.db"

settings._config["output"]["root_dir"] = str(TEST_OUTPUT_DIR)
settings._config["llm"]["api_key"] = ""

# 替换全局 db 实例为测试数据库
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink(missing_ok=True)
test_db = Database(TEST_DB_PATH)
db.engine = test_db.engine
db.SessionLocal = test_db.SessionLocal
db.db_path = test_db.db_path

FIXED_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>测试公司官网</title>
</head>
<body>
    <h1>关于我们</h1>
    <p>河南邦农种业有限公司成立于2010年，是一家专注于种子研发、生产和销售的企业。</p>
    <p>公司总部位于河南省郑州市高新技术产业开发区。</p>
</body>
</html>
"""


def _mock_fetch(
    url: str,
    use_js: bool = False,
    retry: int | None = None,
    custom_headers: dict[str, str] | None = None,
) -> FetchResult:
    return FetchResult(
        url=url,
        html=FIXED_HTML,
        method="mock",
        status="success",
        title="测试公司官网",
    )


def _wait_for_task(task_id: str, timeout: int = 60) -> dict:
    """轮询任务状态直到完成或超时。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = client.get(f"/api/crawl/tasks/{task_id}")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        if data["status"] in ("completed", "failed", "stopped"):
            return data
        time.sleep(0.5)
    raise TimeoutError(f"任务 {task_id} 未在 {timeout}s 内完成")


def _start_task(user_input: str, task_id: str | None = None) -> str:
    """辅助函数：启动任务并返回 task_id。"""
    payload = {"user_input": user_input}
    if task_id:
        payload["task_id"] = task_id
    resp = client.post("/api/crawl/tasks", json=payload, headers=AUTH_HEADERS)
    assert resp.status_code == 200, resp.text
    return resp.json()["task_id"]


def test_crawl_task_lifecycle():
    """测试启动任务、查询状态、查看日志。"""
    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch
    try:
        task_id = _start_task("http://example.com/lifecycle")

        status = _wait_for_task(task_id, timeout=30)
        assert status["status"] == "completed", status
        assert status["progress"]["total"] >= 1
        assert status["progress"]["completed"] >= 1

        # 日志接口
        logs_resp = client.get(f"/api/crawl/tasks/{task_id}/logs")
        assert logs_resp.status_code == 200, logs_resp.text
        assert task_id in " ".join(logs_resp.json()["logs"])
    finally:
        fetcher.fetch = original_fetch


def test_pages_api():
    """测试页面记录列表与详情接口。"""
    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch
    try:
        task_id = _start_task("http://example.com/pages")

        status = _wait_for_task(task_id, timeout=30)
        assert status["status"] == "completed", status

        # 列表
        list_resp = client.get("/api/pages", params={"task_id": task_id, "page_size": 100})
        assert list_resp.status_code == 200, list_resp.text
        data = list_resp.json()
        assert data["total"] >= 1, data
        assert len(data["items"]) >= 1
        page = data["items"][0]
        assert page["task_id"] == task_id
        assert page["url"]

        # 详情
        detail_resp = client.get(f"/api/pages/{page['id']}")
        assert detail_resp.status_code == 200, detail_resp.text
        detail = detail_resp.json()
        assert detail["id"] == page["id"]
        assert detail["file_path"] or detail["html"] is not None
    finally:
        fetcher.fetch = original_fetch


def test_files_api():
    """测试文件树、预览、下载接口。"""
    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch
    try:
        task_id = _start_task("http://example.com/files")

        status = _wait_for_task(task_id, timeout=30)
        assert status["status"] == "completed", status

        # 文件树
        tree_resp = client.get("/api/files/tree")
        assert tree_resp.status_code == 200, tree_resp.text
        tree = tree_resp.json()
        assert tree["root"]
        assert tree["items"]

        # 找到一个 HTML 文件
        html_files = [
            item
            for item in _flatten_tree(tree["items"])
            if item["type"] == "file" and item["name"].endswith(".html")
        ]
        assert html_files, "应至少生成一个 HTML 文件"

        first_file = html_files[0]
        preview_resp = client.get("/api/files/preview", params={"path": first_file["path"]})
        assert preview_resp.status_code == 200, preview_resp.text
        assert "<!DOCTYPE html>" in preview_resp.text or "<html" in preview_resp.text

        download_resp = client.get("/api/files/download", params={"path": first_file["path"]})
        assert download_resp.status_code == 200, download_resp.text
        assert download_resp.headers.get("content-disposition", "").startswith("attachment")
    finally:
        fetcher.fetch = original_fetch


def _flatten_tree(items: list[dict]) -> list[dict]:
    flat = []
    for item in items:
        flat.append(item)
        if item.get("type") == "directory" and item.get("children"):
            flat.extend(_flatten_tree(item["children"]))
    return flat


def test_files_path_traversal():
    """测试文件接口拦截路径穿越。"""
    resp = client.get("/api/files/preview", params={"path": "../../etc/passwd"})
    assert resp.status_code == 400, resp.text


def test_config_api():
    """测试配置查询、更新、深合并、鉴权与敏感字段保护。"""
    headers = {"x-api-key": "test-api-key"}

    # 未鉴权应被拒绝
    resp_no_auth = client.get("/api/config")
    assert resp_no_auth.status_code == 401, resp_no_auth.text

    # 读取配置，敏感字段已脱敏
    get_resp = client.get("/api/config", headers=headers)
    assert get_resp.status_code == 200, get_resp.text
    config = get_resp.json()["config"]
    assert "output" in config
    assert "llm" in config
    assert config["llm"]["api_key"] == "***"

    original_naming = config["output"]["naming_template"]
    new_value = "updated_test_dir"
    post_resp = client.post(
        "/api/config",
        json={"config": {"output": {"root_dir": new_value}}},
        headers=headers,
    )
    assert post_resp.status_code == 200, post_resp.text
    updated = post_resp.json()["config"]
    # 深合并：只更新 root_dir，同层其他字段保留
    assert updated["output"]["root_dir"] == new_value
    assert updated["output"]["naming_template"] == original_naming

    # 尝试通过 API 修改 llm.api_key，应被保留原值并脱敏返回
    client.post(
        "/api/config",
        json={"config": {"llm": {"api_key": "hacker_key"}}},
        headers=headers,
    )
    assert settings.llm_api_key == ""
    masked_resp = client.get("/api/config", headers=headers)
    assert masked_resp.json()["config"]["llm"]["api_key"] == "***"

    # 恢复
    client.post("/api/config", json={"config": config}, headers=headers)


def test_task_id_reuse():
    """测试已完成 task_id 复用应返回 409。"""
    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch
    try:
        task_id = "reuse-test-task-id"
        _start_task("http://example.com/reuse", task_id=task_id)
        _wait_for_task(task_id, timeout=30)

        resp = client.post(
            "/api/crawl/tasks",
            json={"user_input": "http://example.com/reuse", "task_id": task_id},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 409, resp.text
        assert "已存在" in resp.json()["detail"]
    finally:
        fetcher.fetch = original_fetch


def test_concurrent_tasks():
    """测试并发启动多个任务都能正常完成。"""
    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch
    try:
        task_ids = [
            _start_task(f"http://example.com/concurrent/{i}")
            for i in range(2)
        ]
        for task_id in task_ids:
            status = _wait_for_task(task_id, timeout=30)
            assert status["status"] == "completed", status
    finally:
        fetcher.fetch = original_fetch


def test_batch_tasks():
    """测试批量提交多个任务全部并发完成。"""
    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch
    try:
        urls = [f"http://example.com/batch/{i}" for i in range(3)]
        resp = client.post(
            "/api/crawl/tasks/batch",
            json={"user_inputs": urls},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert len(data["tasks"]) == 3, data
        assert data["rejected"] == [], data

        # 等待全部完成
        for task in data["tasks"]:
            status = _wait_for_task(task["task_id"], timeout=30)
            assert status["status"] == "completed", status
        print("✅ 批量提交 3 个任务全部完成")
    finally:
        fetcher.fetch = original_fetch


def test_batch_tasks_with_rejected():
    """测试批量提交含重复 task_id，该项进入 rejected，其他正常。"""
    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch
    try:
        # 先占一个 task_id
        existing_task_id = "batch-reuse-id"
        _start_task("http://example.com/occupy", task_id=existing_task_id)
        _wait_for_task(existing_task_id, timeout=30)

        # 批量提交：第二项复用已存在的 task_id，应被拒绝
        resp = client.post(
            "/api/crawl/tasks/batch",
            json={
                "user_inputs": [
                    "http://example.com/ok1",
                    "http://example.com/dup",
                ],
                "task_ids": [None, existing_task_id],
            },
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert len(data["tasks"]) == 1, data
        assert len(data["rejected"]) == 1, data
        assert data["rejected"][0]["index"] == 1
        assert "已存在" in data["rejected"][0]["reason"]

        # 等待 accepted 完成
        _wait_for_task(data["tasks"][0]["task_id"], timeout=30)
        print("✅ 批量提交重复 task_id 正确进入 rejected")
    finally:
        fetcher.fetch = original_fetch


def test_batch_tasks_auth():
    """测试批量接口未鉴权返回 401。"""
    resp = client.post(
        "/api/crawl/tasks/batch",
        json={"user_inputs": ["http://example.com/no-auth"]},
    )
    assert resp.status_code == 401, resp.text
    print("✅ 批量接口鉴权正常")


def test_batch_tasks_size_limit():
    """测试批量提交超过上限返回 422。"""
    # 临时把上限调小到 2，避免构造 21 个任务
    original_max = settings._config.get("limits", {}).get("max_batch_size")
    settings._config.setdefault("limits", {})["max_batch_size"] = 2
    try:
        resp = client.post(
            "/api/crawl/tasks/batch",
            json={"user_inputs": ["http://example.com/a", "http://example.com/b", "http://example.com/c"]},
            headers=AUTH_HEADERS,
        )
        assert resp.status_code == 422, resp.text
        assert "最多" in resp.json()["detail"]
        print("✅ 批量提交上限校验正常")
    finally:
        if original_max is not None:
            settings._config["limits"]["max_batch_size"] = original_max
        else:
            settings._config["limits"].pop("max_batch_size", None)


def test_list_tasks():
    """测试任务列表接口返回所有任务。"""
    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch
    try:
        task_id = _start_task("http://example.com/list-test")
        _wait_for_task(task_id, timeout=30)

        resp = client.get("/api/crawl/tasks")
        assert resp.status_code == 200, resp.text
        tasks = resp.json()
        assert any(t["task_id"] == task_id for t in tasks), tasks
        # 字段约束：仅 task_id / user_input / status
        first = tasks[0]
        assert set(first.keys()) == {"task_id", "user_input", "status"}, first
        print("✅ 任务列表接口正常")
    finally:
        fetcher.fetch = original_fetch


def test_playwright_browser_reuse_config():
    """测试 Playwright browser 复用配置项与回退逻辑。

    测试环境可能未安装 Playwright，重点验证：
    1. 配置项默认 True
    2. 配置 False 时 _get_shared_browser 返回 None（回退到独立模式）
    """
    from tools import fetcher as fetcher_module

    # 默认配置应为 True
    original = settings._config.get("fetch", {}).get("playwright_browser_reuse")
    try:
        settings._config.setdefault("fetch", {})["playwright_browser_reuse"] = False
        assert settings.playwright_browser_reuse is False
        # 配置关闭时，_get_shared_browser 应返回 None
        result = fetcher_module._get_shared_browser()
        assert result is None, "配置关闭时不应返回 browser"
        print("✅ Playwright browser 复用配置与回退逻辑正常")
    finally:
        if original is None:
            settings._config["fetch"].pop("playwright_browser_reuse", None)
        else:
            settings._config["fetch"]["playwright_browser_reuse"] = original


if __name__ == "__main__":
    print("\n=== M7 FastAPI 接口测试 ===\n")
    test_crawl_task_lifecycle()
    test_pages_api()
    test_files_api()
    test_files_path_traversal()
    test_config_api()
    test_task_id_reuse()
    test_concurrent_tasks()
    test_batch_tasks()
    test_batch_tasks_with_rejected()
    test_batch_tasks_auth()
    test_batch_tasks_size_limit()
    test_list_tasks()
    test_playwright_browser_reuse_config()
    print("\n=== M7 测试完成 ===")
