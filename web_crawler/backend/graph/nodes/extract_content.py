"""正文内容提取节点。

对 single_content / detail 页面，使用 LLM 提取结构化 JSON。
"""

from __future__ import annotations

from pathlib import Path

from bs4 import BeautifulSoup
from jinja2 import Template
from pydantic import BaseModel, Field

from config import settings
from graph.state import AgentState
from llm import llm_client
from logger import logger
from models.content import ContentBlock, PageResult
from tools.html_cleaner import preprocess_html

PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "extract_content.jinja2"


class ExtractContentOutput(BaseModel):
    """LLM 输出的正文结构化内容。"""

    gsmc: str = Field(default="", description="公司名称")
    riqi: str = Field(default="", description="发文日期")
    source: str = Field(default="", description="来源")
    author: str = Field(default="", description="作者")
    views: str = Field(default="", description="浏览量")
    title: str = Field(default="", description="文章标题")
    title_style: dict[str, str] = Field(default_factory=dict, description="标题样式字典")
    download_link: str = Field(default="", description="下载链接")
    content_blocks: list[dict] = Field(default_factory=list, description="正文内容块")
    extract_status: str = Field(default="failed", description="提取状态 success/partial/failed")


VALID_BLOCK_TYPES = {"heading", "paragraph", "image", "video", "table", "form"}
VALID_STYLE_HINTS = {
    "normal", "bold", "red", "blue", "center",
    "image_center", "image_gallery", "section_title", "basic_table",
}


def _extract_title_from_html(html: str) -> str:
    """从 HTML 中规则提取标题。"""
    soup = BeautifulSoup(html, "lxml")
    h1 = soup.find("h1")
    if h1:
        return h1.get_text(strip=True)
    title_tag = soup.find("title")
    if title_tag:
        return title_tag.get_text(strip=True)
    return ""


