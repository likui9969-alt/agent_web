"""抓取当前页面节点。

职责：
1. 从 url_queue 中取出一个未处理的 URL；
2. 检查数据库，若已处理则跳过；
3. 使用 WebFetcher 抓取页面；
4. 若内容为空或不完整，且配置允许，则 fallback 到 JS 渲染；
5. 更新 state.current_url 和 state.current_page.html_content。
"""

from __future__ import annotations

from config import settings
from models.db import db
from graph.state import AgentState
from logger import logger
from tools.fetcher import fetch_page as fetch_page_tool


def _is_content_incomplete(html: str) -> bool:
    """判断页面内容是否不完整，需要启用 JS 渲染。"""
    if not html or len(html.strip()) < 500:
        return True

    # 如果正文区域基本为空
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(strip=True)
    if len(text) < 100:
        return True

    # 如果关键内容标签缺失
    has_meaningful = bool(
        soup.find("h1")
        or soup.find("article")
        or soup.find("main")
        or soup.find_all("p")
        or soup.find_all("img")
    )
    return not has_meaningful


def fetch_page_node(state: AgentState) -> dict:
    """LangGraph Node：抓取当前页面。

    输入：state.url_queue, state.processed_urls
    输出：state.current_url, state.current_page.html_content, state.processed_urls
    """
    url_queue = state.get("url_queue", [])
    processed_urls = set(state.get("processed_urls", []))

    # 先把上一轮 current_url 标记为已处理（避免在 fetch_router 中依赖 current_url 副作用）
    previous_url = state.get("current_url", "")
    if previous_url and previous_url not in processed_urls:
        processed_urls.add(previous_url)

    # 找出一个未处理的 URL
    current_url = ""
    for url in url_queue:
        if url in processed_urls:
            continue
        # 检查数据库
        existing = db.get_page_by_url(url)
        if existing and existing.status in ("done", "failed", "skipped"):
            processed_urls.add(url)
            logger.info("数据库已存在记录，跳过: {}", url)
            continue
        current_url = url
        break

    if not current_url:
        logger.info("所有 URL 已处理完毕")
        return {
            "current_url": "",
            "current_page": {"html_content": ""},
            "processed_urls": list(processed_urls),
        }

    logger.info("开始抓取页面: {}", current_url)

    # 第一次抓取：默认非 JS
    result = fetch_page_tool(current_url, use_js=False)

    # 如果内容不完整，且配置允许，启用 JS 渲染
    if result.status == "success" and _is_content_incomplete(result.html):
        if settings.js_reader_fallback:
            logger.warning("页面内容不完整，尝试 JS 渲染: {}", current_url)
            js_result = fetch_page_tool(current_url, use_js=True)
            if js_result.status == "success":
                result = js_result

    if result.status != "success":
        logger.error("页面抓取失败: {} - {}", current_url, result.error)
        db.add_or_update_page(
            url=current_url,
            task_id=state.get("task_id", ""),
            status="failed",
            error_msg=result.error,
        )
        # current_url 不加入 processed_urls，由下一轮 fetch_page 统一收口，
        # 这样 fetch_router 可基于 url_queue + processed_urls 判断是否结束。
        return {
            "current_url": current_url,
            "current_page": {"html_content": "", "retry_count": 0},
            "processed_urls": list(processed_urls),
        }

    logger.info("页面抓取成功: {}，方法: {}，大小: {} bytes", current_url, result.method, len(result.html))

    return {
        "current_url": current_url,
        "current_page": {
            "url": current_url,
            "html_content": result.html,
            "retry_count": 0,
        },
        "processed_urls": list(processed_urls),
    }
