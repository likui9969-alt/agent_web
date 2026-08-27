"""页面类型判断节点。

根据页面 URL、栏目层级和 HTML 内容，判断页面属于 6 种类型之一：
single_content / list / list_with_pagination / detail / picture_list / unknown
"""

from __future__ import annotations

from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from config import settings
from graph.state import AgentState
from llm import llm_client
from logger import logger
from tools.fetcher import fetch_page as fetch_page_tool
from tools.html_cleaner import preprocess_html
from tools.prompt_loader import load_prompt


class PageTypeOutput(BaseModel):
    """LLM 输出的页面类型判断结果。"""

    page_type: str = Field(
        default="unknown",
        description="页面类型：single_content/list/list_with_pagination/detail/picture_list/unknown",
    )
    next_action: str = Field(
        default="manual_review_or_extract_content",
        description="下一步动作",
    )
    reason: str = Field(default="", description="判断理由")


# SPA 壳页面判定阈值：HTML 小于此字节数（如 Vue/React 壳仅 1-2KB）视为疑似壳页面。
# 重抓无副作用（只慢不坏），阈值可适当宽松。
SHELL_HTML_THRESHOLD = 5000
# 壳页面正文文本下限：HTML 虽大但可见文本极少，同样是"空壳"特征
SHELL_TEXT_THRESHOLD = 200


VALID_PAGE_TYPES = {
    "single_content",
    "list",
    "list_with_pagination",
    "detail",
    "picture_list",
    "unknown",
}

NEXT_ACTION_MAP = {
    "single_content": "extract_content",
    "detail": "extract_content",
    "list": "extract_detail_links",
    "list_with_pagination": "trace_pagination_then_extract_detail_links",
    "picture_list": "extract_picture_links",
    "unknown": "manual_review_or_extract_content",
}


def _is_picture_list_by_rules(html: str) -> bool:
    """规则判断是否为 picture_list：图片≥5、无分页控件。"""
    soup = BeautifulSoup(html, "lxml")
    images = soup.find_all("img")
    if len(images) < 5:
        return False

    # 检查是否有分页控件
    pagination_keywords = {"pagination", "page-bar", "pageNav", "paging", "pages"}
    for elem in soup.find_all(True):
        attrs = " ".join([
            elem.get("class", "") if isinstance(elem.get("class"), str) else " ".join(elem.get("class", [])),
            elem.get("id", ""),
        ]).lower()
        for kw in pagination_keywords:
            if kw in attrs:
                return False
    return True


def _is_detail_page_by_rules(html: str) -> bool:
    """规则判断是否为 detail：有明确 h1 和多个段落。"""
    soup = BeautifulSoup(html, "lxml")
    h1 = soup.find("h1")
    paragraphs = soup.find_all("p")
    return bool(h1) and len(paragraphs) >= 3


def _is_list_page_by_rules(html: str) -> bool:
    """规则判断是否为 list：有多个标题链接或列表项。"""
    soup = BeautifulSoup(html, "lxml")
    links = soup.find_all("a")
    list_items = soup.find_all("li")
    return len(links) >= 5 or len(list_items) >= 5


def _looks_like_shell(html: str) -> bool:
    """判断是否疑似 SPA 壳页面（httpx 拿到的是 JS 渲染前的空壳）。

    特征：HTML 过小，或 HTML 不小但可见文本极少（大量脚本/模板、少量正文）。
    """
    if len(html) < SHELL_HTML_THRESHOLD:
        return True
    try:
        soup = BeautifulSoup(html, "lxml")
        text = soup.get_text(strip=True)
        return len(text) < SHELL_TEXT_THRESHOLD
    except Exception:
        return False


def _classify_with_llm(
    page_url: str,
    ywlx1: str,
    html_content: str,
) -> PageTypeOutput:
    """使用 LLM 判断页面类型。"""
    template = load_prompt("page_classify.jinja2")
    prompt = template.render(
        page_url=page_url,
        ywlx1=ywlx1,
        html_content=html_content,
    )

    output = llm_client.invoke_json(
        system_prompt="你是一个网页类型判断助手。",
        user_prompt=prompt,
        output_model=PageTypeOutput,
    )
    return output


def _classify_with_rules(
    page_url: str,
    ywlx1: str,
    html_content: str,
) -> PageTypeOutput:
    """规则 fallback：按简单启发式判断页面类型。"""
    if _is_picture_list_by_rules(html_content):
        return PageTypeOutput(page_type="picture_list", next_action="extract_picture_links", reason="规则：图片≥5且无分页")

    # 优先判断详情页：有明确 h1 和若干正文段落，避免被导航链接数量误判为列表
    if _is_detail_page_by_rules(html_content):
        return PageTypeOutput(page_type="detail", next_action="extract_content", reason="规则：有 h1 和正文段落")

    if _is_list_page_by_rules(html_content):
        # 检查是否有分页
        soup = BeautifulSoup(html_content, "lxml")
        pagination_keywords = {"上一页", "下一页", "末页", "尾页", "pagination", "page"}
        text = soup.get_text()
        has_pagination = any(kw in text for kw in pagination_keywords)
        if has_pagination:
            return PageTypeOutput(
                page_type="list_with_pagination",
                next_action="trace_pagination_then_extract_detail_links",
                reason="规则：有列表和分页控件",
            )
        return PageTypeOutput(page_type="list", next_action="extract_detail_links", reason="规则：有列表无分页")

    # 默认按 single_content 处理（兜底）
    return PageTypeOutput(page_type="single_content", next_action="extract_content", reason="规则：默认按单页内容处理")


