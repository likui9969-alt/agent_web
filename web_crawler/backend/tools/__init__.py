"""工具包。

为避免在缺少可选依赖（httpx、trafilatura 等）时导入失败，
这里仅声明导出列表，实际符号按需从子模块导入。
"""

__all__ = [
    "FetchResult",
    "WebFetcher",
    "fetch_page",
    "preprocess_html",
    "detect_illegal_content",
    "normalize_url",
    "is_valid_url",
    "should_skip_url",
    "to_absolute_url",
    "get_domain",
    "get_root_url",
    "is_same_domain",
    "dedup_urls",
    "clean_url_list",
    "extract_root_url_from_text",
]


def __getattr__(name: str):
    """按需懒加载子模块，避免包加载时强制导入 fetcher 等重依赖模块。"""
    if name in {"FetchResult", "WebFetcher", "fetch_page"}:
        import tools.fetcher as _fetcher
        return getattr(_fetcher, name)
    if name in {"preprocess_html", "detect_illegal_content"}:
        import tools.html_cleaner as _html_cleaner
        return getattr(_html_cleaner, name)
    if name in {
        "clean_url_list",
        "dedup_urls",
        "extract_root_url_from_text",
        "get_domain",
        "get_root_url",
        "is_same_domain",
        "is_valid_url",
        "normalize_url",
        "should_skip_url",
        "to_absolute_url",
    }:
        import tools.url_utils as _url_utils
        return getattr(_url_utils, name)
    raise AttributeError(f"module 'tools' has no attribute '{name}'")
