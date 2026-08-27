"""LangGraph State 定义。

包含：
- AgentState：整个抓取任务的全局状态
- PageState：单个页面的处理状态
- NavNode：导航叶子节点
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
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
    # 反爬专家 Agent 相关字段（fetch_page 写入，anti_crawl_agent 读取）
    fetch_failed: bool       # 抓取是否失败（反爬 Agent 介入标记）
    fetch_method: str        # 实际抓取方法（httpx/playwright/fetchMarkdown/failed）
    tried_strategies: list[str]  # 该 URL 已尝试的抓取策略（累积，供反爬 Agent 决策）


class AgentDecision(TypedDict):
    """单个智能体的决策记录（追加到 agent_decisions 日志）。"""

    agent_name: str        # "site_arch" | "fetch" | "quality"
    action: str            # 决策动作（如 deepen / playwright / accept / retry_extract）
    reason: str            # 决策理由
    source: str            # 决策来源：llm_tool_call（LLM 工具调用）| llm_json（结构化输出）| rule_fallback（规则兜底）
    timestamp: str         # ISO 格式时间戳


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
    page_types: list[dict[str, str]]   # classify_page 节点逐条追加 {"url","page_type"}
    export_path: str                   # export_json 节点写入的汇总 JSON 路径
    # 多智能体相关字段（方向 B 新增）
    agent_decisions: list[AgentDecision]  # Agent 决策日志（追加式，供前端展示与调试）
    fetch_strategy: dict[str, Any]        # 当前页面的抓取策略（反爬 Agent 输出）
    quality_status: str                   # 当前页面的质量状态（内容质量 Agent 输出）
    llm_call_count: int                   # 当前页面 LLM 调用计数（用于全局上限保护）
    # 断点续爬相关
    force_refresh: bool                   # 强制重抓：忽略 DB 已 done/skipped 记录
    db_skipped_count: int                 # 因 DB 历史记录跳过的 URL 数（summary 展示用）
    # 任务元信息（T1：公司归档目录时间戳来源，任务创建时固化）
    task_created_at: str                  # yyyyMMdd_HHmmss，目录名用


def _safe_path_part(s: str) -> str:
    """过滤路径片段中的非法字符和路径穿越关键字。"""
    if not s:
        return "unknown"
    s = re.sub(r'[\\/:*?"<>| ]', "_", s)
    s = s.replace("..", "_")
    s = s.strip(" .")
    return s or "unknown"


def build_initial_state(
    task_id: str,
    user_input: str,
    company_name: str = "",
    output_dir: str | None = None,
    force_refresh: bool = False,
) -> AgentState:
    """构造 LangGraph 初始状态。

    供 CLI 入口与后台任务管理器统一使用，避免重复代码。

    output_dir 默认构造为 output_root_dir/{company_name}，实现按公司聚合输出目录。
    若调用方显式传入 output_dir，则尊重显式值。
    force_refresh=True 时 fetch_page 节点忽略数据库 done/skipped 断点记录，全量重抓。
    """
    # 默认公司名兜底
    if not company_name:
        company_name = "unknown_company"

    # 默认输出目录：output_root_dir / 公司名
    if output_dir is None:
        output_dir = str(Path(settings.output_root_dir) / _safe_path_part(company_name))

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
        "output_dir": output_dir,
        "config": settings.to_dict(),
        "summary": {},
        "page_types": [],
        "export_path": "",
        # 多智能体字段初始化（方向 B 新增）
        "agent_decisions": [],
        "fetch_strategy": {},
        "quality_status": "",
        "llm_call_count": 0,
        # 断点续爬
        "force_refresh": force_refresh,
        "db_skipped_count": 0,
        # 任务元信息：创建时间固化（T1 公司归档目录时间戳，同任务内稳定；本地时间）
        "task_created_at": datetime.now().astimezone().strftime("%Y%m%d_%H%M%S"),
    }
