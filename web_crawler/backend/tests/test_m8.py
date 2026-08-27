"""M8 多智能体（方向 B）测试套件。

测试三个 Agent 节点：
1. 站点架构 Agent（site_arch_agent）
2. 反爬专家 Agent（anti_crawl_agent）
3. 内容质量 Agent（content_quality_agent）

测试策略：
- 每个 Agent 4 个用例：触发/不触发/LLM 失败回退/决策正确
- 1 个集成测试：多 Agent 协作场景
- Mock llm_client.invoke_json，不依赖真实 LLM

运行方式：
    cd backend
    python tests/test_m8.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from config import settings
from graph.nodes.anti_crawl_agent import FetchStrategyDecision, anti_crawl_agent_node
from graph.nodes.content_quality_agent import (
    QualityDecision,
    content_quality_agent_node,
)
from graph.nodes.site_arch_agent import SiteArchDecision, site_arch_agent_node
from graph.state import build_initial_state

# ──────────────────────────────────────────────────────────────────────────
# 站点架构 Agent 测试（4 个）
# ──────────────────────────────────────────────────────────────────────────

def test_site_arch_disabled():
    """agents.enabled=false 时 site_arch_agent 不介入。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["nav_nodes"] = [{"url": "http://example.com/a", "ywlx1": "关于"}] * 100
    state["url_queue"] = ["http://example.com/a"] * 100

    original = settings._config.get("agents", {}).get("enabled", True)
    settings._config.setdefault("agents", {})["enabled"] = False
    try:
        result = site_arch_agent_node(state)
        assert result == {}, "agents.enabled=false 应返回空字典"
        print("✅ site_arch_agent disabled 时不介入")
    finally:
        settings._config["agents"]["enabled"] = original


def test_site_arch_small_site():
    """nav_nodes ≤ 阈值时不触发 LLM，直接放行。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["nav_nodes"] = [{"url": "http://example.com/a", "ywlx1": "关于"}]
    state["url_queue"] = ["http://example.com/a"]

    # 确保启用
    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("site_arch_agent", {})["enabled"] = True
    settings._config["agents"]["site_arch_agent"]["nav_threshold"] = 50

    result = site_arch_agent_node(state)
    assert result == {}, "小站应直接放行返回空字典"
    print("✅ site_arch_agent 小站不触发 LLM")


def test_site_arch_llm_fallback():
    """LLM 失败时回退到规则决策。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    # 生成 60 个 nav_nodes（超过阈值 50）
    state["nav_nodes"] = [
        {"url": f"http://example.com/page{i}", "ywlx1": f"栏目{i}"}
        for i in range(60)
    ]
    state["url_queue"] = [n["url"] for n in state["nav_nodes"]]

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("site_arch_agent", {})["enabled"] = True
    settings._config["agents"]["site_arch_agent"]["nav_threshold"] = 50
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    # Mock LLM 抛异常
    with patch("graph.nodes.site_arch_agent.llm_client") as mock_llm:
        mock_llm.invoke_json.side_effect = RuntimeError("LLM 不可用")
        result = site_arch_agent_node(state)

    # 应回退到规则决策，返回 stop
    assert "agent_decisions" in result
    assert len(result["agent_decisions"]) == 1
    assert result["agent_decisions"][0]["action"] == "stop"
    print("✅ site_arch_agent LLM 失败时回退规则")


def test_site_arch_prioritize():
    """prioritize 决策时重排序 url_queue。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["nav_nodes"] = [
        {"url": f"http://example.com/news{i}", "ywlx1": "新闻"} for i in range(30)
    ] + [
        {"url": f"http://example.com/product{i}", "ywlx1": "产品"} for i in range(30)
    ]
    # url_queue 中产品在前，新闻在后
    state["url_queue"] = [n["url"] for n in state["nav_nodes"]]

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("site_arch_agent", {})["enabled"] = True
    settings._config["agents"]["site_arch_agent"]["nav_threshold"] = 50
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    # Mock LLM 返回 prioritize
    with patch("graph.nodes.site_arch_agent.llm_client") as mock_llm:
        mock_llm.invoke_json.return_value = SiteArchDecision(
            action="prioritize",
            target_categories=["新闻"],
            reason="优先抓取新闻栏目",
        )
        result = site_arch_agent_node(state)

    # url_queue 应重排序：新闻 URL 在前
    assert "url_queue" in result
    new_queue = result["url_queue"]
    # 前 30 个应是新闻 URL
    assert "news" in new_queue[0]
    assert all("news" in url for url in new_queue[:30])
    print("✅ site_arch_agent prioritize 重排序 url_queue")


# ──────────────────────────────────────────────────────────────────────────
# 反爬专家 Agent 测试（4 个）
# ──────────────────────────────────────────────────────────────────────────

def test_anti_crawl_disabled():
    """agents.enabled=false 时 anti_crawl_agent 不介入。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["current_page"] = {
        "url": "http://example.com/failed",
        "fetch_failed": True,
        "error_msg": "403 Forbidden",
    }

    settings._config.setdefault("agents", {})["enabled"] = False
    result = anti_crawl_agent_node(state)
    assert result == {}, "agents.enabled=false 应返回空字典"
    settings._config["agents"]["enabled"] = True
    print("✅ anti_crawl_agent disabled 时不介入")


