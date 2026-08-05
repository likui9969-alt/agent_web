"""HTML5 生成节点。

将 PageResult 渲染为标准化 HTML5 文件，并写入磁盘。
"""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from config import settings
from graph.state import AgentState, _safe_path_part
from logger import logger
from models.content import ContentBlock, PageResult
from tools.html_cleaner import clean_html_for_output

TEMPLATE_DIR = Path(__file__).resolve().parent.parent.parent / "templates"
env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=True)


def _render_content_blocks(blocks: list[ContentBlock]) -> str:
    """将 content_blocks 渲染为 HTML 字符串。"""
    html_parts = []

    for block in blocks:
        if block.type == "heading":
            style = _style_to_inline(block.style)
            html_parts.append(f'<h2 style="{style}">{_escape_html(block.content)}</h2>')

        elif block.type == "paragraph":
            style = _style_to_inline(block.style)
            html_parts.append(f'<p style="{style}">{_escape_html(block.content)}</p>')

        elif block.type == "image":
            alt = _escape_html(block.alt)
            caption = _escape_html(block.caption)
            img_html = f'<img src="{block.src}" alt="{alt}" referrerpolicy="no-referrer">'
            if caption:
                img_html += f'<p class="caption">{caption}</p>'
            html_parts.append(img_html)

        elif block.type == "video":
            caption = _escape_html(block.caption)
            video_html = f'<video src="{block.src}" controls></video>'
            if caption:
                video_html += f'<p class="caption">{caption}</p>'
            html_parts.append(video_html)

        elif block.type == "table":
            if not block.rows:
                continue
            headers = block.headers or []
            rows = block.rows

            thead = ""
            if headers:
                thead = "<thead><tr>" + "".join(f"<th>{_escape_html(h)}</th>" for h in headers) + "</tr></thead>"

            tbody = "<tbody>"
            for row in rows:
                tbody += "<tr>" + "".join(f"<td>{_escape_html(cell)}</td>" for cell in row) + "</tr>"
            tbody += "</tbody>"

            html_parts.append(f"<table>{thead}{tbody}</table>")

        elif block.type == "form":
            if block.form_html:
                html_parts.append(block.form_html)

    return "\n".join(html_parts)


def _style_to_inline(style: dict[str, str]) -> str:
    """将 style 字典转换为内联样式字符串。"""
    if not style:
        return ""
    return "; ".join(f"{k}: {v}" for k, v in style.items() if v)


def _escape_html(text: str) -> str:
    """转义 HTML 特殊字符。"""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _build_output_path(
    result: PageResult,
    company_name: str = "",
    output_dir: str = "",
) -> Path:
    """根据面包屑层级构建输出文件路径，并防止路径穿越。

    Args:
        result: 页面结果
        company_name: 任务级公司名，仅当 output_dir 为空时回退使用
            （拼接到 settings.output_root_dir 下）。
        output_dir: 任务级输出目录（通常已是 output_root_dir/{company_name}）。
            优先使用，避免与 state.output_dir 不一致。
    """
    # 优先使用传入的 output_dir（与 state.output_dir / export_json 保持一致）
    if output_dir:
        base_dir = Path(output_dir).resolve()
        parts: list[str] = []
    else:
        # 回退：旧逻辑，用 settings.output_root_dir + company 拼接
        base_dir = settings.output_root_dir.resolve()
        company = _safe_path_part(company_name or result.gsmc or "unknown_company")
        parts = [company]

    # 栏目层级（ywlx）
    for ywlx in [result.ywlx1, result.ywlx2, result.ywlx3, result.ywlx4]:
        if ywlx and ywlx != "无":
            parts.append(_safe_path_part(ywlx))

    # 文件名为标题，去除非法字符
    title = _safe_path_part(result.title or "untitled")
    if not title.endswith(".html"):
        filename = f"{title}.html"
    else:
        filename = title

    target_dir = base_dir.joinpath(*parts).resolve()

    # 路径穿越校验：确保最终目录在 base_dir 之内
    if not str(target_dir).startswith(str(base_dir)):
        logger.error("路径穿越被拦截: {}，回退到 base_dir/unknown", target_dir)
        target_dir = base_dir / "unknown"

    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.error("创建目录失败: {} - {}", target_dir, e)
        raise

    # 处理重名，防止极端情况下死循环
    candidate = target_dir / filename
    counter = 2
    max_attempts = 1000
    while candidate.exists() and counter <= max_attempts:
        stem = Path(filename).stem
        suffix = Path(filename).suffix
        candidate = target_dir / f"{stem}_{counter}{suffix}"
        counter += 1

    return candidate


def generate_html_node(state: AgentState) -> dict:
    """LangGraph Node：生成标准化 HTML5 文件。

    输入：state.results 最后一个 PageResult
    输出：更新 file_path，并将 HTML 写入磁盘
    """
    results = state.get("results", [])
    if not results:
        logger.warning("generate_html 节点没有可渲染的结果")
        return {"results": results}

    last_result = results[-1]
    if isinstance(last_result, dict):
        try:
            last_result = PageResult(**last_result)
        except Exception as e:
            logger.error("PageResult 解析失败: {}", e)
            return {"results": results}

    if not last_result.content_blocks and last_result.extract_status == "failed":
        logger.warning("生成 HTML 跳过失败结果: {}", last_result.url)
        return {"results": results}

    try:
        # 渲染 content_blocks 为 HTML
        content_html = _render_content_blocks(last_result.content_blocks)

        # 清洗 HTML
        cleaned_html, warnings = clean_html_for_output(content_html, last_result.url)

        # 构建输出路径（优先使用 state.output_dir，保证与 export_json 一致）
        output_path = _build_output_path(
            last_result,
            state.get("company_name", ""),
            state.get("output_dir", ""),
        )

        # 渲染最终 HTML5
        title_style_inline = _style_to_inline(last_result.title_style or {})
        template = env.get_template("page_template.html")
        final_html = template.render(
            url=last_result.url,
            riqi=last_result.riqi or "",
            title=last_result.title or "无标题",
            title_style=title_style_inline,
            source=last_result.source or "",
            author=last_result.author or "",
            views=last_result.views or "",
            download_link=last_result.download_link or "",
            content_html=cleaned_html,
            warnings=warnings,
        )

        # 写入文件
        output_path.write_text(final_html, encoding="utf-8")
        logger.info("HTML 文件已生成: {}", output_path)

        # 更新结果
        updated_result = last_result.model_copy(update={"file_path": str(output_path)})
        updated_results = results[:-1] + [updated_result]
        return {"results": updated_results}

    except Exception as e:
        logger.error("生成 HTML 失败: {} - {}", getattr(last_result, "url", ""), e)
        # 不写入文件，返回原结果，file_path 保持为空
        return {"results": results}
