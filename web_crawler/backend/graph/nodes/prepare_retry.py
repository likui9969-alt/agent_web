"""重试准备节点。

在 validate_html 检测到可重试错误后、重新清洗内容前，
递增当前页面的 retry_count。条件边本身不能修改状态，因此需要本节点。
"""

from __future__ import annotations

from graph.state import AgentState
from logger import logger


def prepare_retry_node(state: AgentState) -> dict:
    """LangGraph Node：递增当前页面重试计数。

    输入：state.current_page（含 retry_count 等完整字段）
    输出：完整 current_page，其中 retry_count + 1

    注意：必须返回完整 current_page 副本，避免 LangGraph 浅合并导致
    html_content / ywlx1-4 / url 等字段丢失。
    """
    current_page = dict(state.get("current_page", {}))
    retry_count = current_page.get("retry_count", 0)
    current_page["retry_count"] = retry_count + 1
    logger.info(
        "准备重试页面: {}，retry_count: {}",
        current_page.get("url", ""),
        current_page["retry_count"],
    )
    return {"current_page": current_page}
