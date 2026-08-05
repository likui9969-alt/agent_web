"""结果保存节点。

将 PageResult 写入 SQLite 数据库，供后续查询、断点续爬和前端展示。
"""

from __future__ import annotations

from graph.state import AgentState
from logger import logger
from models.content import PageResult
from models.db import db


def save_result_node(state: AgentState) -> dict:
    """LangGraph Node：保存当前页面结果到数据库。

    输入：state.task_id, state.results（最后一个 PageResult）
    输出：无（副作用写数据库）
    """
    results = state.get("results", [])
    if not results:
        logger.warning("save_result 节点没有可保存的结果")
        return {}

    last_result = results[-1]
    if isinstance(last_result, dict):
        try:
            last_result = PageResult(**last_result)
        except Exception as e:
            logger.error("PageResult 解析失败，无法保存: {}", e)
            return {}

    task_id = state.get("task_id", "unknown_task")

    # extract_status -> db status 映射
    extract_status = last_result.extract_status
    if extract_status in ("success", "partial"):
        db_status = "done"
    elif extract_status == "failed":
        db_status = "failed"
    else:
        db_status = "skipped"

    try:
        db.add_or_update_page(
            url=last_result.url,
            task_id=task_id,
            gsmc=last_result.gsmc,
            ywlx1=last_result.ywlx1,
            ywlx2=last_result.ywlx2,
            ywlx3=last_result.ywlx3,
            ywlx4=last_result.ywlx4,
            riqi=last_result.riqi,
            title=last_result.title,
            file_path=last_result.file_path or "",
            status=db_status,
            page_type=state.get("current_page", {}).get("page_type", ""),
            source_note=last_result.source_note,
        )
        logger.info("结果已保存到数据库: {} -> {}", last_result.url, db_status)
    except Exception as e:
        logger.error("保存结果到数据库失败: {} - {}", last_result.url, e)

    return {}
