"""LangGraph State 定义。

包含：
- AgentState：整个抓取任务的全局状态
- PageState：单个页面的处理状态
- NavNode：导航叶子节点
"""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from config import settings


def merge_page_state(left: PageState, right: PageState) -> PageState:
    """浅合并 PageState，保留未更新的字段。"""
    merged = dict(left)
    merged.update(right)
    return merged


class NavNode(TypedDict):
    """导航叶子节点。"""

    gsmc: str          # 公司名称
    index: str         # 编号（可选，详情页从列表页继承时生成）
    ywlx1: str         # 一级栏目
    ywlx2: str         # 二级栏目
    ywlx3: str         # 三级栏目
    ywlx4: str         # 四级栏目
    url: str           # 叶子节点 URL


class PageState(TypedDict):
    """单个页面的处理状态。"""

    gsmc: str
    index: str
    url: str
    ywlx1: str
    ywlx2: str
    ywlx3: str
    ywlx4: str
    title: str
    page_type: str
    next_action: str
    html_content: str
    content_blocks: list[dict[str, Any]]
    cleaned_html: str
    riqi: str
    source: str
    author: str
    views: str
    extract_status: str
    source_note: str
    file_path: str
    error_msg: str
    retry_count: int


class AgentState(TypedDict):
    """全局任务状态。"""

    task_id: str
    user_input: str
    root_url: str
    company_name: str
    url_queue: list[str]
    processed_urls: list[str]
    current_url: str
    current_page: Annotated[PageState, merge_page_state]
    nav_nodes: list[NavNode]
    results: list[PageState]
    output_dir: str
    config: dict[str, Any]
    summary: dict[str, Any]
    retry_flag: bool


def build_initial_state(
    task_id: str,
    user_input: str,
    company_name: str = "",
    output_dir: str | None = None,
) -> AgentState:
    """构造 LangGraph 初始状态。

    供 CLI 入口与后台任务管理器统一使用，避免重复代码。
    """
    return {
        "task_id": task_id,
        "user_input": user_input,
        "root_url": "",
        "company_name": company_name,
        "url_queue": [],
        "processed_urls": [],
        "current_url": "",
        "current_page": {},
        "nav_nodes": [],
        "results": [],
        "output_dir": output_dir or str(settings.output_root_dir),
        "config": settings.to_dict(),
        "summary": {},
        "retry_flag": False,
    }