def test_anti_crawl_give_up():
    """放弃策略时标记为已处理，清空 current_url。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["current_page"] = {
        "url": "http://example.com/failed",
        "fetch_failed": True,
        "fetch_method": "failed",
        "error_msg": "404 Not Found",
        "retry_count": 0,
    }

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("anti_crawl_agent", {})["enabled"] = True
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    # Mock fetch_page_tool 返回失败（确保 give_up 后不重试）
    with patch("graph.nodes.anti_crawl_agent.fetch_page_tool") as _mock_fetch, \
         patch("graph.nodes.anti_crawl_agent.llm_client") as mock_llm:
        # tool calling 路径返回 give_up 工具调用
        mock_llm.invoke_tools.return_value = [
            {"name": "give_up", "args": {"reason": "404 页面不存在"}}
        ]
        result = anti_crawl_agent_node(state)

    assert result["current_url"] == "", "放弃后 current_url 应清空"
    assert "http://example.com/failed" in result["processed_urls"], "失败 URL 应加入 processed_urls"
    assert len(result["agent_decisions"]) == 1
    assert result["agent_decisions"][0]["action"] == "give_up"
    assert result["agent_decisions"][0]["source"] == "llm_tool_call"
    print("✅ anti_crawl_agent give_up 放弃并标记已处理")


def test_anti_crawl_llm_fallback():
    """LLM 失败时回退到规则决策。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["current_page"] = {
        "url": "http://example.com/forbidden",
        "fetch_failed": True,
        "fetch_method": "httpx",
        "error_msg": "403 Forbidden",
        "retry_count": 0,
    }

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("anti_crawl_agent", {})["enabled"] = True
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    with patch("graph.nodes.anti_crawl_agent.llm_client") as mock_llm:
        # tool calling 返回空列表（LLM 未调用工具），结构化输出抛异常 → 回退规则
        mock_llm.invoke_tools.return_value = []
        mock_llm.invoke_json.side_effect = RuntimeError("LLM 不可用")
        # 规则会返回 give_up（因为 403 会尝试 playwright_with_headers，但 mock fetch 会失败）
        with patch("graph.nodes.anti_crawl_agent._execute_strategy") as mock_exec:
            mock_exec.return_value = (False, "", "give_up")
            result = anti_crawl_agent_node(state)

    assert result["current_url"] == "", "回退规则后应放弃"
    assert result["agent_decisions"][0]["source"] == "rule_fallback", "决策来源应为规则兜底"
    print("✅ anti_crawl_agent LLM 失败时回退规则")


