"""反爬专家 Agent 节点（方向 B）。

职责：
1. 在 fetch_page 抓取失败（三级降级 + 两层 JS 重试均失败）后介入；
2. 分析失败原因（HTTP 状态码、错误信息、HTML 片段）；
3. 通过 tool calling 让 LLM 自主选择抓取策略（重试 / 切换渲染 / 放弃）；
4. 按工具调用执行重试，成功则更新 current_page，失败则放弃进入下一个 URL。

接入位置：fetch_page → (失败) → anti_crawl_agent → (成功) check_wechat / (放弃) fetch_page

设计要点（受控降级的三级决策链）：
- 仅在 fetch_page 失败时介入（通过条件边路由）；
- ① 主路径：LLM 通过 tool calling 自主调用 retry_with_headers / switch_rendering_strategy / give_up；
- ② 降级一：tool calling 不可用时回退到结构化输出（invoke_json），向后兼容；
- ③ 降级二：LLM 完全不可用时回退到规则决策（_decide_with_rules），保证流水线始终可完成；
- 决策写入 state.agent_decisions，source 字段标记 llm_tool_call / llm_json / rule_fallback 供前端展示；
- 受 agents.max_llm_calls_per_page 全局上限保护。
"""

from __future__ import annotations

import contextvars
from datetime import datetime, timezone

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from config import settings
from graph.state import AgentDecision, AgentState
from llm import llm_client
from logger import logger
from tools.fetcher import fetch_page as fetch_page_tool
from tools.prompt_loader import load_prompt


class FetchStrategyDecision(BaseModel):
    """反爬专家 Agent 的 LLM 输出模型（结构化输出降级路径使用）。"""

    strategy: str = Field(
        description="抓取策略：playwright / playwright_with_headers / trafilatura / give_up",
    )
    custom_headers: dict[str, str] | None = Field(
        default=None,
        description="playwright_with_headers 时提供的自定义请求头",
    )
    reason: str = Field(default="", description="决策理由")


# 工具函数共享的上下文：当前 URL、抓取结果（成功时含 html/method）。
# LangChain @tool 不捕获闭包，故用 ContextVar 传递本次调用的状态。
# 用 contextvars 而非模块级 dict：TaskManager 线程池并发跑多个抓取任务时，
# executor.submit 会为每个任务复制上下文副本，同任务内写读共享、跨任务隔离，
# 避免并发任务互相覆盖 url/result（修复跨任务污染 bug）。
_tool_ctx_var: contextvars.ContextVar[dict] = contextvars.ContextVar("anti_crawl_tool_ctx")


def _get_ctx() -> dict:
    """获取当前任务上下文（懒初始化）。"""
    ctx = _tool_ctx_var.get(None)
    if ctx is None:
        ctx = {"url": "", "result": None, "give_up_reason": ""}
        _tool_ctx_var.set(ctx)
    return ctx


@tool
def retry_with_headers(headers: dict[str, str]) -> str:
    """加自定义请求头后重新抓取当前页面（适用于 403/401 被 UA/Referer 拦截的场景）。"""
    url = _get_ctx()["url"]
    result = _fetch_with_headers(url, headers)
    if result.status == "success":
        _get_ctx()["result"] = (True, result.html, result.method)
        return f"SUCCESS:{result.method}"
    _get_ctx()["result"] = (False, "", result.method)
    return f"FAILED:{result.method}"


@tool
def switch_rendering_strategy(strategy: str) -> str:
    """切换渲染策略重新抓取当前页面。strategy 取 playwright（JS 渲染）或 trafilatura（正文提取）。"""
    url = _get_ctx()["url"]
    use_js = strategy == "playwright"
    result = fetch_page_tool(url, use_js=use_js)
    if result.status == "success":
        _get_ctx()["result"] = (True, result.html, result.method)
        return f"SUCCESS:{result.method}"
    _get_ctx()["result"] = (False, "", result.method)
    return f"FAILED:{result.method}"


