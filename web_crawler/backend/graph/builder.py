"""LangGraph 全图组装。

将各个节点注册到 StateGraph 并连接成完整抓取流水线。
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from graph.nodes.check_wechat import check_wechat_node
from graph.nodes.classify_page import classify_page_node
from graph.nodes.clean_content import clean_content_node
from graph.nodes.discover_urls import discover_urls_node
from graph.nodes.extract_content import extract_content_node
from graph.nodes.extract_detail_links import extract_detail_links_node
from graph.nodes.extract_picture_links import extract_picture_links_node
from graph.nodes.extract_root_url import extract_root_url_node
from graph.nodes.fetch_page import fetch_page_node
from graph.nodes.generate_html import generate_html_node
from graph.nodes.manual_review import manual_review_node
from graph.nodes.prepare_retry import prepare_retry_node
from graph.nodes.save_result import save_result_node
from graph.nodes.summary_report import summary_report_node
from graph.nodes.trace_pagination import trace_pagination_node
from graph.nodes.validate_html import validate_html_node
from graph.routers.page_type_router import page_type_router
from graph.state import AgentState


# 模块级常量
MAX_RETRY_COUNT = 1  # HTML 验证失败后的最大重试次数


def fetch_router(state: AgentState) -> str:
    """fetch_page 之后分流：所有 URL 均已处理或队列为空则结束，否则继续处理当前页面。"""
    url_queue = state.get("url_queue", [])
    processed_urls = set(state.get("processed_urls", []))
    if not url_queue or all(url in processed_urls for url in url_queue):
        return "summary_report"
    return "check_wechat"


def retry_router(state: AgentState) -> str:
    """validate_html 之后决定是否重试。

    当 retry_flag 为 True 且 retry_count < MAX_RETRY_COUNT 时进入 prepare_retry，
    否则回到 fetch_page 继续处理下一个 URL。
    """
    retry_flag = state.get("retry_flag", False)
    retry_count = state.get("current_page", {}).get("retry_count", 0)
    if retry_flag and retry_count < MAX_RETRY_COUNT:
        return "prepare_retry"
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
    graph.add_node("prepare_retry", prepare_retry_node)
    graph.add_node("summary_report", summary_report_node)

    # 主流程
    graph.add_edge(START, "extract_root_url")
    graph.add_edge("extract_root_url", "discover_urls")
    graph.add_edge("discover_urls", "fetch_page")

    # fetch_page 后：队列空则结束，否则进入当前页处理
    graph.add_conditional_edges("fetch_page", fetch_router)

    graph.add_edge("check_wechat", "classify_page")

    # 页面类型路由
    graph.add_conditional_edges("classify_page", page_type_router)

    # 内容提取分支
    graph.add_edge("extract_content", "clean_content")
    graph.add_edge("extract_picture_links", "clean_content")
    graph.add_edge("clean_content", "generate_html")
    graph.add_edge("generate_html", "save_result")
    graph.add_edge("save_result", "validate_html")

    # 验证失败重试（仅一次）
    graph.add_conditional_edges("validate_html", retry_router)
    graph.add_edge("prepare_retry", "clean_content")

    # 列表/分页/unknown 循环回 fetch_page
    graph.add_edge("extract_detail_links", "fetch_page")
    graph.add_edge("trace_pagination", "fetch_page")
    graph.add_edge("manual_review", "fetch_page")

    # 结束
    graph.add_edge("summary_report", END)

    return graph.compile()
