"""MCP Server：把抓取 / 提取 / 归档能力封装为外部 Agent 可调用的工具。

通过 FastMCP（官方 Python SDK）暴露 3 个工具：
- crawl_site：启动一个官网抓取任务并等待完成
- extract_content：对给定 HTML 提取结构化正文（不重跑全图）
- query_archive：查询已归档的页面记录

启动方式：
    python mcp_server.py            # stdio 模式（Claude Code / 其它 MCP 客户端默认）
    python mcp_server.py --http     # HTTP SSE 模式，监听 8001
"""

from __future__ import annotations

import argparse
import time

from dotenv import load_dotenv

load_dotenv()

from fastmcp import FastMCP  # noqa: E402

from config import settings  # noqa: E402
from logger import logger  # noqa: E402
from models.db import PageRecord, db  # noqa: E402
from services.task_manager import task_manager  # noqa: E402

mcp = FastMCP("website-crawler")


def _page_record_to_dict(record: PageRecord) -> dict:
    """PageRecord → 可 JSON 序列化 dict。"""
    return {
        "id": record.id,
        "task_id": record.task_id,
        "gsmc": record.gsmc,
        "ywlx1": record.ywlx1,
        "ywlx2": record.ywlx2,
        "ywlx3": record.ywlx3,
        "ywlx4": record.ywlx4,
        "riqi": record.riqi,
        "title": record.title,
        "url": record.url,
        "status": record.status,
        "page_type": record.page_type,
        "source_note": record.source_note,
        "error_msg": record.error_msg,
        "created_at": (
            record.created_at.isoformat() if record.created_at else None
        ),
    }


@mcp.tool()
def crawl_site(url: str, wait: bool = True, timeout_seconds: int = 600) -> dict:
    """启动一个企业官网抓取任务并归档为标准 HTML。

    Args:
        url: 企业官网首页 URL，例如 https://www.example.com
        wait: True 时阻塞等待任务完成（默认），False 时立即返回 task_id
        timeout_seconds: 等待任务完成的最长秒数（默认 600）

    Returns:
        task_id / status / progress / summary
    """
    if not url:
        raise ValueError("url 不能为空")

    task_id = task_manager.start_task(url)
    status = task_manager.get_status(task_id)
    if not wait:
        return {
            "task_id": task_id,
            "status": status["status"],
            "note": "任务已在后台启动，可用 query_archive 或再次调用查询结果",
        }

    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        status = task_manager.get_status(task_id)
        if status["status"] in ("completed", "stopped", "failed"):
            break
        time.sleep(2)

    status = task_manager.get_status(task_id)
    pages = [
        _page_record_to_dict(r)
        for r in db.get_pages_by_task(task_id)
        if r.status == "done"
    ]
    return {
        "task_id": task_id,
        "status": status["status"],
        "error": status.get("error"),
        "progress": status.get("progress"),
        "summary": status.get("result"),
        "pages": pages,
    }


@mcp.tool()
def extract_content(
    html: str,
    url: str = "",
    ywlx1: str = "",
    ywlx2: str = "无",
    ywlx3: str = "无",
    ywlx4: str = "无",
    use_llm: bool = True,
) -> dict:
    """从一段 HTML 中提取结构化正文（标题 / 日期 / 内容块）。

    复用 LangGraph extract_content 节点的提取逻辑，不重跑全图。

    Args:
        html: 原始 HTML 内容
        url: 页面 URL（用于预处理与 LLM 上下文）
        ywlx1-4: 栏目层级（一级 / 二级 / 三级 / 四级）
        use_llm: True 时优先 LLM 提取，失败自动回退规则；False 时只用规则

    Returns:
        title / riqi / content_blocks / extract_status
    """
    if not html:
        raise ValueError("html 不能为空")

    from graph.nodes.extract_content import (
        _extract_with_llm,
        _extract_with_rules,
    )
    from tools.html_cleaner import preprocess_html

    cleaned_html = preprocess_html(html, url)

    if use_llm and settings.llm_api_key:
        try:
            output = _extract_with_llm(url, ywlx1, ywlx2, ywlx3, ywlx4, cleaned_html)
        except Exception as e:
            logger.warning("MCP extract_content LLM 失败，回退规则: {}", e)
            output = _extract_with_rules(url, ywlx1, ywlx2, ywlx3, ywlx4, cleaned_html)
    else:
        output = _extract_with_rules(url, ywlx1, ywlx2, ywlx3, ywlx4, cleaned_html)

    return {
        "title": output.title,
        "riqi": output.riqi,
        "source": output.source,
        "author": output.author,
        "extract_status": output.extract_status,
        "content_blocks": output.content_blocks,
    }


@mcp.tool()
def query_archive(
    company: str | None = None,
    status: str | None = None,
    limit: int = 50,
) -> dict:
    """查询已归档的页面记录。

    Args:
        company: 按公司名精确筛选
        status: 按状态筛选（pending / done / failed / skipped）
        limit: 返回条数上限（默认 50，最大 200）

    Returns:
        total / items（页面记录列表）
    """
    limit = max(1, min(limit, 200))

    with db.get_session() as session:
        query = session.query(PageRecord)
        if company:
            query = query.filter(PageRecord.gsmc == company)
        if status:
            query = query.filter(PageRecord.status == status)
        total = query.count()
        records = (
            query.order_by(PageRecord.created_at.desc())
            .limit(limit)
            .all()
        )

    return {
        "total": total,
        "items": [_page_record_to_dict(r) for r in records],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="企业官网抓取归档 MCP Server")
    parser.add_argument(
        "--http",
        action="store_true",
        help="以 HTTP SSE 模式启动（默认 stdio）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8001,
        help="HTTP 模式监听端口（默认 8001）",
    )
    args = parser.parse_args()

    logger.info("MCP Server 启动 (transport={})", "http" if args.http else "stdio")
    if args.http:
        mcp.run(transport="http", port=args.port)
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