@tool
def give_up(reason: str) -> str:
    """放弃当前页面，标记为处理失败，进入下一个 URL。"""
    ctx = _get_ctx()
    ctx["give_up_reason"] = reason
    ctx["result"] = (False, "", "give_up")
    return "GIVE_UP"


_ANTI_CRAWL_TOOLS = [retry_with_headers, switch_rendering_strategy, give_up]
_ANTI_CRAWL_TOOLS_BY_NAME = {t.name: t for t in _ANTI_CRAWL_TOOLS}


def _build_decision_record(action: str, reason: str, source: str) -> AgentDecision:
    """构造决策记录。"""
    return AgentDecision(
        agent_name="anti_crawl",
        action=action,
        reason=reason,
        source=source,
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def _decide_with_rules(error: str, tried_strategies: list[str]) -> FetchStrategyDecision:
    """规则 fallback：按错误特征决策。"""
    error_lower = error.lower()
    # 403/401：尝试加 Header
    if "403" in error_lower or "401" in error_lower:
        return FetchStrategyDecision(
            strategy="playwright_with_headers",
            custom_headers={
                "Referer": "",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            },
            reason="规则：检测到 403/401，尝试加 Referer + 浏览器 UA",
        )
    # 404：放弃
    if "404" in error_lower:
        return FetchStrategyDecision(
            strategy="give_up",
            reason="规则：检测到 404，页面不存在",
        )
    # 已尝试过多种策略：放弃
    if len(tried_strategies) >= 3:
        return FetchStrategyDecision(
            strategy="give_up",
            reason=f"规则：已尝试 {len(tried_strategies)} 种策略均失败，放弃",
        )
    # 默认：放弃
    return FetchStrategyDecision(
        strategy="give_up",
        reason=f"规则：未知错误，放弃 - {error[:100]}",
    )


def _decide_with_llm(
    url: str,
    last_method: str,
    error: str,
    tried_strategies: list[str],
    html_snippet: str,
) -> FetchStrategyDecision:
    """降级一：使用 LLM 结构化输出决策抓取策略。"""
    template = load_prompt("agent_anti_crawl.jinja2")
    prompt = template.render(
        url=url,
        last_method=last_method,
        error=error,
        tried_strategies=tried_strategies,
        html_snippet=html_snippet[:2000],
    )

    output = llm_client.invoke_json(
        system_prompt="你是一位专业的反爬虫策略专家，负责决策抓取失败后的下一步策略。",
        user_prompt=prompt,
        output_model=FetchStrategyDecision,
    )
    return output


def _decide_with_llm_tools(
    url: str,
    last_method: str,
    error: str,
    tried_strategies: list[str],
    html_snippet: str,
) -> FetchStrategyDecision | None:
    """主路径：通过 tool calling 让 LLM 自主调用工具并执行。

    返回规范化后的 FetchStrategyDecision；LLM 未调用任何工具或返回空列表时返回 None，
        由调用方继续降级到结构化输出 / 规则兜底。
    工具调用会在本函数内真实执行抓取，成功结果写入当前任务上下文的 result。
    """
    template = load_prompt("agent_anti_crawl.jinja2")
    prompt = template.render(
        url=url,
        last_method=last_method,
        error=error,
        tried_strategies=tried_strategies,
        html_snippet=html_snippet[:2000],
    )

    ctx = _get_ctx()
    ctx["url"] = url
    ctx["result"] = None
    ctx["give_up_reason"] = ""

    tool_calls = llm_client.invoke_tools(
        system_prompt="你是一位专业的反爬虫策略专家，请通过调用工具来决策抓取失败后的下一步策略。",
        user_prompt=prompt,
        tools=_ANTI_CRAWL_TOOLS,
    )
    if not tool_calls:
        return None

    call = tool_calls[0]
    name = call["name"]
    args = call.get("args", {})

    tool_fn = _ANTI_CRAWL_TOOLS_BY_NAME.get(name)
    if tool_fn is None:
        logger.warning("反爬专家 Agent：LLM 调用了未注册工具 {}", name)
        return None
    tool_fn.invoke(args)

    if name == "give_up":
        reason = _get_ctx().get("give_up_reason") or "LLM 决定放弃"
        return FetchStrategyDecision(strategy="give_up", reason=reason)

    if name == "switch_rendering_strategy":
        strategy = args.get("strategy", "playwright")
        if strategy not in ("playwright", "trafilatura"):
            strategy = "playwright"
        return FetchStrategyDecision(
            strategy=strategy,
            reason=f"LLM 切换渲染策略: {strategy}",
        )

    if name == "retry_with_headers":
        return FetchStrategyDecision(
            strategy="playwright_with_headers",
            custom_headers=args.get("headers") or {},
            reason="LLM 选择加自定义请求头重试",
        )

    return None


def _execute_strategy(
    url: str,
    decision: FetchStrategyDecision,
) -> tuple[bool, str, str]:
    """按决策执行抓取，返回 (是否成功, html, method)。供结构化输出 / 规则路径使用。"""
    if decision.strategy == "give_up":
        return False, "", "give_up"

    if decision.strategy == "trafilatura":
        # 直接用 fetcher 的 use_js=False 走三级降级（含 trafilatura 兜底）
        result = fetch_page_tool(url, use_js=False)
        if result.status == "success":
            return True, result.html, result.method
        return False, "", result.method

    if decision.strategy in ("playwright", "playwright_with_headers"):
        custom_headers = decision.custom_headers
        result = fetch_page_tool(url, use_js=True) if not custom_headers else _fetch_with_headers(url, custom_headers)
        if result.status == "success":
            return True, result.html, result.method
        return False, "", result.method

    return False, "", "unknown_strategy"


def _fetch_with_headers(url: str, custom_headers: dict[str, str]):
    """使用自定义 Header 调用 fetcher（绕过便捷函数的限制）。"""
    from tools.fetcher import fetcher
    # Referer 需要从 URL 推导根域名
    if "Referer" in custom_headers and not custom_headers["Referer"]:
        from urllib.parse import urlparse
        parsed = urlparse(url)
        custom_headers["Referer"] = f"{parsed.scheme}://{parsed.netloc}/"
    return fetcher.fetch(url, use_js=True, retry=1, custom_headers=custom_headers)


def anti_crawl_agent_node(state: AgentState) -> dict:
    """LangGraph Node：反爬专家 Agent。

    输入：state.current_page（含 fetch_failed / error_msg / fetch_method）
    输出：state.current_page（更新 html_content 或标记放弃）, state.agent_decisions
    """
    # 总开关关闭时不介入（由条件边保证，此处兜底）
    if not settings.agents_enabled or not settings.anti_crawl_agent_enabled:
        return {}

    current_page = state.get("current_page", {})
    url = current_page.get("url", "") or state.get("current_url", "")
    if not url:
        return {}

    error = current_page.get("error_msg", "") or current_page.get("fetch_error", "")
    last_method = current_page.get("fetch_method", "unknown")
    html_snippet = current_page.get("html_content", "")[:2000]

    # 已尝试的策略列表：从 current_page 累积读取（P2-3：替代硬编码）
    # fetch_page 失败时初始化为 [fetch_method]，本节点每次重试后追加新方法
    tried_strategies = list(current_page.get("tried_strategies", []))
    if not tried_strategies and last_method and last_method != "unknown":
        tried_strategies = [last_method]
    retry_count = current_page.get("retry_count", 0)

    logger.info("反爬专家 Agent 介入: {} (上次方法: {}, 重试: {})", url, last_method, retry_count)

    # LLM 调用上限保护
    llm_count = state.get("llm_call_count", 0)
    max_retries = settings.anti_crawl_max_retries

    decision: FetchStrategyDecision | None = None
    decision_source = "rule_fallback"
    llm_calls_used = 0

    # 超过重试上限：直接放弃
    if retry_count >= max_retries:
        logger.warning("反爬专家 Agent：重试次数 {} ≥ 上限 {}，放弃", retry_count, max_retries)
        decision = FetchStrategyDecision(
            strategy="give_up",
            reason=f"重试次数 {retry_count} 达上限 {max_retries}，放弃",
        )
    elif llm_count >= settings.agents_max_llm_calls_per_page:
        logger.warning("反爬专家 Agent：LLM 调用达全局上限 {}，回退规则", llm_count)
        decision = _decide_with_rules(error, tried_strategies)
    elif not settings.llm_api_key:
        decision = _decide_with_rules(error, tried_strategies)
    else:
        # ① 主路径：tool calling
        try:
            tool_decision = _decide_with_llm_tools(url, last_method, error, tried_strategies, html_snippet)
            llm_calls_used += 1
            if tool_decision is not None:
                decision = tool_decision
                decision_source = "llm_tool_call"
                logger.info("反爬专家 Agent tool calling 决策: {} - {}", decision.strategy, decision.reason)
        except Exception as e:
            logger.warning("反爬专家 Agent tool calling 失败: {}", e)

        # ② 降级一：结构化输出
        if decision is None:
            try:
                decision = _decide_with_llm(url, last_method, error, tried_strategies, html_snippet)
                llm_calls_used += 1
                decision_source = "llm_json"
                logger.info("反爬专家 Agent 结构化输出决策: {} - {}", decision.strategy, decision.reason)
            except Exception as e:
                logger.warning("反爬专家 Agent LLM 结构化输出失败，回退规则: {}", e)

        # ③ 降级二：规则兜底
        if decision is None:
            decision = _decide_with_rules(error, tried_strategies)
            decision_source = "rule_fallback"
            logger.info("反爬专家 Agent 规则兜底决策: {} - {}", decision.strategy, decision.reason)

    # 执行决策（tool calling 路径已在 _decide_with_llm_tools 内真实抓取，直接读结果）
    if decision_source == "llm_tool_call":
        result = _get_ctx().get("result")
        success, html, method = result if result else (False, "", decision.strategy)
    else:
        success, html, method = _execute_strategy(url, decision)

    # 追加决策记录
    decision_record = _build_decision_record(decision.strategy, decision.reason, decision_source)
    agent_decisions = list(state.get("agent_decisions", []))
    agent_decisions.append(decision_record)

    # 累积本次尝试的方法到 tried_strategies（去重，P2-3）
    if method and method not in tried_strategies:
        tried_strategies.append(method)

    if success:
        logger.info("反爬专家 Agent 重试成功: {} (方法: {})", url, method)
        # 更新 current_page，清除失败标记
        updated_page = dict(current_page)
        updated_page["html_content"] = html
        updated_page["fetch_failed"] = False
        updated_page["fetch_method"] = method
        updated_page["error_msg"] = ""
        updated_page["retry_count"] = retry_count + 1
        updated_page["tried_strategies"] = tried_strategies
        return {
            "current_page": updated_page,
            "agent_decisions": agent_decisions,
            "llm_call_count": llm_count + llm_calls_used,
        }

    # 放弃：标记为已处理，进入下一个 URL
    logger.warning("反爬专家 Agent 放弃: {} (策略: {})", url, decision.strategy)
    from models.db import db
    db.add_or_update_page(
        url=url,
        task_id=state.get("task_id", ""),
        status="failed",
        error_msg=f"反爬专家放弃: {decision.reason}",
    )

    # 标记为已处理，清空 current_url 让 fetch_router 走 summary/下一个
    processed_urls = set(state.get("processed_urls", []))
    processed_urls.add(url)

    updated_page = dict(current_page)
    updated_page["fetch_failed"] = False  # 清除标记，避免重复介入
    updated_page["html_content"] = ""
    updated_page["retry_count"] = retry_count + 1
    updated_page["tried_strategies"] = tried_strategies

    return {
        "current_url": "",
        "current_page": updated_page,
        "processed_urls": list(processed_urls),
        "agent_decisions": agent_decisions,
        "llm_call_count": llm_count + llm_calls_used,
    }