def classify_page_node(state: AgentState) -> dict:
    """LangGraph Node：判断当前页面类型。

    输入：state.current_url, state.nav_nodes, state.current_page.html_content
    输出：state.current_page.page_type, next_action
    """
    current_url = state.get("current_url", "")
    if not current_url:
        logger.error("current_url 为空，无法判断页面类型")
        return {
            "current_page": {"page_type": "unknown", "next_action": "manual_review_or_extract_content"},
            "page_types": state.get("page_types", []),
        }

    # 查找当前 URL 对应的导航节点，获取 ywlx1
    ywlx1 = ""
    for node in state.get("nav_nodes", []):
        if node.get("url") == current_url:
            ywlx1 = node.get("ywlx1", "")
            break

    html_content = state.get("current_page", {}).get("html_content", "")
    if not html_content:
        logger.warning("当前页面无 HTML 内容，默认 unknown: {}", current_url)
        # 空 HTML 也记录 page_type，便于 export_json 过滤
        updated_page_types = [pt for pt in state.get("page_types", []) if pt.get("url") != current_url]
        updated_page_types.append({"url": current_url, "page_type": "unknown"})
        return {
            "current_page": {
                "page_type": "unknown",
                "next_action": "manual_review_or_extract_content",
            },
            "page_types": updated_page_types,
        }

    # 预处理 HTML 用于判断：LLM 使用标准清洗；规则 fallback 基于原始 HTML 判断结构，
    # 避免 preprocess_html 误删导航链接和分页控件导致列表页被错分为 single_content。
    cleaned_html = preprocess_html(html_content, current_url)
    rule_html = html_content

    # 使用 LLM 或规则判断
    if settings.llm_api_key:
        try:
            output = _classify_with_llm(current_url, ywlx1, cleaned_html)
            logger.info("LLM 页面类型判断: {} -> {}", current_url, output.page_type)
            # LLM 判 unknown 时规则复核：LLM 对同一页面分类存在摇摆
            # （2026-08-24 实测 bytedance 同页同内容一次 single_content 一次 unknown），
            # unknown 直接进 manual_review 会静默丢产出；规则兜底给出可处理类型，
            # 交给下游内容质量 Agent 把关（宁提取勿跳过）。
            if output.page_type == "unknown":
                rule_output = _classify_with_rules(current_url, ywlx1, rule_html)
                logger.info(
                    "LLM 分类 unknown，规则复核: {} -> {}",
                    current_url, rule_output.page_type,
                )
                output = rule_output
        except Exception as e:
            logger.warning("LLM 页面类型判断失败，使用规则 fallback: {}", e)
            output = _classify_with_rules(current_url, ywlx1, rule_html)
    else:
        output = _classify_with_rules(current_url, ywlx1, rule_html)

    # 校验输出
    page_type = output.page_type if output.page_type in VALID_PAGE_TYPES else "unknown"
    next_action = NEXT_ACTION_MAP.get(page_type, "manual_review_or_extract_content")

    # SPA 壳页面救援：分类为 unknown 且 HTML 呈壳特征（httpx 拿到 JS 渲染前的空壳）
    # 且当前不是 JS 渲染结果时，用 Playwright 重抓一次再分类。
    # 典型案例：picc.zhiye.com httpx 仅得 1.5KB 壳 → unknown → 整站零产出。
    fetch_method = state.get("current_page", {}).get("fetch_method", "")
    refetched_html = ""
    if (
        page_type == "unknown"
        and _looks_like_shell(html_content)
        and fetch_method not in ("playwright", "playwright_with_headers")
    ):
        logger.info(
            "疑似 SPA 壳页面（{} bytes，方法 {}），JS 渲染重抓: {}",
            len(html_content), fetch_method or "unknown", current_url,
        )
        retry = fetch_page_tool(current_url, use_js=True)
        if retry.status == "success" and len(retry.html) > len(html_content):
            refetched_html = retry.html
            cleaned_html = preprocess_html(refetched_html, current_url)
            rule_html = refetched_html
            if settings.llm_api_key:
                try:
                    output = _classify_with_llm(current_url, ywlx1, cleaned_html)
                except Exception as e:
                    logger.warning("JS 渲染后 LLM 分类失败，使用规则: {}", e)
                    output = _classify_with_rules(current_url, ywlx1, rule_html)
            else:
                output = _classify_with_rules(current_url, ywlx1, rule_html)
            page_type = output.page_type if output.page_type in VALID_PAGE_TYPES else "unknown"
            next_action = NEXT_ACTION_MAP.get(page_type, "manual_review_or_extract_content")
            logger.info(
                "JS 渲染后（{} bytes）重新分类: {} -> {}",
                len(refetched_html), current_url, page_type,
            )
        else:
            logger.warning("SPA 壳页面 JS 渲染重抓未获得更多内容: {}", current_url)

    # 新闻栏目特殊规则：不影响 page_type 判断，但记录到状态中供后续节点使用
    is_news = "新闻" in (ywlx1 or "")

    # 追加到全局 page_types，供 export_json 后处理过滤列表/未知页
    updated_page_types = list(state.get("page_types", []))
    # 替换同 URL 旧记录（避免重试时重复）
    updated_page_types = [pt for pt in updated_page_types if pt.get("url") != current_url]
    updated_page_types.append({"url": current_url, "page_type": page_type})

    current_page_update = {
        "url": current_url,
        "page_type": page_type,
        "next_action": next_action,
        "ywlx1": ywlx1,
        "is_news": is_news,
    }
    # SPA 救援成功时，把 JS 渲染后的完整 HTML 回写，供下游提取节点使用
    if refetched_html:
        current_page_update["html_content"] = refetched_html
        current_page_update["fetch_method"] = "playwright"

    return {
        "current_page": current_page_update,
        "page_types": updated_page_types,
    }
