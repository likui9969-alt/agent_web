"""Unknown 页面类型兜底节点。

当页面类型判断为 unknown 时，记录为"待人工审核"（T3 方案 A）：
不再直接标记 skipped 永久丢弃，而是写入 pending_review 状态，
由前端"待审核"页签人工决定【忽略】（改 skipped）或【重抓】（单页重跑）。
"""

from __future__ import annotations

from graph.state import AgentState
from logger import logger
from models.db import db


def manual_review_node(state: AgentState) -> dict:
    """LangGraph Node：处理 unknown 页面类型。

    输入：state.current_url, state.current_page, state.task_id
    输出：空（副作用：数据库记录 pending_review 状态）
    """
    current_url = state.get("current_url", "")
    current_page = state.get("current_page", {})
    task_id = state.get("task_id", "")

    if not current_url:
        logger.warning("manual_review 节点缺少 current_url")
        return {}

    logger.warning("页面类型 unknown，转待人工审核: {}", current_url)

    try:
        db.add_or_update_page(
            url=current_url,
            task_id=task_id,
            status="pending_review",
            page_type="unknown",
            source_note=current_page.get("source_note", ""),
            error_msg="页面类型 unknown，待人工审核（忽略或重抓）",
        )
    except Exception as e:
        logger.error("记录 unknown 页面待审核状态失败: {} - {}", current_url, e)

    return {
        "current_page": {
            "page_type": "unknown",
            "next_action": "skip",
            "retry_count": 0,
        }
    }
