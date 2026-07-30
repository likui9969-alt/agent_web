"""分页链接提取节点。

从 list_with_pagination 类型页面中提取分页 URL，
并推入 url_queue 供后续抓取。
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from jinja2 import Template
from pydantic import BaseModel, Field

from config import settings
from graph.state import AgentState
from llm import llm_client
from logger import logger
from tools.html_cleaner import preprocess_html
from tools.url_utils import is_valid_url, normalize_url


PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "trace_pagination.jinja2"


class TracePaginationOutput(BaseModel):
    """LLM 输出的分页链接列表。"""

    pagination_links: list[str] = Field(default_factory=list, description="分页链接列表")
    sample_pagination_links: list[str] = Field(default_factory=list, description="示例链接")
    is_current_page_only: bool = Field(default=False, description="是否只取当前页")
    reason: str = Field(default="", description="提取理由")


PAGINATION_TEXT = {"上一页", "下一页", "首页", "末页", "尾页", "第一页", "最后一页"}


def _extract_with_rules(html: str, page_url: str) -> list[str]:
    """规则 fallback：从分页控件提取分页链接。"""
    soup = BeautifulSoup(html, "lxml")
    links = []

    for a in soup.find_all("a", href=True):
        text = a.get_text(strip=True)
        href = a["href"]

        # 页码数字或分页文字
        is_pagination = (
            text in PAGINATION_TEXT
            or (text.isdigit() and int(text) > 0)
            or "page" in a.get("class", [])
            or "pagination" in " ".join(a.get("class", [])).lower()
        )

        if not is_pagination:
            continue

        full_url = urljoin(page_url, href)
        full_url = normalize_url(full_url)

        if not is_valid_url(full_url):
            continue

        links.append(full_url)

    return links


def _extract_with_llm(
    page_url: str,
    ywlx1: str,
    is_news: bool,
    html_content: str,
) -> TracePaginationOutput:
    """使用 LLM 提取分页链接。"""
    try:
        with open(PROMPT_PATH, "r", encoding="utf-8") as f:
            template = Template(f.read())
    except OSError as e:
        logger.error("读取 Prompt 文件失败: {} - {}", PROMPT_PATH, e)
        raise

    prompt = template.render(
        page_url=page_url,
        ywlx1=ywlx1,
        is_news="是" if is_news else "否",
        html_content=html_content,
    )

    output = llm_client.invoke_json(
        system_prompt="你是一个网页分页链接提取助手。",
        user_prompt=prompt,
        output_model=TracePaginationOutput,
    )
    return output


def trace_pagination_node(state: AgentState) -> dict:
    """LangGraph Node：提取分页链接。

    输入：state.current_url, state.current_page
    输出：state.url_queue 新增分页链接
    """
    current_url = state.get("current_url", "")
    html_content = state.get("current_page", {}).get("html_content", "")
    is_news = state.get("current_page", {}).get("is_news", False)
    ywlx1 = state.get("current_page", {}).get("ywlx1", "")

    if not current_url or not html_content:
        logger.error("trace_pagination 节点缺少 URL 或 HTML 内容")
        return {"url_queue": state.get("url_queue", [])}

    # 新闻栏目只取当前页
    if is_news:
        logger.info("新闻栏目，不追溯分页: {}", current_url)
        return {"url_queue": state.get("url_queue", [])}

    cleaned_html = preprocess_html(html_content, current_url, keep_links=True)

    links: list[str] = []

    if settings.llm_api_key:
        try:
            output = _extract_with_llm(current_url, ywlx1, is_news, cleaned_html)
            links = output.pagination_links or []
            logger.info("LLM 分页链接提取: {} -> {} 条", current_url, len(links))
        except Exception as e:
            logger.warning("LLM 分页链接提取失败，使用规则 fallback: {}", e)
            links = _extract_with_rules(cleaned_html, current_url)
    else:
        links = _extract_with_rules(cleaned_html, current_url)

    # 去重过滤
    links = [normalize_url(url) for url in links]
    links = [url for url in links if is_valid_url(url)]

    existing = set(state.get("url_queue", []) + state.get("processed_urls", []))
    links = [url for url in links if url not in existing]

    # 限制分页数量
    max_pages = settings.max_pagination_pages
    if max_pages is not None:
        links = links[:max_pages]
    logger.info("非新闻分页，限制为 {} 页: {} 条", max_pages, len(links))

    # 同步生成 nav_nodes，继承当前列表页的 ywlx1-4 层级
    current_page = state.get("current_page", {})
    parent_ywlx = {
        "ywlx1": current_page.get("ywlx1", ""),
        "ywlx2": current_page.get("ywlx2", "无"),
        "ywlx3": current_page.get("ywlx3", "无"),
        "ywlx4": current_page.get("ywlx4", "无"),
    }
    company_name = state.get("company_name", current_page.get("gsmc", ""))

    new_nav_nodes = []
    for url in links:
        new_nav_nodes.append({
            "gsmc": company_name,
            "ywlx1": parent_ywlx["ywlx1"],
            "ywlx2": parent_ywlx["ywlx2"],
            "ywlx3": parent_ywlx["ywlx3"],
            "ywlx4": parent_ywlx["ywlx4"],
            "url": url,
        })

    updated_queue = state.get("url_queue", []) + links
    updated_nav_nodes = state.get("nav_nodes", []) + new_nav_nodes
    return {"url_queue": updated_queue, "nav_nodes": updated_nav_nodes}
