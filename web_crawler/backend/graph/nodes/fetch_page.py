"""抓取当前页面节点。

职责：
1. 从 url_queue 中取出一个未处理的 URL；
2. 检查数据库，若已成功/已跳过则跳过；failed 允许重试（避免临时失败永久跳过）；
3. 使用 WebFetcher 抓取页面；
4. 若内容为空或不完整，且配置允许，则 fallback 到 JS 渲染；
5. 更新 state.current_url 和 state.current_page.html_content。
"""

from __future__ import annotations

from bs4 import BeautifulSoup

from config import settings
from graph.state import AgentState
from logger import logger
from models.db import db
from tools.fetcher import fetch_page as fetch_page_tool

# 内容完整性判断阈值（抽取为常量，便于调整）
MIN_HTML_LENGTH = 500
MIN_TEXT_LENGTH = 100


def _is_content_incomplete(html: str) -> bool:
    """判断页面内容是否不完整，需要启用 JS 渲染。"""
    if not html or len(html.strip()) < MIN_HTML_LENGTH:
        return True

    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(strip=True)
    if len(text) < MIN_TEXT_LENGTH:
        return True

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
    # 强制重抓：忽略 DB 断点记录，全部重新抓取（用户显式发起，覆盖历史 done/skipped）
    force_refresh = bool(state.get("force_refresh", False))
    # 因 DB 历史记录跳过的 URL 数（沿用旧值累加，summary 展示用）
    db_skipped_count = state.get("db_skipped_count", 0)

    # 先把上一轮 current_url 标记为已处理。
    previous_url = state.get("current_url", "")
    previous_html = state.get("current_page", {}).get("html_content", "")
    if previous_url and previous_url not in processed_urls:
        if previous_html:
            # 上轮成功，正常标记
            processed_urls.add(previous_url)
        else:
            # 上轮失败：已写库 status=failed，也标记避免无限重试同一 URL
            processed_urls.add(previous_url)

    # 找出一个未处理的 URL
    current_url = ""
    # 批量查询数据库，避免 N+1（仅查未处理且不在 processed_urls 的 URL）
    candidates = [url for url in url_queue if url not in processed_urls]
    if candidates and not force_refresh:
        existing_map = db.get_pages_by_urls(candidates)
        for url in candidates:
            existing = existing_map.get(url)
            if existing and existing.status in ("done", "skipped"):
                processed_urls.add(url)
                db_skipped_count += 1
                logger.info("数据库已存在成功/跳过记录，跳过: {} ({})", url, existing.status)
                continue
            current_url = url
            break
    elif candidates:
        # 强制重抓：不查 DB，直接取第一个候选
        current_url = candidates[0]

    if not current_url:
        if db_skipped_count:
            logger.info(
                "所有 URL 已处理完毕（其中 {} 个因数据库历史记录跳过，如需重抓请使用强制重抓）",
                db_skipped_count,
            )
        else:
            logger.info("所有 URL 已处理完毕")
        return {
            "current_url": "",
            "current_page": {"html_content": ""},
            "processed_urls": list(processed_urls),
            "db_skipped_count": db_skipped_count,
            # 新页面重置：防跨页面累积（P1-1/P2-1）
            "llm_call_count": 0,
            "quality_status": "",
        }

    logger.info("开始抓取页面: {}", current_url)

    # 第一次抓取：默认非 JS
    result = fetch_page_tool(current_url, use_js=False)

    # 如果 httpx 完全失败，也尝试 JS fallback（动态页面兜底）
    if result.status != "success" and settings.js_reader_fallback:
        logger.warning("httpx 抓取失败，尝试 JS 渲染: {}", current_url)
        js_result = fetch_page_tool(current_url, use_js=True)
        if js_result.status == "success":
            result = js_result

    # 如果成功但内容不完整，且配置允许，启用 JS 渲染
    if result.status == "success" and _is_content_incomplete(result.html) and settings.js_reader_fallback:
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
        # 失败时保留 current_url 和失败信息，供反爬专家 Agent 介入决策
        # 不加入 processed_urls，让 anti_crawl_agent 决定是否放弃
        return {
            "current_url": current_url,
            "current_page": {
                "url": current_url,
                "html_content": "",
                "fetch_failed": True,
                "fetch_method": result.method,
                "error_msg": result.error,
                "retry_count": 0,
                # 初始化已尝试策略列表（P2-3：供 anti_crawl_agent 累积使用）
                "tried_strategies": [result.method] if result.method else [],
            },
            "processed_urls": list(processed_urls),
            "db_skipped_count": db_skipped_count,
            # 新页面重置：防跨页面累积（P1-1/P2-1）
            "llm_call_count": 0,
            "quality_status": "",
        }

    logger.info("页面抓取成功: {}，方法: {}，大小: {} bytes", current_url, result.method, len(result.html))

    return {
        "current_url": current_url,
        "current_page": {
            "url": current_url,
            "html_content": result.html,
            "fetch_failed": False,
            "fetch_method": result.method,
            "retry_count": 0,
        },
        "processed_urls": list(processed_urls),
        "db_skipped_count": db_skipped_count,
        # 新页面重置：防跨页面累积（P1-1/P2-1）
        "llm_call_count": 0,
        "quality_status": "",
    }
