"""HTML 生成结果验证节点。

对 generate_html 生成的文件执行两类验证：
1. 结构验证：首行 URL 注释、四大模块、资源绝对路径。
2. 内容一致性验证：生成 HTML 与原网页正文对比，确保文字、图片、视频未被遗漏或错位。
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from graph.state import AgentState
from logger import logger
from models.content import PageResult
from tools.html_cleaner import preprocess_html

# 常量定义
MIN_TEXT_LENGTH = 5
MAX_ERROR_SAMPLE = 3


@dataclass
class HTMLValidationError:
    """HTML 验证错误项（可序列化）。"""

    rule: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def _read_generated_html(file_path: str) -> str | None:
    """读取生成的 HTML 文件，失败返回 None。"""
    if not file_path or not Path(file_path).exists():
        return None
    try:
        return Path(file_path).read_text(encoding="utf-8")
    except OSError as e:
        logger.error("读取 HTML 文件失败: {} - {}", file_path, e)
        return None


def _validate_url_comment(html_content: str, expected_url: str) -> list[HTMLValidationError]:
    """验证首行是否包含 URL 注释。"""
    errors: list[HTMLValidationError] = []
    lines = [line.strip() for line in html_content.splitlines() if line.strip()]
    if not lines:
        errors.append(HTMLValidationError("url_comment", "HTML 内容为空"))
        return errors

    first_line = lines[0]
    if not first_line.startswith("<!-- url：") and not first_line.startswith("<!-- url:"):
        errors.append(HTMLValidationError("url_comment", "首行缺少 url 注释"))
        return errors

    match = re.search(r"url[：:]\s*(.+?)\s*-->", first_line)
    if not match:
        errors.append(HTMLValidationError("url_comment", "首行 url 注释格式错误"))
    else:
        commented_url = match.group(1).strip()
        if commented_url != expected_url:
            errors.append(
                HTMLValidationError(
                    "url_comment",
                    f"注释 URL 不匹配: {commented_url} != {expected_url}",
                )
            )

    return errors


def _validate_modules(html_content: str) -> list[HTMLValidationError]:
    """验证四大模块是否存在。"""
    errors: list[HTMLValidationError] = []
    soup = BeautifulSoup(html_content, "lxml")

    title = soup.find("h1", class_="page-title")
    if not title or not title.get_text(strip=True):
        errors.append(HTMLValidationError("modules", "缺少标题区（h1.page-title）"))

    # page-meta 在 riqi/source/author/views 全为空时不会渲染，
    # 因此不再作为强制性结构校验项。
    meta = soup.find("div", class_="page-meta")
    if meta and not meta.get_text(strip=True):
        logger.debug("page-meta 存在但内容为空，属于正常情况")

    content = soup.find("div", class_="page-content")
    if not content:
        errors.append(HTMLValidationError("modules", "缺少正文区（.page-content）"))

    footer = soup.find("div", class_="page-footer")
    if not footer:
        errors.append(HTMLValidationError("modules", "缺少页脚元数据区（.page-footer）"))

    return errors


def _validate_resource_paths(html_content: str) -> list[HTMLValidationError]:
    """验证所有资源路径均为绝对路径，且 <img> src 不能为空。

    合并原 _validate_resources 与 _validate_absolute_paths，统一处理 img、video、audio、source。
    """
    errors: list[HTMLValidationError] = []
    soup = BeautifulSoup(html_content, "lxml")

    resource_attrs = {
        "img": ["src"],
        "video": ["src", "poster"],
        "audio": ["src"],
        "source": ["src", "srcset"],
    }

    for tag_name, attrs in resource_attrs.items():
        for tag in soup.find_all(tag_name):
            for attr in attrs:
                value = tag.get(attr, "")

                # <img> 的 src 不能为空
                if tag_name == "img" and attr == "src" and not value:
                    errors.append(HTMLValidationError("resource_integrity", "存在 src 为空的图片"))
                    continue

                if not value:
                    continue

                urls = [part.strip().split(" ")[0] for part in value.split(",")]
                for url in urls:
                    parsed = urlparse(url)
                    if not parsed.scheme or not parsed.netloc:
                        errors.append(
                            HTMLValidationError(
                                "absolute_path",
                                f"<{tag_name}> 的 {attr} 不是绝对路径: {url}",
                            )
                        )

    return errors


def _extract_text_sequence(html_content: str) -> list[str]:
    """从 HTML 中提取段落文本序列（用于顺序对比）。"""
    soup = BeautifulSoup(html_content, "lxml")
    texts = []
    for p in soup.find_all("p"):
        text = p.get_text(strip=True)
        if text and len(text) >= MIN_TEXT_LENGTH:
            # 简单归一化：去空白
            normalized = re.sub(r"\s+", "", text)
            if normalized:
                texts.append(normalized)
    return texts


def _extract_media_sequence(html_content: str, tag_name: str | None = None) -> list[str]:
    """从 HTML 中提取指定标签的 src 序列（按出现顺序）。

    Args:
        html_content: HTML 内容。
        tag_name: 指定标签名，如 "img" 或 "video"；不指定则提取两者。
    """
    soup = BeautifulSoup(html_content, "lxml")
    media = []
    tags = [tag_name] if tag_name else ["img", "video"]
    for tag in soup.find_all(tags):
        src = tag.get("src", "")
        if src:
            media.append(src)
    return media


def _is_subsequence(short: list[str], long: list[str]) -> bool:
    """判断 short 是否是 long 的子序列（顺序保持一致）。"""
    if not short:
        return True
    it = iter(long)
    return all(item in it for item in short)


def _validate_text_consistency(
    original_html: str,
    generated_html: str,
) -> list[HTMLValidationError]:
    """验证生成 HTML 是否包含原网页正文文字。"""
    errors: list[HTMLValidationError] = []

    original_texts = _extract_text_sequence(original_html)
    generated_texts = _extract_text_sequence(generated_html)

    if not original_texts:
        return errors

    # 用 set 做 O(1) 查找，避免 O(n²)
    generated_set = set(generated_texts)
    missing = [t for t in original_texts if t not in generated_set]
    if missing:
        sample = " | ".join(missing[:MAX_ERROR_SAMPLE])
        errors.append(
            HTMLValidationError(
                "text_consistency",
                f"生成 HTML 缺少原网页正文文字（{len(missing)} 处）: {sample}",
            )
        )

    # 段落顺序检查：原网页文字序列应是生成 HTML 文字序列的子序列
    if not _is_subsequence(original_texts, generated_texts):
        errors.append(
            HTMLValidationError(
                "text_order",
                "生成 HTML 中段落文字的相对顺序与原网页不一致",
            )
        )

    return errors


def _validate_media_consistency(
    original_html: str,
    generated_html: str,
    media_type: str,
) -> list[HTMLValidationError]:
    """验证生成 HTML 是否包含原网页的图片/视频，且顺序一致。"""
    errors: list[HTMLValidationError] = []

    if media_type == "image":
        original_media = _extract_media_sequence(original_html, "img")
        generated_media = _extract_media_sequence(generated_html, "img")
    elif media_type == "video":
        original_media = _extract_media_sequence(original_html, "video")
        generated_media = _extract_media_sequence(generated_html, "video")
    else:
        return errors

    if not original_media:
        return errors

    # 用 set 做 O(1) 查找
    generated_set = set(generated_media)
    missing = [m for m in original_media if m not in generated_set]
    if missing:
        sample = " | ".join(missing[:3])
        errors.append(
            HTMLValidationError(
                f"{media_type}_consistency",
                f"生成 HTML 缺少原网页{media_type}（{len(missing)} 处）: {sample}",
            )
        )

    if not _is_subsequence(original_media, generated_media):
        errors.append(
            HTMLValidationError(
                f"{media_type}_order",
                f"生成 HTML 中{media_type}的相对顺序与原网页不一致",
            )
        )

    return errors


def _validate_content_consistency(
    original_html: str,
    generated_html: str,
) -> list[HTMLValidationError]:
    """内容一致性验证入口：文字、图片、视频。"""
    errors: list[HTMLValidationError] = []

    # 1. 文字内容
    errors.extend(_validate_text_consistency(original_html, generated_html))
    # 2. 图片内容与顺序
    errors.extend(_validate_media_consistency(original_html, generated_html, "image"))
    # 3. 视频内容与顺序
    errors.extend(_validate_media_consistency(original_html, generated_html, "video"))

    return errors


def validate_html_node(state: AgentState) -> dict:
    """LangGraph Node：验证生成的 HTML 文件。

    输入：state.results 最后一个 PageResult（需含 file_path）
          state.current_page.html_content（原网页 HTML）
    输出：state.summary.validation_errors

    注：重试路径（prepare_retry → clean_content → generate_html）不含 extract_content，
    重试结果与首次一致，只会产生重复文件（_2.html）且浪费 LLM token，因此不重试。
    验证错误记录到 summary.validation_errors 供前端展示，节点直接返回 fetch_page 处理下一个 URL。
    """
    results = state.get("results", [])
    if not results:
        logger.warning("validate_html 节点没有可验证的结果")
        return {"summary": state.get("summary", {})}

    last_result = results[-1]
    if isinstance(last_result, dict):
        try:
            last_result = PageResult(**last_result)
        except Exception as e:
            logger.error("PageResult 解析失败，无法验证: {}", e)
            return {"summary": state.get("summary", {})}

    file_path = last_result.file_path
    generated_html = _read_generated_html(file_path)
    if generated_html is None:
        logger.warning("HTML 文件不存在或读取失败，跳过验证: {}", file_path)
        return {"summary": state.get("summary", {})}

    all_errors: list[HTMLValidationError] = []

    # 结构验证
    all_errors.extend(_validate_url_comment(generated_html, last_result.url))
    all_errors.extend(_validate_modules(generated_html))
    all_errors.extend(_validate_resource_paths(generated_html))

    # 内容一致性验证（与原网页对比）
    original_html = state.get("current_page", {}).get("html_content", "")
    if original_html:
        try:
            # 先对原网页做轻量清洗，去除导航/广告等噪音，保留正文
            cleaned_original = preprocess_html(original_html, last_result.url)
            all_errors.extend(_validate_content_consistency(cleaned_original, generated_html))
        except Exception as e:
            logger.warning(
                "原网页预处理失败，跳过内容一致性验证: {} - {}",
                last_result.url,
                e,
            )
    else:
        logger.warning("缺少原网页 HTML，跳过内容一致性验证: {}", last_result.url)

    summary = state.get("summary", {}).copy()
    validation_errors = summary.get("validation_errors", [])
    for error in all_errors:
        validation_errors.append(
            {
                "url": last_result.url,
                "rule": error.rule,
                "message": error.message,
            }
        )
    summary["validation_errors"] = validation_errors

    if all_errors:
        logger.warning(
            "HTML 验证未通过: {}，共 {} 处错误",
            last_result.url,
            len(all_errors),
        )
    else:
        logger.info("HTML 验证通过: {}", last_result.url)

    return {"summary": summary}
