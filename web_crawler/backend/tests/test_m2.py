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

from graph.nodes.discover_urls import discover_urls_node
from graph.nodes.extract_root_url import extract_root_url_node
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


def test_output_dir_rewrite():
    """T1 公司级归档目录：unknown_company 目录在公司名确定后回写为 公司名_时间戳。

    mock 首页抓取（title 含公司名），验证：
    1. 公司名取自 <title>（extract_root_url 对 URL 输入不再给域名兜底名）；
    2. output_dir 回写为 output/{公司名}_{task_created_at}/；
    3. 显式传入的非 unknown_company output_dir 不被覆盖。
    """
    from types import SimpleNamespace
    from unittest.mock import patch

    from config import settings

    fake_html = """
    <html><head><title>字节跳动</title></head>
    <body><nav><a href="/about">关于我们</a><a href="/news">新闻</a></nav></body></html>
    """

    def mock_fetch(url, use_js=False):
        return SimpleNamespace(status="success", html=fake_html, method="mock", error="")

    # 记录原值，测试后还原
    orig_key = settings._config.get("llm", {}).get("api_key")
    orig_depth = settings._config.get("limits", {}).get("max_depth")
    settings._config.setdefault("llm", {})["api_key"] = ""       # 走规则提取
    settings._config.setdefault("limits", {})["max_depth"] = 0   # 跳过嵌套二次提取
    try:
        with patch("graph.nodes.discover_urls.fetch_page", side_effect=mock_fetch):
            # 场景 1：unknown_company 目录 → 回写
            state: AgentState = {
                "user_input": "https://www.bytedance.com/zh/corporate",
                "root_url": "https://www.bytedance.com/zh/corporate",
                "task_id": "test-t1-rewrite",
                "company_name": "",  # extract_root_url 对 URL 输入不再提供域名兜底名
                "url_queue": [],
                "processed_urls": [],
                "current_url": "",
                "current_page": {},  # type: ignore
                "nav_nodes": [],
                "results": [],
                "output_dir": "output/unknown_company",
                "config": {},
                "summary": {},
                "task_created_at": "20260826_160000",
            }
            result = discover_urls_node(state)

            # title 提取公司名
            assert result["company_name"] == "字节跳动", result["company_name"]
            # 目录回写为 公司名_时间戳（Windows/Linux 分隔符兼容）
            out_dir = result["output_dir"].replace("\\", "/")
            assert out_dir.endswith("字节跳动_20260826_160000"), result["output_dir"]

            # 场景 2：显式传入非 unknown_company 目录 → 不回写（节点不返回 output_dir 键，
            # LangGraph state 合并语义下保留原值）
            state2 = dict(state)
            state2["output_dir"] = "output/我的自定义目录"
            result2 = discover_urls_node(state2)
            assert "output_dir" not in result2 or result2["output_dir"] == "output/我的自定义目录"
    finally:
        if orig_key is None:
            settings._config["llm"].pop("api_key", None)
        else:
            settings._config["llm"]["api_key"] = orig_key
        if orig_depth is None:
            settings._config["limits"].pop("max_depth", None)
        else:
            settings._config["limits"]["max_depth"] = orig_depth

    print("✅ T1 归档目录回写与公司名 title 优先正常")


def test_nav_llm_prompt_contains_link_table():
    """T2b：LLM 导航识别 prompt 附带同域链接文本表。

    根因：preprocess_html(keep_links=True) 仍会删除 <nav>/<header>/<footer>
    容器，清洗后的 HTML 里主导航已丢失（真实站点 LLM 识别 0 节点）。
    验证：mock llm_client 后，user_prompt 中包含从原始 HTML 提取的
    链接文本表（含"关于我们/新闻"导航文本及其绝对 URL），
    且不含被清洗掉的 <nav> 结构依赖。
    """
    from types import SimpleNamespace
    from unittest.mock import patch

    from config import settings
    from graph.nodes.discover_urls import NavNodeListOutput

    fake_html = """
    <html><head><title>字节跳动</title></head>
    <body><nav><a href="/about">关于我们</a><a href="/news">新闻</a></nav></body></html>
    """

    def mock_fetch(url, use_js=False):
        return SimpleNamespace(status="success", html=fake_html, method="mock", error="")

    orig_key = settings._config.get("llm", {}).get("api_key")
    orig_depth = settings._config.get("limits", {}).get("max_depth")
    settings._config.setdefault("llm", {})["api_key"] = "fake-key-for-test"  # 走 LLM 分支
    settings._config.setdefault("limits", {})["max_depth"] = 0  # 跳过嵌套二次提取
    try:
        with (
            patch("graph.nodes.discover_urls.fetch_page", side_effect=mock_fetch),
            patch("graph.nodes.discover_urls.llm_client") as mock_llm,
        ):
            # LLM 返回空 nodes → 触发规则 fallback（不影响本测试的 prompt 断言）
            mock_llm.invoke_json.return_value = NavNodeListOutput(nodes=[])
            state: AgentState = {
                "user_input": "http://www.example.com",
                "root_url": "http://www.example.com",
                "task_id": "test-t2b-link-table",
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
            discover_urls_node(state)

            # LLM 被调用，且 prompt 含链接文本表
            assert mock_llm.invoke_json.called, "应调用 LLM 导航识别"
            user_prompt = mock_llm.invoke_json.call_args.kwargs["user_prompt"]
            assert "关于我们" in user_prompt, "prompt 应含原始 HTML 中的导航链接文本"
            assert "http://www.example.com/about" in user_prompt, "prompt 应含链接表的绝对 URL"
            assert "http://www.example.com/news" in user_prompt
    finally:
        if orig_key is None:
            settings._config["llm"].pop("api_key", None)
        else:
            settings._config["llm"]["api_key"] = orig_key
        if orig_depth is None:
            settings._config["limits"].pop("max_depth", None)
        else:
            settings._config["limits"]["max_depth"] = orig_depth

    print("✅ T2b LLM 导航 prompt 附带链接文本表正常")


def test_build_link_table_filters_noise():
    """T2b：链接表过滤噪音链接（登录/联系/分页），保留有效栏目链接。"""
    from graph.nodes.discover_urls import _build_link_table

    html = """
    <html><body>
    <a href="/about">关于我们</a>
    <a href="/login">登录</a>
    <a href="/contact">联系我们</a>
    <a href="/products">产品中心</a>
    </body></html>
    """
    table = _build_link_table("http://www.example.com", html)

    assert "关于我们" in table and "http://www.example.com/about" in table
    assert "产品中心" in table and "http://www.example.com/products" in table
    assert "/login" not in table, "登录链接应被过滤"
    assert "/contact" not in table, "联系我们链接应被过滤"
    print("✅ T2b 链接表噪音过滤正常")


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
    test_output_dir_rewrite()
    test_nav_llm_prompt_contains_link_table()
    test_build_link_table_filters_noise()
    test_real_site()
    print("\n=== M2 自测完成 ===")
