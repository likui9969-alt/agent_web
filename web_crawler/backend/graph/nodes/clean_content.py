"""内容清洗节点。

对 PageResult.content_blocks 做规范化清洗：
- 块类型校验
- 图片去重
- 标题去重
- 空块删除
- 字段补齐
"""

from __future__ import annotations

from graph.state import AgentState
from logger import logger
from models.content import ContentBlock, PageResult


VALID_BLOCK_TYPES = {"heading", "paragraph", "image", "video", "table", "form"}
VALID_STYLE_HINTS = {
    "normal", "bold", "red", "blue", "center",
    "image_center", "image_gallery", "section_title", "basic_table",
}
VALID_STYLE_KEYS = {"color", "font_size", "font_weight", "text_align"}


def _sanitize_style(style: dict | None) -> dict[str, str]:
    """清洗 style 对象，只保留合法键。"""
    if not isinstance(style, dict):
        return {}
    return {k: str(v) for k, v in style.items() if k in VALID_STYLE_KEYS}


def _remove_empty_blocks(blocks: list[ContentBlock]) -> list[ContentBlock]:
    """删除空内容块。"""
    result = []
    for block in blocks:
        if block.type in ("heading", "paragraph"):
            if block.content and block.content.strip():
                result.append(block)
        elif block.type in ("image", "video"):
            if block.src and block.src.strip():
                result.append(block)
        elif block.type == "table":
            if block.rows:
                result.append(block)
        elif block.type == "form":
            if block.form_html and block.form_html.strip():
                result.append(block)
    return result


def _remove_duplicate_images(blocks: list[ContentBlock]) -> list[ContentBlock]:
    """图片去重：保留后出现的图片。"""
    seen_srcs: set[str] = set()
    result = []

    # 从后往前遍历
    for block in reversed(blocks):
        if block.type in ("image", "video"):
            src = block.src.strip() if block.src else ""
            if not src or src in seen_srcs:
                continue
            seen_srcs.add(src)
        result.append(block)

    return list(reversed(result))


def _remove_duplicate_headings(blocks: list[ContentBlock]) -> list[ContentBlock]:
    """标题去重：保留首次出现的标题。"""
    seen_titles: set[str] = set()
    result = []

    for block in blocks:
        if block.type == "heading":
            text = (block.content or "").strip()
            normalized = text.replace(" ", "").replace("\u3000", "")
            if not normalized or normalized in seen_titles:
                continue
            seen_titles.add(normalized)
        result.append(block)

    return result


def _sanitize_blocks(blocks: list[ContentBlock]) -> list[ContentBlock]:
    """对所有 content_blocks 做规范化。"""
    result = []

    for block in blocks:
        block_type = block.type if block.type in VALID_BLOCK_TYPES else "paragraph"
        style_hint = block.style_hint if block.style_hint in VALID_STYLE_HINTS else "normal"
        style = _sanitize_style(block.style)

        cleaned = ContentBlock(
            type=block_type,
            content=block.content if block_type in ("heading", "paragraph") else "",
            src=block.src if block_type in ("image", "video") else "",
            alt=block.alt if block_type == "image" else "",
            caption=block.caption or "",
            headers=block.headers if block_type == "table" else [],
            rows=block.rows if block_type == "table" else [],
            form_html=block.form_html if block_type == "form" else "",
            style_hint=style_hint,
            style=style,
        )
        result.append(cleaned)

    return result


def clean_content_node(state: AgentState) -> dict:
    """LangGraph Node：清洗 content_blocks。

    输入：state.results 最后一个 PageResult
    输出：更新后的 results
    """
    results = state.get("results", [])
    if not results:
        logger.warning("clean_content 节点没有可清洗的结果")
        return {"results": results}

    # 取出最后一个结果做清洗
    last_result = results[-1]
    if isinstance(last_result, dict):
        last_result = PageResult(**last_result)

    blocks = last_result.content_blocks or []

    # 1. 规范化
    blocks = _sanitize_blocks(blocks)
    # 2. 删除空块
    blocks = _remove_empty_blocks(blocks)
    # 3. 图片去重
    blocks = _remove_duplicate_images(blocks)
    # 4. 标题去重
    blocks = _remove_duplicate_headings(blocks)

    cleaned_result = last_result.model_copy(update={"content_blocks": blocks})

    # 如果清洗后没有内容，更新 extract_status
    if not blocks:
        cleaned_result = cleaned_result.model_copy(update={"extract_status": "failed"})
        logger.warning("清洗后内容为空: {}", cleaned_result.url)
    elif cleaned_result.extract_status == "success" and len(blocks) < 2:
        cleaned_result = cleaned_result.model_copy(update={"extract_status": "partial"})

    updated_results = results[:-1] + [cleaned_result]
    return {"results": updated_results}
