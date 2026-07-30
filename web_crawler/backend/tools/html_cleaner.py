"""HTML 预处理模块。

职责：在交给 LLM 之前，对原始 HTML 做轻量清洗，减少噪音和 Token 消耗。
注意：此模块不替代 LLM 清洗节点，只做安全、可确定性的预处理。

处理内容：
- 删除 script/style/link/iframe/noscript 等标签；
- 基于 class/id 启发式删除导航、页脚、侧边栏、广告、弹窗等；
- 删除 div class="info_N"；
- 删除除图片外的所有超链接；
- 图片 URL 绝对化；
- 图片添加 referrerpolicy="no-referrer"；
- 删除图片 width/height 属性；
- 保留 <time> 标签。
"""

from __future__ import annotations

import re
from typing import Set

from bs4 import BeautifulSoup, Tag

from tools.url_utils import to_absolute_url
from logger import logger


# 噪音标签：直接删除（语义化噪音标签 + 脚本样式等）
NOISE_TAGS = {
    "script", "style", "iframe", "noscript", "object", "embed", "canvas",
    "nav", "header", "footer", "aside", "menu",
}

# 噪音 class/id 关键词（大小写不敏感）
NOISE_SELECTORS = {
    "navigation", "navbar", "sidebar",
    "advert", "adbox", "ad-zone", "banner", "popup", "modal",
    "dialog", "toast", "float", "toolbar", "breadcrumb", "search", "login",
    "register", "share", "comment", "pagination", "page-bar",
}


def _is_noise_element(tag: Tag, remove_pagination: bool = True) -> bool:
    """基于 class/id 判断元素是否为噪音。"""
    if tag.attrs is None:
        return False

    class_attr = tag.get("class", "")
    if isinstance(class_attr, list):
        class_str = " ".join(class_attr)
    else:
        class_str = str(class_attr)

    attrs = " ".join([
        class_str,
        str(tag.get("id", "")),
        str(tag.get("role", "")),
    ]).lower()

    for keyword in NOISE_SELECTORS:
        if not remove_pagination and keyword in ("pagination", "page-bar", "paging"):
            continue
        if keyword in attrs:
            return True
    return False


def _remove_noise(soup: BeautifulSoup, remove_pagination: bool = True) -> BeautifulSoup:
    """删除噪音标签和基于 class/id 的噪音元素。"""
    # 1. 删除噪音标签
    for tag_name in NOISE_TAGS:
        for tag in soup.find_all(tag_name):
            tag.decompose()

    # 2. 删除 link rel="stylesheet"
    for tag in soup.find_all("link", {"rel": "stylesheet"}):
        tag.decompose()

    # 3. 删除 div class="info_N"
    for tag in soup.find_all("div", class_=re.compile(r"\binfo_N\b", re.I)):
        tag.decompose()

    # 4. 基于 class/id 删除噪音容器
    for tag in list(soup.find_all(True)):
        if _is_noise_element(tag, remove_pagination=remove_pagination):
            tag.decompose()

    return soup


def _clean_links(soup: BeautifulSoup, keep_image_links: bool = True) -> BeautifulSoup:
    """删除除图片外的所有超链接。

    保留 <a> 内只包含 <img> 的情况，或者链接指向图片资源的情况。
    """
    image_extensions = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg")

    for a in list(soup.find_all("a")):
        href = (a.get("href") or "").lower()
        is_image_link = href.endswith(image_extensions)
        contains_only_img = all(child.name == "img" for child in a.find_all(True))

        if keep_image_links and (is_image_link or contains_only_img):
            # 保留 <a> 内的 <img>，去掉 <a> 标签但保留子元素
            a.unwrap()
        else:
            # 删除 <a> 但保留内部文本
            a.unwrap()

    return soup


