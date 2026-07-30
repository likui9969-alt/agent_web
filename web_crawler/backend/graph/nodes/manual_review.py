"""Unknown 页面类型兜底节点。

当页面类型判断为 unknown 时，记录跳过状态并继续处理队列中的下一个 URL。
"""

from __future__ import annotations

from graph.state import AgentState
from logger import logger
from models.db import db


def manual_review_node(state: AgentState) -> dict:
    """LangGraph Node：处理 unknown 页面类型。

    输入：state.current_url, state.current_page, state.task_id
    输出：空（副作用：数据库记录 skipped 状态）
    """
    current_url = state.get("current_url", "")
    current_page = state.get("current_page", {})
    task_id = state.get("task_id", "")

    if not current_url:
        logger.warning("manual_review 节点缺少 current_url")
        return {}

    logger.warning("页面类型 unknown，跳过处理: {}", current_url)

    try:
        db.add_or_update_page(
            url=current_url,
            task_id=task_id,
            status="skipped",
            page_type="unknown",
            source_note=current_page.get("source_note", ""),
            error_msg="页面类型 unknown，跳过处理",
        )
    except Exception as e:
        logger.error("记录 unknown 页面跳过状态失败: {} - {}", current_url, e)

    return {
        "current_page": {
            "page_type": "unknown",
            "next_action": "skip",
            "retry_count": 0,
        }
    }