def test_anti_crawl_retry_success():
    """重试成功时更新 html_content，清除 fetch_failed。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["current_page"] = {
        "url": "http://example.com/blocked",
        "fetch_failed": True,
        "fetch_method": "httpx",
        "error_msg": "403 Forbidden",
        "retry_count": 0,
    }

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("anti_crawl_agent", {})["enabled"] = True
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    with patch("graph.nodes.anti_crawl_agent.llm_client") as mock_llm, \
         patch("graph.nodes.anti_crawl_agent._execute_strategy") as mock_exec:
        # tool calling 返回空列表 → 降级到结构化输出路径（llm_json）
        mock_llm.invoke_tools.return_value = []
        mock_llm.invoke_json.return_value = FetchStrategyDecision(
            strategy="playwright_with_headers",
            custom_headers={"Referer": "http://example.com/"},
            reason="加 Referer 重试",
        )
        mock_exec.return_value = (True, "<html><body>成功</body></html>", "playwright")
        result = anti_crawl_agent_node(state)

    assert result["current_page"]["html_content"] == "<html><body>成功</body></html>"
    assert result["current_page"]["fetch_failed"] is False
    assert result["agent_decisions"][0]["source"] == "llm_json"
    print("✅ anti_crawl_agent 重试成功更新内容")


def test_anti_crawl_tool_call_retry_with_headers():
    """tool calling 主路径：LLM 调用 retry_with_headers 且抓取成功。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["current_page"] = {
        "url": "http://example.com/forbidden",
        "fetch_failed": True,
        "fetch_method": "httpx",
        "error_msg": "403 Forbidden",
        "retry_count": 0,
    }

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("anti_crawl_agent", {})["enabled"] = True
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    with patch("graph.nodes.anti_crawl_agent.llm_client") as mock_llm, \
         patch("graph.nodes.anti_crawl_agent._fetch_with_headers") as mock_fetch:
        # LLM 返回 retry_with_headers 工具调用，工具内部真实抓取成功
        mock_llm.invoke_tools.return_value = [
            {"name": "retry_with_headers", "args": {"headers": {"User-Agent": "Mozilla/5.0"}}}
        ]
        mock_fetch.return_value.status = "success"
        mock_fetch.return_value.html = "<html><body>带 Header 成功</body></html>"
        mock_fetch.return_value.method = "playwright"
        result = anti_crawl_agent_node(state)

    assert result["current_page"]["html_content"] == "<html><body>带 Header 成功</body></html>"
    assert result["current_page"]["fetch_failed"] is False
    assert result["current_page"]["fetch_method"] == "playwright"
    assert result["agent_decisions"][0]["source"] == "llm_tool_call"
    assert result["agent_decisions"][0]["action"] == "playwright_with_headers"
    print("✅ anti_crawl_agent tool calling: retry_with_headers 成功")


def test_anti_crawl_tool_call_switch_strategy():
    """tool calling 主路径：LLM 调用 switch_rendering_strategy 且抓取成功。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["current_page"] = {
        "url": "http://example.com/spa",
        "fetch_failed": True,
        "fetch_method": "httpx",
        "error_msg": "timeout",
        "retry_count": 0,
    }

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("anti_crawl_agent", {})["enabled"] = True
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    with patch("graph.nodes.anti_crawl_agent.llm_client") as mock_llm, \
         patch("graph.nodes.anti_crawl_agent.fetch_page_tool") as mock_fetch:
        mock_llm.invoke_tools.return_value = [
            {"name": "switch_rendering_strategy", "args": {"strategy": "playwright"}}
        ]
        mock_fetch.return_value.status = "success"
        mock_fetch.return_value.html = "<html><body>SPA 渲染成功</body></html>"
        mock_fetch.return_value.method = "playwright"
        result = anti_crawl_agent_node(state)

    assert result["current_page"]["html_content"] == "<html><body>SPA 渲染成功</body></html>"
    assert result["agent_decisions"][0]["source"] == "llm_tool_call"
    assert result["agent_decisions"][0]["action"] == "playwright"
    print("✅ anti_crawl_agent tool calling: switch_rendering_strategy 成功")


# ──────────────────────────────────────────────────────────────────────────
# 内容质量 Agent 测试（4 个）
# ──────────────────────────────────────────────────────────────────────────

def test_quality_no_errors():
    """无验证错误时不介入。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["results"] = [{"url": "http://example.com/page", "file_path": ""}]
    state["summary"] = {"validation_errors": []}

    settings._config.setdefault("agents", {})["enabled"] = True
    result = content_quality_agent_node(state)
    assert result == {}, "无错误时应返回空字典"
    print("✅ content_quality_agent 无错误时不介入")


