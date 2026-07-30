"""图片列表页提取节点。

对 picture_list 类型页面，提取图片和标题，生成 content_blocks。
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
from models.content import ContentBlock, PageResult
from tools.html_cleaner import preprocess_html
from tools.url_utils import normalize_url


PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "extract_picture_links.jinja2"


class ExtractPictureLinksOutput(BaseModel):
    """LLM 输出的图片列表提取结果。"""

    content_blocks: list[dict] = Field(default_factory=list, description="内容块")
    extract_status: str = Field(default="failed", description="提取状态")
    reason: str = Field(default="", description="提取理由")


def _extract_with_rules(html: str, page_url: str) -> list[ContentBlock]:
    """规则 fallback：提取图片和相邻标题。"""
    soup = BeautifulSoup(html, "lxml")
    blocks = []

    for img in soup.find_all("img"):
        src = (
            img.get("src")
            or img.get("data-src")
            or img.get("original-src")
            or img.get("lazy-src")
        )
        if not src:
            continue

        full_src = normalize_url(urljoin(page_url, src))
        alt = img.get("alt", "")

        # 尝试找相邻标题
        caption = ""
        parent = img.find_parent()
        if parent:
            # 优先找兄弟或父容器中的标题类元素
            for selector in ["h2", "h3", "h4", ".title", ".caption", "p"]:
                elem = parent.select_one(selector)
                if elem:
                    text = elem.get_text(strip=True)
                    if text and text != alt:
                        caption = text
                        break

        blocks.append(ContentBlock(type="image", src=full_src, alt=alt, caption=caption))

    return blocks


def _extract_with_llm(page_url: str, html_content: str) -> ExtractPictureLinksOutput:
    """使用 LLM 提取图片列表。"""
    try:
        with open(PROMPT_PATH, "r", encoding="utf-8") as f:
            template = Template(f.read())
    except OSError as e:
        logger.error("读取 Prompt 文件失败: {} - {}", PROMPT_PATH, e)
        raise

    prompt = template.render(page_url=page_url, html_content=html_content)

    output = llm_client.invoke_json(
        system_prompt="你是一个图片列表页提取助手。",
        user_prompt=prompt,
        output_model=ExtractPictureLinksOutput,
    )
    return output


def extract_picture_links_node(state: AgentState) -> dict:
    """LangGraph Node：提取图片列表页。

    输入：state.current_url, state.current_page
    输出：state.results 新增 PageResult
    """
    current_url = state.get("current_url", "")
    html_content = state.get("current_page", {}).get("html_content", "")

    if not current_url or not html_content:
        logger.error("extract_picture_links 节点缺少 URL 或 HTML 内容")
        return {"results": state.get("results", [])}

    # 查找导航节点
    nav_node = {}
    for node in state.get("nav_nodes", []):
        if node.get("url") == current_url:
            nav_node = node
            break

    cleaned_html = preprocess_html(html_content, current_url)

    blocks: list[ContentBlock] = []

    if settings.llm_api_key:
        try:
            output = _extract_with_llm(current_url, cleaned_html)
            blocks = [
                ContentBlock(**block) for block in (output.content_blocks or [])
            ]
            logger.info("LLM 图片列表提取: {} -> {} 块", current_url, len(blocks))
        except Exception as e:
            logger.warning("LLM 图片列表提取失败，使用规则 fallback: {}", e)
            blocks = _extract_with_rules(cleaned_html, current_url)
    else:
        blocks = _extract_with_rules(cleaned_html, current_url)

    page_result = PageResult(
        gsmc=nav_node.get("gsmc", state.get("company_name", "")),
        index=nav_node.get("index", ""),
        ywlx1=nav_node.get("ywlx1", ""),
        ywlx2=nav_node.get("ywlx2", "无"),
        ywlx3=nav_node.get("ywlx3", "无"),
        ywlx4=nav_node.get("ywlx4", "无"),
        title=nav_node.get("ywlx1", ""),
        title_style={},
        url=current_url,
        zdr="",
        timestamp="",
        content_blocks=blocks,
        extract_status="success" if blocks else "failed",
        source_note=state.get("current_page", {}).get("source_note", ""),
    )

    results = state.get("results", []) + [page_result]
    return {"results": results}
