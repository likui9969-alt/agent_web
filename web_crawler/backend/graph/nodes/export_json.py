"""汇总 JSON 导出节点。

在 summary_report 之后执行，调用 services/post_process.export_json，
将 state.results 中所有 PageResult 整理后写入 {公司名称}.json。
"""

from __future__ import annotations

from graph.state import AgentState
from logger import logger
from models.content import PageResult
from services.post_process import export_json


def export_json_node(state: AgentState) -> dict:
    """LangGraph Node：导出汇总 JSON。

    输入：state.results（PageResult 列表）、state.page_types、state.company_name、state.output_dir
    输出：state.export_path
    """
    records = state.get("results", [])
    page_types = state.get("page_types", [])
    company_name = state.get("company_name", "") or "unknown_company"
    output_dir = state.get("output_dir", "")

    if not records:
        logger.warning("export_json 节点无可导出的结果")
        return {"export_path": ""}

    if not output_dir:
        logger.error("output_dir 为空，无法导出 JSON")
        return {"export_path": ""}

    # 兼容 dict / PageResult 两种形态（部分老代码可能写入 dict）
    normalized_records: list[PageResult] = []
    for r in records:
        if isinstance(r, PageResult):
            normalized_records.append(r)
        elif isinstance(r, dict):
            try:
                normalized_records.append(PageResult(**r))
            except Exception as e:
                logger.warning("PageResult 解析失败，跳过: {}", e)
        else:
            logger.warning("未知记录类型，跳过: {}", type(r))

    try:
        export_path = export_json(
            records=normalized_records,
            page_types=page_types,
            company_name=company_name,
            output_dir=output_dir,
        )
        logger.info("汇总 JSON 已导出: {}", export_path)
        return {"export_path": str(export_path)}
    except Exception as e:
        logger.error("汇总 JSON 导出失败: {}", e)
        return {"export_path": ""}