def _process_images(soup: BeautifulSoup, page_url: str) -> BeautifulSoup:
    """处理图片：绝对化 URL、添加 referrerpolicy、删除 width/height。"""
    for img in soup.find_all("img"):
        # 1. 提取真实 src（优先 data-src / original-src / lazy-src）
        src = (
            img.get("data-src")
            or img.get("original-src")
            or img.get("lazy-src")
            or img.get("src")
            or ""
        )
        if src:
            img["src"] = to_absolute_url(page_url, src)

        # 2. 添加 referrerpolicy
        img["referrerpolicy"] = "no-referrer"

        # 3. 删除 width/height
        for attr in ["width", "height", "style"]:
            if attr in img.attrs:
                del img.attrs[attr]

        # 4. 过滤掉明显的小图标/装饰图（可选，这里只做明显过滤）
        width = img.get("width")
        height = img.get("height")
        if width and height:
            try:
                if int(width) <= 30 or int(height) <= 30:
                    img.decompose()
                    continue
            except ValueError:
                pass

    return soup


def _process_videos(soup: BeautifulSoup, page_url: str) -> BeautifulSoup:
    """处理视频：绝对化 src/poster。"""
    for tag in soup.find_all(["video", "audio", "source"]):
        for attr in ["src", "poster"]:
            val = tag.get(attr)
            if val:
                tag[attr] = to_absolute_url(page_url, val)
    return soup


def _remove_empty_tags(soup: BeautifulSoup) -> BeautifulSoup:
    """删除空白标签。"""
    for tag in list(soup.find_all(True)):
        if tag.name in ["br", "hr", "img", "video", "source"]:
            continue
        if not tag.get_text(strip=True) and not tag.find_all(["img", "video", "source"]):
            tag.decompose()
    return soup


def preprocess_html(html: str, page_url: str, keep_links: bool = False) -> str:
    """HTML 预处理入口。

    Args:
        html: 原始 HTML 字符串。
        page_url: 当前页面 URL，用于资源路径绝对化。
        keep_links: 是否保留超链接（URL 发现阶段需要保留）。

    Returns:
        预处理后的 HTML 字符串。
    """
    if not html or not html.strip():
        return ""

    soup = BeautifulSoup(html, "lxml")

    # 1. 删除噪音（URL 发现阶段保留分页控件）
    soup = _remove_noise(soup, remove_pagination=not keep_links)

    # 2. 清理超链接（可选）
    if not keep_links:
        soup = _clean_links(soup)

    # 3. 处理图片
    soup = _process_images(soup, page_url)

    # 4. 处理视频
    soup = _process_videos(soup, page_url)

    # 5. 删除空标签
    soup = _remove_empty_tags(soup)

    result = str(soup)
    logger.debug("HTML 预处理完成: {} → {} bytes", page_url, len(result))
    return result


def _remove_duplicate_titles(soup: BeautifulSoup) -> BeautifulSoup:
    """标题去重：保留首次出现，删除后续重复标题及其父容器。

    同时标题居中；若标题下方正文 > 20 字，正文也居中。
    """
    seen_titles: set[str] = set()

    for tag in list(soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])):
        text = tag.get_text(strip=True)
        normalized = re.sub(r"\s+", "", text)
        if not normalized:
            tag.decompose()
            continue

        if normalized in seen_titles:
            # 删除后续重复标题及其父容器（如果父容器仅包含该标题）
            parent = tag.parent
            tag.decompose()
            if parent and not parent.get_text(strip=True) and parent.name not in ["body", "html"]:
                parent.decompose()
            continue

        seen_titles.add(normalized)
        # 标题居中
        tag["style"] = _merge_style(tag.get("style", ""), "text-align: center;")

        # 标题下方相邻段落若 > 20 字则居中
        next_sibling = tag.find_next_sibling()
        if next_sibling and next_sibling.name == "p":
            p_text = next_sibling.get_text(strip=True)
            if len(p_text) > 20:
                next_sibling["style"] = _merge_style(next_sibling.get("style", ""), "text-align: center;")

    return soup


