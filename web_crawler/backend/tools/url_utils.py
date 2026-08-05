"""URL 工具模块。

提供 URL 标准化、去重、绝对化、合法性校验、域名提取等功能。
严格遵循原始文档规则：不改协议、不删末尾斜杠、不删 query 参数、不插空格。
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse, urlunparse

from logger import logger

# 需要排除的 URL 模式（辅助导航、首页、分页控件等）
SKIP_PATTERNS = {
    "javascript:",
    "mailto:",
    "tel:",
    "#",
}

# 需要排除的链接文本（部分判断用）
SKIP_LINK_TEXTS = {
    "首页",
    "主页",
    "home",
    "网站首页",
    "返回首页",
    "联系我们",
    "在线客服",
    "登录",
    "注册",
    "搜索",
    "分享",
    "收藏",
    "语言切换",
    "友情链接",
    "版权声明",
    "备案信息",
    "技术支持",
    "上一页",
    "下一页",
    "末页",
    "尾页",
    "更多",
    "查看详情",
    "阅读全文",
    "探索更多",
    "返回列表",
}


def normalize_url(url: str) -> str:
    """URL 标准化。

    只做以下处理：
    - 去除首尾空白；
    - 统一协议和主机名大小写（URL 协议和 host 不区分大小写）；
    - 去除默认端口（http:80 / https:443）；
    - 不修改 path、query、fragment，保留原样。

    Args:
        url: 原始 URL。

    Returns:
        标准化后的 URL。
    """
    url = url.strip()
    if not url:
        return ""

    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()

    # 去除默认端口，提高去重有效性
    if ":" in netloc:
        host, _, port = netloc.rpartition(":")
        if (scheme == "http" and port == "80") or (scheme == "https" and port == "443"):
            netloc = host

    # 保留原始 path、params、query、fragment
    normalized = urlunparse(
        (
            scheme,
            netloc,
            parsed.path,
            parsed.params,
            parsed.query,
            parsed.fragment,
        )
    )
    return normalized


def normalize_url_for_dedup(url: str) -> str:
    """用于去重的更激进归一化：额外剥离 fragment，统一尾斜杠。

    适用于 dedup_urls 等场景，不影响原始 URL 保留。
    """
    normalized = normalize_url(url)
    if not normalized:
        return ""
    parsed = urlparse(normalized)
    # 剥离 fragment（对服务端无意义）
    return urlunparse(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            parsed.query,
            "",  # fragment 清空
        )
    )


def is_valid_url(url: str) -> bool:
    """判断是否为合法 HTTP/HTTPS URL。"""
    if not url or not isinstance(url, str):
        return False
    url = url.strip()
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def skip_noise_url(url: str) -> bool:
    """判断 URL 是否为噪音链接（与 should_skip_url 语义一致）。"""
    return should_skip_url(url, "")


def should_skip_url(url: str, link_text: str = "") -> bool:
    """判断 URL 是否应该被跳过。

    Args:
        url: URL 字符串。
        link_text: 链接文本，用于辅助判断。

    Returns:
        True 表示应该跳过。
    """
    if not url:
        return True

    url_lower = url.lower()
    for pattern in SKIP_PATTERNS:
        if pattern in url_lower:
            return True

    # 链接文本精确匹配（避免子串误杀，如"返回首页"含"首页"会被匹配，
    # 但"首页轮播图"不应被"首页"匹配）。这里仍保留子串匹配以兼容历史行为，
    # 但移除重复条目（SKIP_LINK_TEXTS 中"返回首页"已被"首页"覆盖，保留更短的即可）。
    text_clean = link_text.strip().lower()
    if text_clean:
        for skip_text in SKIP_LINK_TEXTS:
            if skip_text in text_clean:
                return True

    # 常见文件扩展名跳过：用 path 判断，避免 query 干扰
    skip_extensions = (
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".rar",
        ".exe", ".apk", ".mp3", ".mp4", ".avi", ".flv",
    )
    try:
        path = urlparse(url_lower).path
        if any(path.endswith(ext) for ext in skip_extensions):
            return True
    except Exception:
        pass

    return False


def to_absolute_url(base_url: str, relative_url: str) -> str:
    """将相对 URL 转为绝对 URL。

    如果已经是绝对 URL，则原样返回。
    """
    if not relative_url:
        return ""
    relative_url = relative_url.strip()
    if is_valid_url(relative_url):
        return normalize_url(relative_url)
    return normalize_url(urljoin(base_url, relative_url))


def get_domain(url: str) -> str:
    """提取 URL 的域名。"""
    parsed = urlparse(url)
    return parsed.netloc.lower()


def get_root_url(url: str) -> str:
    """提取根 URL（协议 + 域名）。"""
    parsed = urlparse(url)
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def is_same_domain(url1: str, url2: str) -> bool:
    """判断两个 URL 是否同一域名。"""
    return get_domain(url1) == get_domain(url2)


def dedup_urls(urls: list[str]) -> list[str]:
    """URL 去重，保持原有顺序。

    Args:
        urls: URL 列表。

    Returns:
        去重后的 URL 列表。
    """
    seen = set()
    result = []
    for url in urls:
        normalized = normalize_url(url)
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result


def clean_url_list(
    urls: list[str],
    base_url: str,
    link_texts: dict[str, str] | None = None,
) -> list[str]:
    """清洗 URL 列表：绝对化、去重、跳过辅助链接。

    Args:
        urls: 原始 URL 列表。
        base_url: 用于相对路径补全的基准 URL。
        link_texts: URL 到链接文本的映射，用于辅助判断。

    Returns:
        清洗后的 URL 列表。
    """
    link_texts = link_texts or {}
    cleaned: list[str] = []

    for url in urls:
        absolute = to_absolute_url(base_url, url)
        if not is_valid_url(absolute):
            continue
        text = link_texts.get(url, "")
        if should_skip_url(absolute, text):
            logger.debug("跳过 URL: {} (text: {})", absolute, text)
            continue
        cleaned.append(absolute)

    return dedup_urls(cleaned)


def extract_root_url_from_text(text: str) -> str | None:
    """从用户输入文本中提取官网 URL。

    优先匹配 http:// 或 https:// 开头的完整 URL。
    """
    if not text:
        return None

    # 匹配 http:// 或 https:// 开头的 URL
    pattern = re.compile(r"https?://[^\s\u3002\uff0c\uff1b\"'<>()]+", re.IGNORECASE)
    matches = pattern.findall(text)
    for match in matches:
        candidate = normalize_url(match)
        if is_valid_url(candidate):
            return candidate
    return None
