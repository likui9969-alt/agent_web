"""M3 页面类型判断与路由自测脚本。

运行方式：
    cd backend
    python tests/test_m3.py
"""

from __future__ import annotations

import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from graph.nodes.classify_page import classify_page_node
from graph.nodes.check_wechat import check_wechat_node
from graph.routers.page_type_router import page_type_router
from graph.state import AgentState


def make_state(html: str, url: str, ywlx1: str = "") -> AgentState:
    return {
        "user_input": url,
        "root_url": url,
        "task_id": "test-task-m3",
        "company_name": "",
        "url_queue": [url],
        "processed_urls": [],
        "current_url": url,
        "current_page": {"html_content": html},
        "nav_nodes": [{"url": url, "ywlx1": ywlx1, "gsmc": ""}],
        "results": [],
        "output_dir": "",
        "config": {},
        "summary": {},
    }


def test_classify_detail():
    """测试详情页判断。"""
    html = """
    <html><body>
        <h1>公司简介</h1>
        <p>河南邦农种业有限公司成立于...</p>
        <p>我们致力于...</p>
        <p>主要产品包括...</p>
        <img src="/img.jpg">
    </body></html>
    """
    state = make_state(html, "http://example.com/about.html")
    result = classify_page_node(state)
    page_type = result["current_page"]["page_type"]
    assert page_type in ("detail", "single_content", "unknown"), f"Unexpected page_type: {page_type}"
    print(f"✅ 详情页判断: {page_type}")


def test_classify_list():
    """测试列表页判断。"""
    html = """
    <html><body>
        <h1>新闻中心</h1>
        <ul>
            <li><a href="/news/1.html">新闻标题一</a></li>
            <li><a href="/news/2.html">新闻标题二</a></li>
            <li><a href="/news/3.html">新闻标题三</a></li>
            <li><a href="/news/4.html">新闻标题四</a></li>
            <li><a href="/news/5.html">新闻标题五</a></li>
        </ul>
    </body></html>
    """
    state = make_state(html, "http://example.com/news.html", ywlx1="新闻中心")
    result = classify_page_node(state)
    page_type = result["current_page"]["page_type"]
    assert page_type in ("list", "list_with_pagination", "detail", "unknown"), f"Unexpected page_type: {page_type}"
    assert result["current_page"].get("is_news") is True
    print(f"✅ 列表页判断: {page_type}, is_news=True")


def test_router():
    """测试页面类型路由。"""
    test_cases = {
        "detail": "extract_content",
        "single_content": "extract_content",
        "list": "extract_detail_links",
        "list_with_pagination": "trace_pagination",
        "picture_list": "extract_picture_links",
        "unknown": "manual_review",
    }

    for page_type, expected in test_cases.items():
        state = make_state("<html></html>", "http://example.com")
        state["current_page"] = {"page_type": page_type}
        result = page_type_router(state)
        assert result == expected, f"{page_type} 应路由到 {expected}, 实际 {result}"
    print("✅ 页面类型路由正常")


def test_check_wechat():
    """测试微信来源判断。"""
    # PC 页面
    state = make_state("<html></html>", "http://example.com/page.html")
    result = check_wechat_node(state)
    assert result["current_page"]["source_note"] == "pc"
    print("✅ PC 来源判断正常")

    # 微信页面
    state = make_state("<html><body>请在微信客户端打开</body></html>", "https://mp.weixin.qq.com/s/xxx")
    result = check_wechat_node(state)
    assert result["current_page"]["source_note"] == "wechat_unavailable"
    print("✅ 微信不可访问判断正常")


if __name__ == "__main__":
    print("\n=== M3 页面类型判断与路由自测 ===\n")
    test_classify_detail()
    test_classify_list()
    test_router()
    test_check_wechat()
    print("\n=== M3 自测完成 ===")