def _remove_duplicate_images(soup: BeautifulSoup) -> BeautifulSoup:
    """图片去重：保留后出现的图片，删除前面重复的图片。

    按 src 去重。
    """
    seen_srcs: set[str] = set()

    # 从后往前遍历，保留后出现的
    for img in reversed(list(soup.find_all("img"))):
        src = img.get("src", "")
        if not src:
            img.decompose()
            continue
        if src in seen_srcs:
            img.decompose()
        else:
            seen_srcs.add(src)

    return soup


def _merge_style(existing: str, new: str) -> str:
    """合并内联样式，避免重复。"""
    if not existing:
        return new
    if not new:
        return existing
    return (existing.rstrip(";") + "; " + new).strip()


def _remove_width_height_global(soup: BeautifulSoup) -> BeautifulSoup:
    """删除所有元素的 width/height 属性。"""
    for tag in soup.find_all(True):
        for attr in ["width", "height"]:
            if attr in tag.attrs:
                del tag.attrs[attr]
    return soup


def _preserve_time_tags(html: str) -> str:
    """确保 <time> 标签不被误删（占位保护）。"""
    # BeautifulSoup 通常不会删除 time，这里做简单保护
    return html


def clean_html_for_output(html: str, page_url: str) -> tuple[str, list[str]]:
    """完整 HTML 清洗入口，用于最终输出。

    Args:
        html: 原始或预处理后的 HTML。
        page_url: 当前页面 URL。

    Returns:
        (清洗后的 HTML, 警告信息列表)
    """
    warnings: list[str] = []

    if not html or not html.strip():
        return "", ["⚠️ 警告：页面内容为空"]

    # 1. 非法内容检测
    illegal = detect_illegal_content(html)
    if illegal:
        return f"<!-- 无法处理非法内容：{illegal} -->", [f"⚠️ 警告：{illegal}"]

    soup = BeautifulSoup(html, "lxml")

    # 2. 删除噪音
    soup = _remove_noise(soup)

    # 3. 清理链接
    soup = _clean_links(soup)

    # 4. 处理图片
    soup = _process_images(soup, page_url)

    # 5. 处理视频
    soup = _process_videos(soup, page_url)

    # 6. 标题去重与居中
    soup = _remove_duplicate_titles(soup)

    # 7. 图片去重
    soup = _remove_duplicate_images(soup)

    # 8. 删除全局 width/height
    soup = _remove_width_height_global(soup)

    # 9. 删除空标签
    soup = _remove_empty_tags(soup)

    # 片段模式：只返回 body 内部内容，不包含 <html><body> 包装
    if soup.body:
        result = soup.body.decode_contents()
    else:
        result = str(soup)

    # 10. 核心内容缺失检测
    # 注意：标题是否缺失应由调用方根据 PageResult.title 判断，
    # content_html 片段中不一定包含标题（标题单独渲染在 page-title 区）。
    soup_check = BeautifulSoup(result, "lxml")
    has_body = len(soup_check.get_text(strip=True)) > 50
    has_image = bool(soup_check.find("img"))
    has_video = bool(soup_check.find("video"))

    if not has_body and not has_image and not has_video:
        warnings.append("⚠️ 警告：检测到缺失核心内容（正文/图片/视频）")

    logger.debug("HTML 清洗完成: {} → {} bytes", page_url, len(result))
    return result, warnings


def detect_illegal_content(html: str) -> str | None:
    """检测非法内容。

    返回 None 表示无非法内容；返回字符串表示非法原因。
    """
    soup = BeautifulSoup(html, "lxml")

    # 1. script 含 eval/alert 等危险函数
    for script in soup.find_all("script"):
        content = script.string or ""
        if re.search(r"\b(eval|alert|confirm|prompt|document\.write)\b", content, re.I):
            return f"检测到非法脚本内容: {content[:100]}"

    # 2. 广告容器含 JS
    for ad in soup.find_all(class_=re.compile(r"\bad\b|\badvert\b", re.I)):
        text = str(ad)
        if "javascript:" in text.lower() or "<script>" in text.lower():
            return "检测到广告容器含非法 JavaScript"

    return None
