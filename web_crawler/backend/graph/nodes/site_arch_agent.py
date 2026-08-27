"""站点架构 Agent 节点（方向 B）。

职责：
1. 分析 nav_nodes 数量与栏目结构；
2. 大站（nav_nodes > 阈值）时调 LLM 决策优先抓取哪些栏目；
3. 对 url_queue 按优先级排序，或裁剪到核心栏目；
4. 决策写入 state.summary.agent_decisions 供前端展示。

接入位置：discover_urls → site_arch_agent → fetch_page

设计要点：
- 小站（nav_nodes ≤ 阈值）直接放行，不触发 LLM；
- LLM 失败时回退到原逻辑（保持 url_queue 不变）；
- 仅排序/裁剪 url_queue，不修改 nav_nodes 本身。
"""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from config import settings
from graph.state import AgentDecision, AgentState, NavNode
from llm import llm_client
from logger import logger
from tools.prompt_loader import load_prompt


class SiteArchDecision(BaseModel):
    """站点架构 Agent 的 LLM 输出模型。"""

    action: str = Field(
        description="决策动作：deepen / stop / prioritize",
    )
    target_categories: list[str] = Field(
        default_factory=list,
        description="prioritize 时优先抓取的一级栏目名列表",
    )
    max_depth_override: int | None = Field(
        default=None,
        description="deepen 时覆盖配置的 max_depth（当前版本不再使用，保留字段）",
    )
    reason: str = Field(default="", description="决策理由")


def _build_decision_record(action: str, reason: str, source: str) -> AgentDecision:
    """构造决策记录。"""
    return AgentDecision(
        agent_name="site_arch",
        action=action,
        reason=reason,
        source=source,
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def _decide_with_rules(nav_nodes: list[NavNode]) -> SiteArchDecision:
    """规则 fallback：按 nav_nodes 数量决策。"""
    count = len(nav_nodes)
    if count <= settings.site_arch_nav_threshold:
        return SiteArchDecision(
            action="stop",
            reason=f"规则：nav_nodes={count} ≤ 阈值 {settings.site_arch_nav_threshold}，已覆盖核心内容",
        )
    # 大站：规则 fallback 下按 ywlx1 去重排序（核心栏目优先），而非直接 stop
    ywlx1_set = {node.get("ywlx1", "") for node in nav_nodes if node.get("ywlx1")}
    # 将含"关于"/"公司"/"联系"的栏目排到前面
    priority_keywords = ("关于", "公司", "联系", "简介", "概况")
    target_cats = [cat for cat in ywlx1_set if any(kw in cat for kw in priority_keywords)]
    if target_cats:
        return SiteArchDecision(
            action="prioritize",
            target_categories=target_cats,
            reason=f"规则：nav_nodes={count}，一级栏目 {len(ywlx1_set)} 个，优先抓取核心栏目",
        )
    return SiteArchDecision(
        action="stop",
        reason=f"规则：nav_nodes={count}，一级栏目 {len(ywlx1_set)} 个，保持原序",
    )


def _decide_with_llm(nav_nodes: list[NavNode], domain: str) -> SiteArchDecision:
    """使用 LLM 决策站点架构。"""
    # 截取前 30 个节点传入 Prompt，避免 token 超限
    sample_nodes = nav_nodes[:30]
    template = load_prompt("agent_site_arch.jinja2")
    prompt = template.render(
        domain=domain,
        # 与 discover_urls.DEFAULT_MAX_DEPTH 保持一致（T2b：1 → 2）
        current_max_depth=settings.get("limits.max_depth", 2) or 2,
        nav_count=len(nav_nodes),
        nav_nodes=sample_nodes,
    )

    output = llm_client.invoke_json(
        system_prompt="你是一位专业的网站架构分析师，负责决策企业官网的抓取策略。",
        user_prompt=prompt,
        output_model=SiteArchDecision,
    )
    return output


def _apply_prioritize(
    nav_nodes: list[NavNode],
    url_queue: list[str],
    target_categories: list[str],
) -> list[str]:
    """按优先栏目对 url_queue 重排序（优先栏目在前，其余在后）。

    不裁剪 URL，仅调整顺序，避免漏抓。
    """
    if not target_categories:
        return url_queue

    target_set = {cat.lower() for cat in target_categories}
    # 建立 url → ywlx1 的映射
    url_to_ywlx1 = {
        node["url"]: (node.get("ywlx1", "") or "").lower() for node in nav_nodes
    }

    priority_urls: list[str] = []
    other_urls: list[str] = []
    for url in url_queue:
        ywlx1 = url_to_ywlx1.get(url, "")
        if any(cat in ywlx1 for cat in target_set):
            priority_urls.append(url)
        else:
            other_urls.append(url)

    return priority_urls + other_urls


def site_arch_agent_node(state: AgentState) -> dict:
    """LangGraph Node：站点架构 Agent。

    输入：state.nav_nodes, state.url_queue
    输出：state.url_queue（可能重排序）, state.agent_decisions（追加决策记录）
    """
    # 总开关关闭时直接放行
    if not settings.agents_enabled or not settings.site_arch_agent_enabled:
        return {}

    nav_nodes = state.get("nav_nodes", [])
    url_queue = state.get("url_queue", [])
    if not nav_nodes or not url_queue:
        return {}

    # 小站不触发 LLM
    nav_count = len(nav_nodes)
    threshold = settings.site_arch_nav_threshold
    if nav_count <= threshold:
        logger.info("站点架构 Agent：nav_nodes={} ≤ {}，放行不介入", nav_count, threshold)
        return {}

    logger.info("站点架构 Agent 介入：nav_nodes={}", nav_count)

    # LLM 调用上限保护
    llm_count = state.get("llm_call_count", 0)
    llm_was_called = False  # 是否实际成功调用了 LLM（规则 fallback 不消耗配额）
    if llm_count >= settings.agents_max_llm_calls_per_page:
        logger.warning("站点架构 Agent：LLM 调用达上限 {}，回退规则", llm_count)
        decision = _decide_with_rules(nav_nodes)
    elif not settings.llm_api_key:
        decision = _decide_with_rules(nav_nodes)
    else:
        try:
            domain = state.get("root_url", "")
            decision = _decide_with_llm(nav_nodes, domain)
            llm_was_called = True
            logger.info("站点架构 Agent 决策: {} - {}", decision.action, decision.reason)
        except Exception as e:
            logger.warning("站点架构 Agent LLM 失败，回退规则: {}", e)
            decision = _decide_with_rules(nav_nodes)

    # 应用决策
    new_url_queue = url_queue
    if decision.action == "prioritize" and decision.target_categories:
        new_url_queue = _apply_prioritize(nav_nodes, url_queue, decision.target_categories)
        logger.info(
            "站点架构 Agent：按优先栏目 {} 重排序 url_queue（{} → {}）",
            decision.target_categories,
            len(url_queue),
            len(new_url_queue),
        )

    # 追加决策记录
    decision_source = "llm_json" if llm_was_called else "rule_fallback"
    decision_record = _build_decision_record(decision.action, decision.reason, decision_source)
    agent_decisions = list(state.get("agent_decisions", []))
    agent_decisions.append(decision_record)

    return {
        "url_queue": new_url_queue,
        "agent_decisions": agent_decisions,
        "llm_call_count": llm_count + (1 if llm_was_called else 0),
    }
