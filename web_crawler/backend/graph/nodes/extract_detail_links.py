"""列表页详情链接提取节点。

从 list 类型页面中提取详情页 URL，并推入 url_queue。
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
from tools.url_utils import is_valid_url, normalize_url, skip_noise_url


PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "extract_detail_links.jinja2"


class ExtractDetailLinksOutput(BaseModel):
    """LLM 输出的详情链接列表。"""

    detail_links: list[dict] = Field(default_factory=list, description="详情链接列表，每项含 url、title、index")
    sample_detail_links: list[str] = Field(default_factory=list, description="示例链接")
    is_current_page_only: bool = Field(default=False, description="是否只取当前页")
    reason: str = Field(default="", description="提取理由")


NOISE_TEXT = {
    "更多", "查看详情", "阅读全文", "了解详情", "查看全部",
    "查看更多", "进入详情", "点击了解", "探索更多", "返回列表",
    "上一页", "下一页", "首页", "末页", "尾页",
}


def _extract_with_rules(html: str, page_url: str) -> list[str]:
    """规则 fallback：从列表页提取详情链接。"""
    soup = BeautifulSoup(html, "lxml")
    links = []

    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = a.get_text(strip=True)

        if not href or text in NOISE_TEXT:
            continue

        full_url = urljoin(page_url, href)
        full_url = normalize_url(full_url)

        if not is_valid_url(full_url) or skip_noise_url(full_url):
            continue

        # 简单启发式：链接文本像标题且有一定长度
        if len(text) >= 4 and len(text) <= 80:
            links.append(full_url)

    return links


def _extract_with_llm(
    page_url: str,
    ywlx1: str,
    is_news: bool,
    html_content: str,
) -> ExtractDetailLinksOutput:
    """使用 LLM 提取详情链接。"""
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
        system_prompt="你是一个网页列表页分析助手。",
        user_prompt=prompt,
        output_model=ExtractDetailLinksOutput,
    )
    return output


def extract_detail_links_node(state: AgentState) -> dict:
    """LangGraph Node：提取列表页详情链接。

    输入：state.current_url, state.current_page
    输出：state.url_queue 新增链接
    """
    current_url = state.get("current_url", "")
    html_content = state.get("current_page", {}).get("html_content", "")
    is_news = state.get("current_page", {}).get("is_news", False)
    ywlx1 = state.get("current_page", {}).get("ywlx1", "")

    if not current_url or not html_content:
        logger.error("extract_detail_links 节点缺少 URL 或 HTML 内容")
        return {"url_queue": state.get("url_queue", [])}

    cleaned_html = preprocess_html(html_content, current_url, keep_links=True)

    links: list[str] = []

    if settings.llm_api_key:
        try:
            output = _extract_with_llm(current_url, ywlx1, is_news, cleaned_html)
            links = [item.get("url", "") for item in output.detail_links if item.get("url")]
            logger.info("LLM 详情链接提取: {} -> {} 条", current_url, len(links))
        except Exception as e:
            logger.warning("LLM 详情链接提取失败，使用规则 fallback: {}", e)
            links = _extract_with_rules(cleaned_html, current_url)
    else:
        links = _extract_with_rules(cleaned_html, current_url)

    # 去重并过滤
    links = [normalize_url(url) for url in links]
    links = [url for url in links if is_valid_url(url) and not skip_noise_url(url)]

    existing = set(state.get("url_queue", []) + state.get("processed_urls", []))
    new_links = [url for url in links if url not in existing]

    if is_news:
        logger.info("新闻栏目只取当前页详情链接: {} 条", len(new_links))
    else:
        logger.info("非新闻列表页提取详情链接: {} 条", len(new_links))

    # 同步生成 nav_nodes，继承当前列表页的 ywlx1-4 层级，避免详情页层级丢失
    current_page = state.get("current_page", {})
    parent_ywlx = {
        "ywlx1": current_page.get("ywlx1", ""),
        "ywlx2": current_page.get("ywlx2", "无"),
        "ywlx3": current_page.get("ywlx3", "无"),
        "ywlx4": current_page.get("ywlx4", "无"),
    }
    company_name = state.get("company_name", current_page.get("gsmc", ""))

    new_nav_nodes = []
    for idx, url in enumerate(new_links, start=1):
        new_nav_nodes.append({
            "gsmc": company_name,
            "ywlx1": parent_ywlx["ywlx1"],
            "ywlx2": parent_ywlx["ywlx2"],
            "ywlx3": parent_ywlx["ywlx3"],
            "ywlx4": parent_ywlx["ywlx4"],
            "url": url,
            "index": f"{current_page.get('index', '')}-{idx}".lstrip("-"),
        })

    updated_queue = state.get("url_queue", []) + new_links
    updated_nav_nodes = state.get("nav_nodes", []) + new_nav_nodes
    return {"url_queue": updated_queue, "nav_nodes": updated_nav_nodes}
