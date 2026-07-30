"""URL 全量发现节点。

实现执行规范中的 6 步流程：
1. 录入企业官网根域名总网址；
2. 识别面包屑导航，明确网站层级结构；
3. 提取官网所有一级、二级导航栏对应 URL；
4. 遍历已提取 URL，逐个抓取完整 HTML 源码；
5. 从抓取的 HTML 中二次提取所有嵌套 URL；
6. 全局去重，以 JSON 数组格式输出有效 URL 列表。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from jinja2 import Template
from pydantic import BaseModel, Field

from config import settings
from graph.state import AgentState, NavNode
from llm import llm_client
from logger import logger
from tools.fetcher import fetch_page
from tools.html_cleaner import preprocess_html
from tools.url_utils import (
    clean_url_list,
    dedup_urls,
    get_domain,
    get_root_url,
    is_same_domain,
    is_valid_url,
    normalize_url,
    should_skip_url,
    to_absolute_url,
)


PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "nav_identify.jinja2"

# 常量定义
MAX_NAV_DEPTH = 4
DEFAULT_MAX_DEPTH = 1
MIN_TEXT_LENGTH = 5


class NavNodeOutput(BaseModel):
    """LLM 输出的单个导航节点模型。"""

    gsmc: str = Field(default="", description="公司名称")
    ywlx1: str = Field(default="", description="一级栏目")
    ywlx2: str = Field(default="无", description="二级栏目")
    ywlx3: str = Field(default="无", description="三级栏目")
    ywlx4: str = Field(default="无", description="四级栏目")
    url: str = Field(default="", description="叶子节点 URL")


class NavNodeListOutput(BaseModel):
    """LLM 输出的导航节点列表包装。"""

    nodes: list[NavNodeOutput] = Field(default_factory=list, description="导航叶子节点数组")


def _build_link_texts(soup: BeautifulSoup) -> dict[str, str]:
    """从 soup 中提取每个 href 对应的链接文本。"""
    result: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = a.get_text(strip=True)
        if href not in result and text:
            result[href] = text
    return result


def _extract_all_links(html: str, base_url: str) -> list[str]:
    """从 HTML 中提取所有同一域名的有效链接。"""
    soup = BeautifulSoup(html, "lxml")
    link_texts = _build_link_texts(soup)
    raw_links = [a["href"] for a in soup.find_all("a", href=True)]
    return clean_url_list(raw_links, base_url, link_texts)


def _identify_nav_nodes_with_llm(root_url: str, html_content: str) -> list[NavNode]:
    """使用 LLM 识别导航叶子节点。"""
    try:
        with open(PROMPT_PATH, "r", encoding="utf-8") as f:
            template = Template(f.read())
    except OSError as e:
        logger.error("读取 Prompt 文件失败: {} - {}", PROMPT_PATH, e)
        raise

    prompt = template.render(root_url=root_url, html_content=html_content)
    output = llm_client.invoke_json(
        system_prompt="你是一个企业官网导航结构分析助手。",
        user_prompt=prompt,
        output_model=NavNodeListOutput,
    )

    result: list[NavNode] = []
    for node in output.nodes:
        url = normalize_url(node.url)
        if not is_valid_url(url):
            continue
        # URL 必须属于同一域名
        if not is_same_domain(url, root_url):
            continue
        result.append(
            NavNode(
                gsmc=node.gsmc or "",
                index="",
                ywlx1=node.ywlx1 or "",
                ywlx2=node.ywlx2 or "无",
                ywlx3=node.ywlx3 or "无",
                ywlx4=node.ywlx4 or "无",
                url=url,
            )
        )
    return result


def _identify_nav_nodes_with_rules(root_url: str, html_content: str) -> list[NavNode]:
    """规则 fallback：用 BeautifulSoup 提取导航链接并分级。

    当 LLM 不可用时使用。简单按 URL 路径深度分级：
    - path 为空或为 /：首页，跳过；
    - path 一层：ywlx1；
    - path 两层：ywlx1/ywlx2；
    依此类推。
    """
    soup = BeautifulSoup(html_content, "lxml")
    link_texts = _build_link_texts(soup)
    raw_links = [a["href"] for a in soup.find_all("a", href=True)]
    cleaned = clean_url_list(raw_links, root_url, link_texts)

    root_domain = get_domain(root_url)
    root_path = urlparse(root_url).path.rstrip("/")

    nodes: list[NavNode] = []
    for url in cleaned:
        parsed = urlparse(url)
        if parsed.netloc.lower() != root_domain:
            continue

        path = parsed.path.rstrip("/")
        if not path or path == root_path:
            continue

        # 按 "/" 分段，去掉空段
        segments = [seg for seg in path.split("/") if seg]
        if not segments:
            continue

        # 限制最多 MAX_NAV_DEPTH 级
        ywlx1 = segments[0] if len(segments) >= 1 else ""
        ywlx2 = segments[1] if len(segments) >= 2 else "无"
        ywlx3 = segments[2] if len(segments) >= 3 else "无"
        ywlx4 = segments[3] if len(segments) >= MAX_NAV_DEPTH else "无"

        # 链接文本 key 是相对 href，需按绝对 URL 反查
        text = ""
        for raw_href, t in link_texts.items():
            if to_absolute_url(root_url, raw_href) == url:
                text = t
                break
        display = text or segments[-1]

        # 用链接文本或 path 最后一段作为最深层栏目名
        if len(segments) == 1:
            ywlx1 = display
        elif len(segments) == 2:
            ywlx2 = display
        elif len(segments) == 3:
            ywlx3 = display
        elif len(segments) >= 4:
            ywlx4 = display

        nodes.append(
            NavNode(
                gsmc="",
                index="",
                ywlx1=ywlx1,
                ywlx2=ywlx2,
                ywlx3=ywlx3,
                ywlx4=ywlx4,
                url=url,
            )
        )

    return nodes


def _extract_nested_links(
    nav_nodes: list[NavNode],
    root_url: str,
    max_depth: int | None = None,
) -> list[NavNode]:
    """二次提取嵌套 URL。

    对每个叶子节点 URL 抓取页面，提取其中的同域链接，补充到列表中。
    默认只深入一层，避免指数爆炸。
    """
    if max_depth is None:
        max_depth = settings.get("limits.max_depth", DEFAULT_MAX_DEPTH) or DEFAULT_MAX_DEPTH

    if max_depth <= 0:
        return nav_nodes

    all_nodes = list(nav_nodes)
    existing_urls = {node["url"] for node in all_nodes}
    root_domain = get_domain(root_url)

    for node in nav_nodes:
        url = node["url"]
        if not is_valid_url(url):
            continue

        logger.info("二次提取嵌套 URL: {}", url)
        result = fetch_page(url)
        if result.status != "success":
            continue

        links = _extract_all_links(result.html, url)
        for link in links:
            if link in existing_urls:
                continue

            # 仅补充同域名链接
            if not is_same_domain(link, root_url):
                continue

            parsed_link = urlparse(link)
            if not parsed_link.path or parsed_link.path.rstrip("/") == "":
                continue

            # 按路径为新 URL 重新分级
            path = parsed_link.path.rstrip("/")
            segments = [seg for seg in path.split("/") if seg]
            if not segments:
                continue

            ywlx1 = segments[0] if len(segments) >= 1 else node["ywlx1"]
            ywlx2 = segments[1] if len(segments) >= 2 else "无"
            ywlx3 = segments[2] if len(segments) >= 3 else "无"
            ywlx4 = segments[3] if len(segments) >= MAX_NAV_DEPTH else "无"

            existing_urls.add(link)
            all_nodes.append(
                NavNode(
                    gsmc=node["gsmc"],
                    index="",
                    ywlx1=ywlx1,
                    ywlx2=ywlx2,
                    ywlx3=ywlx3,
                    ywlx4=ywlx4,
                    url=link,
                )
            )

    return all_nodes


def discover_urls_node(state: AgentState) -> dict:
    """LangGraph Node：URL 全量发现。

    输入：state.root_url
    输出：state.nav_nodes, state.url_queue
    """
    root_url = state.get("root_url", "")
    if not root_url:
        logger.error("root_url 为空，无法发现 URL")
        return {"nav_nodes": [], "url_queue": []}

    logger.info("开始 URL 全量发现，根 URL: {}", root_url)

    # 第 1 步：抓取首页
    fetch_result = fetch_page(root_url)
    if fetch_result.status != "success":
        logger.error("首页抓取失败: {} - {}", root_url, fetch_result.error)
        return {"nav_nodes": [], "url_queue": []}

    # 第 2 步：预处理 HTML（LLM 使用，减少噪音和 Token）
    cleaned_html = preprocess_html(fetch_result.html, root_url, keep_links=True)
    # 规则 fallback 基于原始 HTML，避免 preprocess_html 删除 <nav> 后丢失主导航链接
    raw_html = fetch_result.html

    # 第 3 步：识别导航叶子节点
    company_name = ""
    if settings.llm_api_key:
        try:
            nav_nodes = _identify_nav_nodes_with_llm(root_url, cleaned_html)
            logger.info("LLM 识别到 {} 个导航叶子节点", len(nav_nodes))
        except Exception as e:
            logger.warning("LLM 导航识别失败，使用规则 fallback: {}", e)
            nav_nodes = _identify_nav_nodes_with_rules(root_url, raw_html)
    else:
        logger.info("未配置 LLM API key，使用规则提取导航节点")
        nav_nodes = _identify_nav_nodes_with_rules(root_url, raw_html)

    if not nav_nodes:
        logger.warning("未识别到任何导航叶子节点，仅保留根 URL")
        # 从页面 title 推断公司名称作为默认值
        gsmc_fallback = ""
        try:
            soup_title = BeautifulSoup(fetch_result.html, "lxml").find("title")
            if soup_title:
                gsmc_fallback = soup_title.get_text(strip=True)
        except Exception:
            pass
        nav_nodes = [
            NavNode(gsmc=gsmc_fallback, index="", ywlx1="首页", ywlx2="无", ywlx3="无", ywlx4="无", url=root_url)
        ]
    else:
        # 提取公司名称（取第一个非空）
        for node in nav_nodes:
            if node.get("gsmc"):
                company_name = node["gsmc"]
                break

    # 第 4~5 步：二次提取嵌套 URL
    nav_nodes = _extract_nested_links(nav_nodes, root_url)

    # 第 6 步：全局去重
    seen = set()
    unique_nodes: list[NavNode] = []
    for node in nav_nodes:
        url = normalize_url(node["url"])
        if url and url not in seen:
            seen.add(url)
            node["url"] = url
            # 补充公司名称
            if not node.get("gsmc"):
                node["gsmc"] = company_name
            unique_nodes.append(node)

    url_queue = [node["url"] for node in unique_nodes]

    logger.info("URL 全量发现完成，共 {} 个有效 URL", len(url_queue))
    return {
        "nav_nodes": unique_nodes,
        "url_queue": url_queue,
        "company_name": company_name,
    }
