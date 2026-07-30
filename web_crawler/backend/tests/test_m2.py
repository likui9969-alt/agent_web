"""M2 URL 全量发现自测脚本。

运行方式：
    cd backend
    python tests/test_m2.py
"""

from __future__ import annotations

import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from graph.nodes.extract_root_url import extract_root_url_node
from graph.nodes.discover_urls import discover_urls_node
from graph.state import AgentState


def test_extract_root_url():
    """测试从用户输入提取官网 URL。"""
    state: AgentState = {
        "user_input": "请帮我获取到河南邦农种业有限公司 http://www.hnbn666.cn/index.html 的页面信息进行数据抓取。",
        "root_url": "",
        "task_id": "test-task-001",
        "company_name": "",
        "url_queue": [],
        "processed_urls": [],
        "current_url": "",
        "current_page": {},  # type: ignore
        "nav_nodes": [],
        "results": [],
        "output_dir": "",
        "config": {},
        "summary": {},
    }
    result = extract_root_url_node(state)
    assert result["root_url"] == "http://www.hnbn666.cn/index.html"
    print(f"✅ 根 URL 提取正常: {result['root_url']}")


def test_discover_urls():
    """测试 URL 全量发现流程。"""
    # 先用 example.com 测试流程是否跑通（该网站导航简单）
    state: AgentState = {
        "user_input": "http://www.example.com",
        "root_url": "http://www.example.com",
        "task_id": "test-task-002",
        "company_name": "",
        "url_queue": [],
        "processed_urls": [],
        "current_url": "",
        "current_page": {},  # type: ignore
        "nav_nodes": [],
        "results": [],
        "output_dir": "",
        "config": {},
        "summary": {},
    }

    result = discover_urls_node(state)
    nav_nodes = result.get("nav_nodes", [])
    url_queue = result.get("url_queue", [])

    print(f"发现 {len(nav_nodes)} 个导航节点")
    for node in nav_nodes[:5]:
        print(f"  - [{node.get('ywlx1', '')}/{node.get('ywlx2', '')}/{node.get('ywlx3', '')}] {node.get('url', '')}")

    assert isinstance(url_queue, list)
    assert len(url_queue) == len(nav_nodes)
    # 去重检查
    assert len(url_queue) == len(set(url_queue))
    print("✅ URL 全量发现流程正常")


def test_real_site():
    """测试真实企业官网（可选，需要网络）。"""
    state: AgentState = {
        "user_input": "http://www.hnbn666.cn/index.html",
        "root_url": "http://www.hnbn666.cn/index.html",
        "task_id": "test-task-003",
        "company_name": "",
        "url_queue": [],
        "processed_urls": [],
        "current_url": "",
        "current_page": {},  # type: ignore
        "nav_nodes": [],
        "results": [],
        "output_dir": "",
        "config": {},
        "summary": {},
    }

    try:
        result = discover_urls_node(state)
        nav_nodes = result.get("nav_nodes", [])
        print(f"真实网站发现 {len(nav_nodes)} 个 URL")
        for node in nav_nodes[:10]:
            print(f"  - [{node.get('ywlx1', '')}/{node.get('ywlx2', '')}] {node.get('url', '')}")
        if len(nav_nodes) > 0:
            print("✅ 真实网站 URL 发现正常")
    except Exception as e:
        print(f"⚠️ 真实网站测试跳过: {type(e).__name__}: {e}")


if __name__ == "__main__":
    print("\n=== M2 URL 全量发现自测 ===\n")
    test_extract_root_url()
    test_discover_urls()
    test_real_site()
    print("\n=== M2 自测完成 ===")
