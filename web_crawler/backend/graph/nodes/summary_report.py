"""任务结束汇总节点。

在 URL 队列处理完毕后，统计数据库记录数量、校验一致性，并输出任务摘要。
"""

from __future__ import annotations

from graph.state import AgentState
from logger import logger
from models.db import db


def summary_report_node(state: AgentState) -> dict:
    """LangGraph Node：生成任务结束报告。

    输入：state.task_id, state.summary.validation_errors
    输出：state.summary（包含数据库统计与数量校验结果）
    """
    task_id = state.get("task_id", "")
    validation_errors = state.get("summary", {}).get("validation_errors", [])

    if task_id:
        try:
            db_summary = db.get_task_summary(task_id)
        except Exception as e:
            logger.error("获取任务汇总失败: {} - {}", task_id, e)
            db_summary = {
                "task_id": task_id,
                "total": 0,
                "done": 0,
                "failed": 0,
                "skipped": 0,
                "pending": 0,
                "pending_review": 0,
            }
    else:
        db_summary = {
            "task_id": "",
            "total": 0,
            "done": 0,
            "failed": 0,
            "skipped": 0,
            "pending": 0,
            "pending_review": 0,
        }

    expected_total = (
        db_summary.get("done", 0)
        + db_summary.get("failed", 0)
        + db_summary.get("skipped", 0)
    )
    actual_total = db_summary.get("total", 0)
    count_match = expected_total == actual_total

    summary = {
        "task_id": task_id,
        "db_summary": db_summary,
        "validation_errors": validation_errors,
        "count_match": count_match,
        "results_count": len(state.get("results", [])),
        # 断点续爬跳过数：DB 历史已 done/skipped 的 URL（非本任务产出）
        "db_skipped_count": state.get("db_skipped_count", 0),
    }

    db_skipped = state.get("db_skipped_count", 0)
    if count_match:
        logger.info(
            "任务 {} 结束：总数 {}，成功 {}，失败 {}，跳过 {}{}",
            task_id,
            actual_total,
            db_summary.get("done", 0),
            db_summary.get("failed", 0),
            db_summary.get("skipped", 0),
            f"，断点续爬跳过 {db_skipped}（如需重抓请勾选强制重抓）" if db_skipped else "",
        )
    else:
        logger.warning(
            "任务 {} 数量校验不一致：数据库 total={}，但 done+failed+skipped={}",
            task_id,
            actual_total,
            expected_total,
        )

    return {"summary": summary}