def test_quality_accept():
    """轻微错误时接受。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["results"] = [{"url": "http://example.com/page", "file_path": ""}]
    state["current_page"] = {"retry_count": 0, "html_content": "<html></html>"}
    state["summary"] = {
        "validation_errors": [
            {"url": "http://example.com/page", "rule": "image_consistency", "message": "缺少 1 张图片"},
        ]
    }

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("content_quality_agent", {})["enabled"] = True
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    with patch("graph.nodes.content_quality_agent.llm_client") as mock_llm:
        mock_llm.invoke_json.return_value = QualityDecision(
            action="accept",
            reason="轻微缺失，接受",
        )
        result = content_quality_agent_node(state)

    assert result["quality_status"] == "accepted"
    print("✅ content_quality_agent 轻微错误时接受")


def test_quality_mark_degraded():
    """中度错误时降级标注。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["results"] = [{"url": "http://example.com/page", "file_path": ""}]
    state["current_page"] = {"retry_count": 1, "html_content": "<html></html>"}
    state["summary"] = {
        "validation_errors": [
            {"url": "http://example.com/page", "rule": "text_consistency", "message": "缺少 3 处文字"},
            {"url": "http://example.com/page", "rule": "image_consistency", "message": "缺少 2 张图片"},
            {"url": "http://example.com/page", "rule": "text_order", "message": "段落顺序不一致"},
        ]
    }

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("content_quality_agent", {})["enabled"] = True
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    # retry_count 已达上限，规则会降级为 mark_degraded
    settings._config["agents"].setdefault("content_quality_agent", {})["max_retry_extract"] = 1

    with patch("graph.nodes.content_quality_agent.llm_client") as mock_llm:
        mock_llm.invoke_json.side_effect = RuntimeError("LLM 不可用")
        result = content_quality_agent_node(state)

    assert result["quality_status"] == "degraded"
    assert result["results"][-1]["extract_status"] == "degraded"
    print("✅ content_quality_agent 中度错误时降级标注")


def test_quality_retry_extract():
    """retry_extract 时重置 current_page 并递增 retry_count。"""
    state = build_initial_state("test-task", "http://example.com", "测试公司")
    state["results"] = [{"url": "http://example.com/page", "file_path": "/tmp/test.html"}]
    state["current_page"] = {
        "retry_count": 0,
        "html_content": "<html></html>",
        "content_blocks": [{"type": "paragraph", "content": "旧内容"}],
        "file_path": "/tmp/old.html",
    }
    state["summary"] = {
        "validation_errors": [
            {"url": "http://example.com/page", "rule": "text_consistency", "message": "缺少 3 处文字"},
            {"url": "http://example.com/page", "rule": "text_order", "message": "顺序错乱"},
        ]
    }

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("content_quality_agent", {})["enabled"] = True
    settings._config["agents"]["content_quality_agent"]["max_retry_extract"] = 1
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    with patch("graph.nodes.content_quality_agent.llm_client") as mock_llm:
        mock_llm.invoke_json.return_value = QualityDecision(
            action="retry_extract",
            target_blocks=["paragraph"],
            reason="重试提取",
        )
        result = content_quality_agent_node(state)

    assert result["quality_status"] == "retry_extract"
    assert result["current_page"]["retry_count"] == 1
    assert result["current_page"]["content_blocks"] == [], "retry_extract 应清空 content_blocks"
    assert result["current_page"]["file_path"] == "", "retry_extract 应清空 file_path"
    print("✅ content_quality_agent retry_extract 重置 current_page")


# ──────────────────────────────────────────────────────────────────────────
# 集成测试（1 个）
# ──────────────────────────────────────────────────────────────────────────

def test_agents_integration():
    """集成测试：多 Agent 协作场景（site_arch + quality 联动）。"""
    # 场景：大站（60 个 nav_nodes）+ 内容质量验证失败
    state = build_initial_state("test-integration", "http://bigcorp.com", "大公司")
    state["nav_nodes"] = [
        {"url": f"http://bigcorp.com/news{i}", "ywlx1": "新闻"} for i in range(30)
    ] + [
        {"url": f"http://bigcorp.com/about{i}", "ywlx1": "关于"} for i in range(30)
    ]
    state["url_queue"] = [n["url"] for n in state["nav_nodes"]]

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("site_arch_agent", {})["enabled"] = True
    settings._config["agents"]["site_arch_agent"]["nav_threshold"] = 50
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    # 1. 站点架构 Agent 介入，重排序 url_queue
    with patch("graph.nodes.site_arch_agent.llm_client") as mock_site_llm:
        mock_site_llm.invoke_json.return_value = SiteArchDecision(
            action="prioritize",
            target_categories=["新闻"],
            reason="优先新闻",
        )
        site_result = site_arch_agent_node(state)

    assert "url_queue" in site_result
    assert "news" in site_result["url_queue"][0], "新闻 URL 应排在前"
    assert len(site_result["agent_decisions"]) == 1

    # 2. 模拟抓取完成后，内容质量 Agent 介入
    state["url_queue"] = site_result["url_queue"]
    state["agent_decisions"] = site_result["agent_decisions"]
    state["results"] = [{"url": "http://bigcorp.com/news0", "file_path": ""}]
    state["current_page"] = {"retry_count": 0, "html_content": "<html></html>"}
    state["summary"] = {
        "validation_errors": [
            {"url": "http://bigcorp.com/news0", "rule": "text_consistency", "message": "缺少 5 处文字"},
            {"url": "http://bigcorp.com/news0", "rule": "text_order", "message": "顺序错乱"},
        ]
    }

    settings._config["agents"].setdefault("content_quality_agent", {})["enabled"] = True
    settings._config["agents"]["content_quality_agent"]["max_retry_extract"] = 1

    with patch("graph.nodes.content_quality_agent.llm_client") as mock_quality_llm:
        mock_quality_llm.invoke_json.return_value = QualityDecision(
            action="retry_extract",
            target_blocks=["paragraph"],
            reason="重试提取",
        )
        quality_result = content_quality_agent_node(state)

    assert quality_result["quality_status"] == "retry_extract"
    # 两个 Agent 的决策都应在 agent_decisions 中
    total_decisions = len(state["agent_decisions"]) + len(quality_result.get("agent_decisions", []))
    assert total_decisions >= 2, "应至少有 2 条 Agent 决策记录"
    print("✅ 集成测试：site_arch + quality 多 Agent 协作正常")


