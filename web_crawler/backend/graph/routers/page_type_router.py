"""页面类型路由。

根据 classify_page 节点输出的 page_type，决定下一步进入哪个节点。
"""

from __future__ import annotations

from graph.state import AgentState
from logger import logger


def page_type_router(state: AgentState) -> str:
    """页面类型条件路由。

    Returns:
        下一节点的名称，必须与 LangGraph 中注册的节点名一致。
    """
    page_type = state.get("current_page", {}).get("page_type", "unknown")

    routing_map = {
        "single_content": "extract_content",
        "detail": "extract_content",
        "list": "extract_detail_links",
        "list_with_pagination": "trace_pagination",
        "picture_list": "extract_picture_links",
        "unknown": "manual_review",
    }

    next_node = routing_map.get(page_type, "manual_review")
    logger.info("页面类型路由: {} -> {}", page_type, next_node)
    return next_node
