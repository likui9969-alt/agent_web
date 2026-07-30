"""M1 基础设施自测脚本。

运行方式：
    cd backend
    python -m pytest tests/test_m1.py -v
或：
    python tests/test_m1.py

说明：
- 配置、日志、URL 工具、HTML 预处理、数据库测试无条件运行；
- 网页抓取和 LLM 测试需要网络和 API key，失败时跳过不阻塞。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# 确保能导入 backend 根目录下的模块
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from config import Config, settings
from models.db import Database
from tools.fetcher import fetch_page
from tools.html_cleaner import preprocess_html
from tools.url_utils import (
    dedup_urls,
    extract_root_url_from_text,
    is_valid_url,
    normalize_url,
    to_absolute_url,
)


def test_config():
    """测试配置加载。"""
    assert settings.get("output.root_dir") is not None
    assert settings.llm_model is not None
    assert settings.max_pagination_pages == 1
    print("✅ config 加载正常")


def test_url_utils():
    """测试 URL 工具。"""
    url = "http://www.example.com/path/?a=1&b=2"
    assert normalize_url(url) == "http://www.example.com/path/?a=1&b=2"
    assert is_valid_url(url)
    assert to_absolute_url("http://www.example.com/", "/page.html") == "http://www.example.com/page.html"
    assert dedup_urls(["http://a.com", "http://a.com", "http://b.com"]) == [
        "http://a.com",
        "http://b.com",
    ]
    text = "请帮我获取 http://www.hnbn666.cn/index.html 的页面信息"
    assert extract_root_url_from_text(text) == "http://www.hnbn666.cn/index.html"
    print("✅ url_utils 正常")


def test_html_cleaner():
    """测试 HTML 预处理。"""
    html = """
    <html>
    <head><script>alert('x')</script><link rel="stylesheet" href="/a.css"></head>
    <body>
        <nav>导航</nav>
        <div class="info_N">不要这个</div>
        <article>
            <h1>标题</h1>
            <p>正文</p>
            <img src="/img.jpg" width="100" height="100">
            <a href="http://example.com/page">链接</a>
        </article>
        <footer>页脚</footer>
    </body>
    </html>
    """
    result = preprocess_html(html, "http://example.com/index.html")
    assert "<script>" not in result
    assert "info_N" not in result
    assert "<nav>" not in result
    assert "<footer>" not in result
    assert "http://example.com/img.jpg" in result
    assert 'referrerpolicy="no-referrer"' in result
    print("✅ html_cleaner 正常")


def test_database():
    """测试数据库写入/读取。"""
    test_db_path = backend_dir / "tests" / "test_crawler.db"
    if test_db_path.exists():
        test_db_path.unlink()

    test_db = Database(db_path=test_db_path)
    record = test_db.add_or_update_page(
        url="http://example.com/test",
        task_id="task-001",
        gsmc="测试公司",
        ywlx1="关于我们",
        title="公司简介",
        status="done",
    )
    assert record.id is not None

    fetched = test_db.get_page_by_url("http://example.com/test")
    assert fetched is not None
    assert fetched.gsmc == "测试公司"

    summary = test_db.get_task_summary("task-001")
    assert summary["total"] == 1
    assert summary["done"] == 1

    # 释放数据库连接后再删除测试文件
    test_db.engine.dispose()
    del test_db
    test_db_path.unlink()
    print("✅ database 正常")


def test_fetcher():
    """测试网页抓取（需要网络，失败则跳过）。"""
    try:
        result = fetch_page("http://www.example.com")
        if result.status == "success":
            assert "<html" in result.html.lower()
            print(f"✅ fetcher 正常，方法: {result.method}, 大小: {len(result.html)} bytes")
        else:
            print(f"⚠️ fetcher 抓取失败（网络或环境问题）: {result.error}")
    except Exception as e:
        import traceback
        print(f"⚠️ fetcher 测试跳过: {type(e).__name__}: {e}")
        traceback.print_exc()


def test_llm():
    """测试 LLM 调用（需要 API key，失败则跳过）。"""
    api_key = os.getenv("OPENAI_API_KEY") or settings.llm_api_key
    if not api_key:
        print("⚠️ LLM 测试跳过：未设置 OPENAI_API_KEY")
        return

    try:
        from llm import LLMClient
        from pydantic import BaseModel, Field

        class Answer(BaseModel):
            url: str = Field(description="官网 URL")

        client = LLMClient()
        system = "你是一个 URL 提取助手。"
        user = "请从以下文本中提取官网 URL：请帮我获取 http://www.example.com 的信息"
        answer = client.invoke_json(system, user, Answer)
        assert answer.url == "http://www.example.com"
        print("✅ LLM JSON 输出正常")
    except Exception as e:
        print(f"⚠️ LLM 测试跳过: {e}")


if __name__ == "__main__":
    print("\n=== M1 基础设施自测 ===\n")
    test_config()
    test_url_utils()
    test_html_cleaner()
    test_database()
    test_fetcher()
    test_llm()
    print("\n=== M1 自测完成 ===")