def test_anti_crawl_concurrent_no_cross_pollution():
    """并发回归测试：两个线程同时进入反爬 Agent（tool calling 路径），
    各自的抓取结果必须与本线程的 URL 一一对应，不得互相污染。

    背景：修复前用模块级 _tool_ctx dict，线程 A 在 invoke_tools（LLM 网络往返）
    期间被线程 B 覆盖 url，导致 A 重试抓到 B 的页面。
    修复后用 contextvars.ContextVar，各线程上下文隔离。
    """
    import threading
    from concurrent.futures import ThreadPoolExecutor

    settings._config.setdefault("agents", {})["enabled"] = True
    settings._config["agents"].setdefault("anti_crawl_agent", {})["enabled"] = True
    settings._config.setdefault("llm", {})["api_key"] = "fake-key"

    # 每个任务用独立 URL，_fetch_with_headers 按 URL 返回对应 HTML
    def fetch_by_url(url, use_js=True, retry=1, custom_headers=None):
        result = SimpleNamespace()
        result.status = "success"
        result.html = f"<html>{url}</html>"
        result.method = "playwright"
        return result

    # 共享 barrier：两个线程都进入 invoke_tools 后才放行，模拟 LLM 网络往返期间的竞态窗口
    barrier = threading.Barrier(2)

    def run_agent(task_url: str) -> dict:
        state = build_initial_state(f"task-{task_url}", task_url, "测试公司")
        state["current_page"] = {
            "url": task_url,
            "fetch_failed": True,
            "fetch_method": "httpx",
            "error_msg": "403 Forbidden",
            "retry_count": 0,
        }
        with patch("graph.nodes.anti_crawl_agent.llm_client") as mock_llm, \
             patch("graph.nodes.anti_crawl_agent._fetch_with_headers", side_effect=fetch_by_url):
            def slow_invoke_tools(*args, **kwargs):
                barrier.wait(timeout=5)
                return [{"name": "retry_with_headers", "args": {"headers": {"User-Agent": "Mozilla/5.0"}}}]

            mock_llm.invoke_tools.side_effect = slow_invoke_tools
            return anti_crawl_agent_node(state)

    urls = ["http://a.com/page", "http://b.com/page"]
    with ThreadPoolExecutor(max_workers=2) as executor:
        # 先提交全部任务再收集结果，确保两线程同时进入 invoke_tools 的 barrier
        futures = [executor.submit(run_agent, u) for u in urls]
        results = [f.result() for f in futures]

    for i, task_url in enumerate(urls):
        html = results[i]["current_page"]["html_content"]
        assert html == f"<html>{task_url}</html>", (
            f"线程 {i} 的结果被污染：期望 {task_url} 的内容，实际 {html}"
        )
        assert results[i]["current_page"]["fetch_failed"] is False
    print("✅ anti_crawl_agent 并发回归：两任务 tool calling 结果互不污染")


if __name__ == "__main__":
    print("\n=== M8 多智能体测试 ===\n")
    test_site_arch_disabled()
    test_site_arch_small_site()
    test_site_arch_llm_fallback()
    test_site_arch_prioritize()
    test_anti_crawl_disabled()
    test_anti_crawl_give_up()
    test_anti_crawl_llm_fallback()
    test_anti_crawl_retry_success()
    test_anti_crawl_concurrent_no_cross_pollution()
    test_quality_no_errors()
    test_quality_accept()
    test_quality_mark_degraded()
    test_quality_retry_extract()
    test_agents_integration()
    print("\n=== M8 测试完成 ===")
