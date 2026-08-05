"""LangGraph 全图组装。

将各个节点注册到 StateGraph 并连接成完整抓取流水线。
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from graph.nodes.anti_crawl_agent import anti_crawl_agent_node
from graph.nodes.check_wechat import check_wechat_node
from graph.nodes.classify_page import classify_page_node
from graph.nodes.clean_content import clean_content_node
from graph.nodes.content_quality_agent import content_quality_agent_node
from graph.nodes.discover_urls import discover_urls_node
from graph.nodes.export_json import export_json_node
from graph.nodes.extract_content import extract_content_node
from graph.nodes.extract_detail_links import extract_detail_links_node
from graph.nodes.extract_picture_links import extract_picture_links_node
from graph.nodes.extract_root_url import extract_root_url_node
from graph.nodes.fetch_page import fetch_page_node
from graph.nodes.generate_html import generate_html_node
from graph.nodes.manual_review import manual_review_node
from graph.nodes.save_result import save_result_node
from graph.nodes.site_arch_agent import site_arch_agent_node
from graph.nodes.summary_report import summary_report_node
from graph.nodes.trace_pagination import trace_pagination_node
from graph.nodes.validate_html import validate_html_node
from graph.routers.page_type_router import page_type_router
from graph.state import AgentState


def fetch_router(state: AgentState) -> str:
    """fetch_page 之后分流：
    - 抓取失败 → anti_crawl_agent（反爬专家介入）
    - 所有 URL 均已处理或队列为空 → summary_report
    - 否则 → check_wechat（继续处理当前页面）
    """
    # 反爬专家 Agent：fetch 失败时介入
    current_page = state.get("current_page", {})
    if current_page.get("fetch_failed"):
        return "anti_crawl_agent"

    url_queue = state.get("url_queue", [])
    processed_urls = set(state.get("processed_urls", []))
    if not url_queue or all(url in processed_urls for url in url_queue):
        return "summary_report"
    return "check_wechat"


def anti_crawl_router(state: AgentState) -> str:
    """anti_crawl_agent 之后分流：
    - 重试成功（current_url 非空）→ check_wechat
    - 放弃（current_url 空）→ fetch_page（处理下一个）或 summary_report（队列空）
    """
    current_url = state.get("current_url", "")
    if not current_url:
        # 放弃了，处理下一个或结束
        url_queue = state.get("url_queue", [])
        processed_urls = set(state.get("processed_urls", []))
        if not url_queue or all(url in processed_urls for url in url_queue):
            return "summary_report"
        return "fetch_page"
    # 重试成功，继续正常流程
    return "check_wechat"


def content_quality_router(state: AgentState) -> str:
    """content_quality_agent 之后分流：
    - retry_extract → extract_content（重新提取，受 max_retry_extract 保护）
    - 其他（accept / mark_degraded / manual_review）→ fetch_page（处理下一个）或 summary_report
    """
    quality_status = state.get("quality_status", "")
    if quality_status == "retry_extract":
        return "extract_content"

    # 其他动作：处理下一个 URL 或结束
    url_queue = state.get("url_queue", [])
    processed_urls = set(state.get("processed_urls", []))
    if not url_queue or all(url in processed_urls for url in url_queue):
        return "summary_report"
    return "fetch_page"


def build_graph():
    """构建并编译抓取流水线 StateGraph。"""
    graph = StateGraph(AgentState)

    # 注册节点
    graph.add_node("extract_root_url", extract_root_url_node)
    graph.add_node("discover_urls", discover_urls_node)
    graph.add_node("fetch_page", fetch_page_node)
    graph.add_node("check_wechat", check_wechat_node)
    graph.add_node("classify_page", classify_page_node)
    graph.add_node("extract_content", extract_content_node)
    graph.add_node("extract_detail_links", extract_detail_links_node)
    graph.add_node("trace_pagination", trace_pagination_node)
    graph.add_node("extract_picture_links", extract_picture_links_node)
    graph.add_node("clean_content", clean_content_node)
    graph.add_node("generate_html", generate_html_node)
    graph.add_node("save_result", save_result_node)
    graph.add_node("validate_html", validate_html_node)
    graph.add_node("manual_review", manual_review_node)
    graph.add_node("summary_report", summary_report_node)
    graph.add_node("export_json", export_json_node)
    graph.add_node("site_arch_agent", site_arch_agent_node)
    graph.add_node("anti_crawl_agent", anti_crawl_agent_node)
    graph.add_node("content_quality_agent", content_quality_agent_node)

    # 主流程
    graph.add_edge(START, "extract_root_url")
    graph.add_edge("extract_root_url", "discover_urls")
    # 站点架构 Agent：大站时介入决策 url_queue 优先级（小站直接放行）
    graph.add_edge("discover_urls", "site_arch_agent")
    graph.add_edge("site_arch_agent", "fetch_page")

    # fetch_page 后：失败 → anti_crawl_agent；队列空 → summary_report；否则 → check_wechat
    graph.add_conditional_edges("fetch_page", fetch_router)

    # 反爬专家 Agent 后：重试成功 → check_wechat；放弃 → fetch_page 或 summary_report
    graph.add_conditional_edges("anti_crawl_agent", anti_crawl_router)

    graph.add_edge("check_wechat", "classify_page")

    # 页面类型路由
    graph.add_conditional_edges("classify_page", page_type_router)

    # 内容提取分支
    graph.add_edge("extract_content", "clean_content")
    graph.add_edge("extract_picture_links", "clean_content")
    graph.add_edge("clean_content", "generate_html")
    graph.add_edge("generate_html", "save_result")
    graph.add_edge("save_result", "validate_html")

    # 验证后进入内容质量 Agent（无错误时直接放行到 fetch_page，有错误时决策处理）
    # content_quality_router: retry_extract → extract_content / 其他 → fetch_page 或 summary_report
    graph.add_edge("validate_html", "content_quality_agent")
    graph.add_conditional_edges("content_quality_agent", content_quality_router)

    # 列表/分页/unknown 循环回 fetch_page
    graph.add_edge("extract_detail_links", "fetch_page")
    graph.add_edge("trace_pagination", "fetch_page")
    graph.add_edge("manual_review", "fetch_page")

    # 结束：summary_report -> export_json -> END
    graph.add_edge("summary_report", "export_json")
    graph.add_edge("export_json", END)

    return graph.compile()