def _extract_date_from_html(html: str) -> str:
    """从 HTML 中规则提取发布日期。

    优先级：
    1. <meta property="article:published_time">
    2. <meta name="publishdate|pubdate|publish_date|date|article_date">
    3. <time> 标签（优先 datetime 属性）
    4. 页面文本正则兜底
    """
    import re

    soup = BeautifulSoup(html, "lxml")

    # 1. meta property="article:published_time"
    meta = soup.find("meta", attrs={"property": "article:published_time"})
    if meta:
        content = (meta.get("content") or "").strip()
        if content:
            return content

    # 2. meta name 常见发布日期键
    meta_name_keys = {"publishdate", "pubdate", "publish_date", "date", "article_date"}
    for meta_tag in soup.find_all("meta", attrs={"name": True}):
        name = (meta_tag.get("name") or "").lower()
        if name in meta_name_keys:
            content = (meta_tag.get("content") or "").strip()
            if content:
                return content

    # 3. <time> 标签：优先 datetime 属性
    time_tag = soup.find("time")
    if time_tag:
        dt = (time_tag.get("datetime") or "").strip()
        if dt:
            return dt
        text = time_tag.get_text(strip=True)
        if text:
            return text

    # 4. 正则兜底
    text = soup.get_text(" ", strip=True)
    patterns = [
        # 2025-04-29 14:23:48 / 2025/04/29 14:23
        r"(\d{4}[/-]\d{1,2}[/-]\d{1,2}(?:\s+\d{1,2}:\d{1,2}(?::\d{1,2})?)?)",
        # 2025年4月29日 14:23
        r"(\d{4}年\d{1,2}月\d{1,2}日(?:\s*\d{1,2}:\d{1,2}(?::\d{1,2})?)?)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    return ""


def _sanitize_content_blocks(blocks: list[dict]) -> list[ContentBlock]:
    """清洗 content_blocks，确保类型和字段合法。"""
    result = []
    for block in blocks:
        block_type = block.get("type", "paragraph")
        if block_type not in VALID_BLOCK_TYPES:
            block_type = "paragraph"

        style_hint = block.get("style_hint", "normal")
        if style_hint not in VALID_STYLE_HINTS:
            style_hint = "normal"

        style = block.get("style", {}) or {}
        if not isinstance(style, dict):
            style = {}
        style = {k: v for k, v in style.items() if k in {"color", "font_size", "font_weight", "text_align"}}

        cleaned = ContentBlock(
            type=block_type,
            content=block.get("content", "") if block_type in ("heading", "paragraph") else "",
            src=block.get("src", "") if block_type in ("image", "video") else "",
            alt=block.get("alt", "") if block_type == "image" else "",
            caption=block.get("caption", ""),
            headers=block.get("headers", []) if block_type == "table" else [],
            rows=block.get("rows", []) if block_type == "table" else [],
            form_html=block.get("form_html", "") if block_type == "form" else "",
            style_hint=style_hint,
            style=style,
        )
        result.append(cleaned)
    return result


def _extract_with_llm(
    page_url: str,
    ywlx1: str,
    ywlx2: str,
    ywlx3: str,
    ywlx4: str,
    html_content: str,
) -> ExtractContentOutput:
    """使用 LLM 提取正文内容。"""
    try:
        with open(PROMPT_PATH, "r", encoding="utf-8") as f:
            template = Template(f.read())
    except OSError as e:
        logger.error("读取 Prompt 文件失败: {} - {}", PROMPT_PATH, e)
        raise

    prompt = template.render(
        page_url=page_url,
        ywlx1=ywlx1,
        ywlx2=ywlx2,
        ywlx3=ywlx3,
        ywlx4=ywlx4,
        html_content=html_content,
    )

    output = llm_client.invoke_json(
        system_prompt="你是一个网页正文提取助手。",
        user_prompt=prompt,
        output_model=ExtractContentOutput,
    )
    return output


def _extract_with_rules(
    page_url: str,
    ywlx1: str,
    ywlx2: str,
    ywlx3: str,
    ywlx4: str,
    html_content: str,
) -> ExtractContentOutput:
    """规则 fallback：简单提取标题、日期、段落、图片。"""
    soup = BeautifulSoup(html_content, "lxml")

    title = _extract_title_from_html(html_content)
    riqi = _extract_date_from_html(html_content)

    content_blocks: list[ContentBlock] = []

    # 标题作为 heading block 插入正文开头
    if title:
        content_blocks.append(ContentBlock(type="heading", content=title))

    # 提取段落
    for p in soup.find_all("p")[:30]:
        text = p.get_text(strip=True)
        if text and len(text) > 5:
            content_blocks.append(ContentBlock(type="paragraph", content=text))

    # 提取图片
    for img in soup.find_all("img")[:20]:
        src = img.get("src") or img.get("data-src") or img.get("original-src") or img.get("lazy-src") or ""
        alt = img.get("alt", "")
        if src:
            content_blocks.append(ContentBlock(type="image", src=src, alt=alt))

    status = "success" if content_blocks else "failed"
    if not title:
        status = "failed"

    return ExtractContentOutput(
        gsmc="",
        riqi=riqi,
        source="",
        author="",
        views="",
        title=title,
        title_style={},
        download_link="",
        content_blocks=[block.model_dump() for block in content_blocks],
        extract_status=status,
    )


def extract_content_node(state: AgentState) -> dict:
    """LangGraph Node：提取正文内容。

    输入：state.current_url, state.current_page.html_content, state.nav_nodes
    输出：state.results 新增 PageResult
    """
    current_url = state.get("current_url", "")
    html_content = state.get("current_page", {}).get("html_content", "")

    if not current_url or not html_content:
        logger.error("extract_content 节点缺少 URL 或 HTML 内容")
        return {"results": state.get("results", [])}

    # 查找导航节点
    nav_node = {}
    for node in state.get("nav_nodes", []):
        if node.get("url") == current_url:
            nav_node = node
            break

    ywlx1 = nav_node.get("ywlx1", "")
    ywlx2 = nav_node.get("ywlx2", "无")
    ywlx3 = nav_node.get("ywlx3", "无")
    ywlx4 = nav_node.get("ywlx4", "无")

    cleaned_html = preprocess_html(html_content, current_url)

    if settings.llm_api_key:
        try:
            output = _extract_with_llm(current_url, ywlx1, ywlx2, ywlx3, ywlx4, cleaned_html)
            logger.info("LLM 正文提取: {} -> {}", current_url, output.extract_status)
        except Exception as e:
            logger.warning("LLM 正文提取失败，使用规则 fallback: {}", e)
            output = _extract_with_rules(current_url, ywlx1, ywlx2, ywlx3, ywlx4, cleaned_html)
    else:
        output = _extract_with_rules(current_url, ywlx1, ywlx2, ywlx3, ywlx4, cleaned_html)

    content_blocks = _sanitize_content_blocks(output.content_blocks or [])

    page_result = PageResult(
        gsmc=output.gsmc or nav_node.get("gsmc", state.get("company_name", "")),
        ywlx1=ywlx1,
        ywlx2=ywlx2,
        ywlx3=ywlx3,
        ywlx4=ywlx4,
        riqi=output.riqi or "",
        source=output.source or "",
        author=output.author or "",
        views=output.views or "",
        title=output.title or _extract_title_from_html(html_content),
        title_style=output.title_style or {},
        url=current_url,
        zdr=output.author or "",
        timestamp="",
        index="",
        download_link=output.download_link or "",
        content_blocks=content_blocks,
        extract_status=output.extract_status if output.extract_status in ("success", "partial", "failed") else "failed",
        source_note=state.get("current_page", {}).get("source_note", ""),
    )

    results = state.get("results", []) + [page_result]
    return {"results": results}
