"""内容质量 Agent 节点（方向 B）。

职责：
1. 在 validate_html 检测到错误后介入；
2. 评估错误严重程度（缺失比例 / 顺序错乱 / 结构问题）；
3. 调 LLM 决策处理动作（accept / retry_extract / mark_degraded / manual_review）；
4. retry_extract 时路由回 extract_content 重新提取（受 max_retry_extract 上限保护）。

接入位置：validate_html → content_quality_agent → (retry_extract) extract_content / (其他) fetch_page

设计要点：
- 无错误时不触发（由条件边保证）；
- retry_extract 回边与 v1.1 移除的"无效重试"区别：
  v1.1 移除的是 prepare_retry → clean_content → generate_html 路径（不含 extract_content，结果与首次一致）；
  本节点 retry_extract 直接回到 extract_content，会重新调用 LLM 提取，结果可能不同；
- 通过 current_page.retry_count 防死循环，上限 max_retry_extract（默认 1）。
"""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from config import settings
from graph.state import AgentDecision, AgentState
from llm import llm_client
from logger import logger
from tools.prompt_loader import load_prompt


class QualityDecision(BaseModel):
    """内容质量 Agent 的 LLM 输出模型。"""

    action: str = Field(
        description="处理动作：accept / retry_extract / mark_degraded / manual_review",
    )
    target_blocks: list[str] | None = Field(
        default=None,
        description="retry_extract 时建议重试的内容块类型",
    )
    degraded_reason: str | None = Field(
        default=None,
        description="mark_degraded 时的降级原因",
    )
    reason: str = Field(default="", description="决策理由")


def _build_decision_record(action: str, reason: str, source: str) -> AgentDecision:
    """构造决策记录。"""
    return AgentDecision(
        agent_name="quality",
        action=action,
        reason=reason,
        source=source,
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def _calc_missing_ratio(errors: list[dict], category: str) -> float:
    """从验证错误中估算指定类别的缺失比例（0.0-1.0）。"""
    if not errors:
        return 0.0
    cat_errors = [e for e in errors if category in e.get("rule", "")]
    # 按错误数量估算：每个错误约代表 10% 缺失，上限 1.0
    return min(len(cat_errors) * 0.1, 1.0)


def _estimate_severity(errors: list[dict]) -> tuple[str, int]:
    """估算错误严重程度，返回 (级别, 错误数)。

    级别：
    - minor: 轻微（仅 1-2 个一致性错误，无顺序错误）
    - moderate: 中度（3-5 个错误，或有顺序错误）
    - severe: 严重（>5 个错误，或有结构错误）
    """
    error_count = len(errors)
    has_order_error = any("order" in e.get("rule", "") for e in errors)
    has_struct_error = any(
        e.get("rule") in ("url_comment", "modules", "absolute_path") for e in errors
    )

    if has_struct_error or error_count > 5:
        return "severe", error_count
    if has_order_error or error_count >= 3:
        return "moderate", error_count
    return "minor", error_count


def _decide_with_rules(errors: list[dict], retry_count: int) -> QualityDecision:
    """规则 fallback：按错误数量与类型决策。"""
    severity, count = _estimate_severity(errors)
    max_retry = settings.content_quality_max_retry_extract

    if severity == "minor":
        return QualityDecision(
            action="accept",
            reason=f"规则：错误数 {count}，轻微缺失，接受",
        )
    if severity == "moderate":
        # 中度缺失：若还能重试则重试，否则降级
        if retry_count < max_retry:
            return QualityDecision(
                action="retry_extract",
                target_blocks=["paragraph", "image"],
                reason=f"规则：错误数 {count}，中度缺失，重试提取（retry_count={retry_count}）",
            )
        return QualityDecision(
            action="mark_degraded",
            degraded_reason=f"中度缺失，已重试 {retry_count} 次仍不通过",
            reason=f"规则：错误数 {count}，已达重试上限 {max_retry}，降级标注",
        )
    # severe
    return QualityDecision(
        action="manual_review",
        reason=f"规则：错误数 {count}，严重缺失或结构错误，转人工审核",
    )


def _decide_with_llm(
    url: str,
    errors: list[dict],
    retry_count: int,
    original_summary: str,
    generated_summary: str,
    text_missing_ratio: float = 0.0,
    image_missing_ratio: float = 0.0,
    video_missing_ratio: float = 0.0,
) -> QualityDecision:
    """使用 LLM 决策内容质量处理动作。"""
    template = load_prompt("agent_content_quality.jinja2")
    prompt = template.render(
        url=url,
        retry_count=retry_count,
        validation_errors=errors,
        max_retry_extract=settings.content_quality_max_retry_extract,
        original_summary=original_summary[:1500],
        generated_summary=generated_summary[:1500],
        text_missing_ratio=round(text_missing_ratio * 100, 1),
        image_missing_ratio=round(image_missing_ratio * 100, 1),
        video_missing_ratio=round(video_missing_ratio * 100, 1),
    )

    output = llm_client.invoke_json(
        system_prompt="你是一位专业的内容质量审核专家，负责决策生成 HTML 的质量处理动作。",
        user_prompt=prompt,
        output_model=QualityDecision,
    )
    return output


def content_quality_agent_node(state: AgentState) -> dict:
    """LangGraph Node：内容质量 Agent。

    输入：state.summary.validation_errors, state.current_page.retry_count
    输出：state.quality_status, state.agent_decisions, state.current_page（retry_extract 时重置）
    """
    # 总开关关闭时不介入
    if not settings.agents_enabled or not settings.content_quality_agent_enabled:
        return {}

    summary = state.get("summary", {})
    validation_errors = summary.get("validation_errors", [])
    if not validation_errors:
        return {}

    # 获取当前页面的验证错误（可能包含其他页面的错误，取最后一个 URL 的）
    results = state.get("results", [])
    if not results:
        return {}
    last_result = results[-1]
    last_url = last_result.get("url", "") if isinstance(last_result, dict) else getattr(last_result, "url", "")
    current_errors = [e for e in validation_errors if e.get("url") == last_url]
    if not current_errors:
        return {}

    current_page = state.get("current_page", {})
    retry_count = current_page.get("retry_count", 0)

    logger.info("内容质量 Agent 介入: {} (错误数: {}, retry: {})", last_url, len(current_errors), retry_count)

    # LLM 调用上限保护
    llm_count = state.get("llm_call_count", 0)
    llm_was_called = False

    if llm_count >= settings.agents_max_llm_calls_per_page:
        logger.warning("内容质量 Agent：LLM 调用达全局上限 {}，回退规则", llm_count)
        decision = _decide_with_rules(current_errors, retry_count)
    elif not settings.llm_api_key:
        decision = _decide_with_rules(current_errors, retry_count)
    else:
        try:
            # 准备内容摘要供 LLM 参考
            original_summary = current_page.get("html_content", "")[:1500]
            generated_summary = ""
            file_path = last_result.get("file_path", "") if isinstance(last_result, dict) else getattr(last_result, "file_path", "")
            if file_path:
                try:
                    from pathlib import Path
                    if Path(file_path).exists():
                        generated_summary = Path(file_path).read_text(encoding="utf-8")[:1500]
                except Exception:
                    pass

            # 计算缺失比例供 LLM 决策
            text_missing = _calc_missing_ratio(current_errors, "text")
            image_missing = _calc_missing_ratio(current_errors, "image")
            video_missing = _calc_missing_ratio(current_errors, "video")
            decision = _decide_with_llm(
                last_url, current_errors, retry_count,
                original_summary, generated_summary,
                text_missing, image_missing, video_missing,
            )
            llm_was_called = True
            logger.info("内容质量 Agent 决策: {} - {}", decision.action, decision.reason)
        except Exception as e:
            logger.warning("内容质量 Agent LLM 失败，回退规则: {}", e)
            decision = _decide_with_rules(current_errors, retry_count)

    # 追加决策记录
    decision_source = "llm_json" if llm_was_called else "rule_fallback"
    decision_record = _build_decision_record(decision.action, decision.reason, decision_source)
    agent_decisions = list(state.get("agent_decisions", []))
    agent_decisions.append(decision_record)

    # 根据决策处理
    if decision.action == "retry_extract":
        # 检查重试上限
        if retry_count >= settings.content_quality_max_retry_extract:
            logger.warning(
                "内容质量 Agent：retry_extract 达上限 {}，降级为 mark_degraded",
                settings.content_quality_max_retry_extract,
            )
            decision = QualityDecision(
                action="mark_degraded",
                degraded_reason=f"已达重试上限 {settings.content_quality_max_retry_extract}",
                reason="重试上限保护，降级标注",
            )
        else:
            # 重置 current_page 以便 extract_content 重新提取
            updated_page = dict(current_page)
            updated_page["retry_count"] = retry_count + 1
            updated_page["content_blocks"] = []
            updated_page["cleaned_html"] = ""
            updated_page["file_path"] = ""
            logger.info("内容质量 Agent：重试提取, retry_count: {}", updated_page["retry_count"])
            return {
                "current_page": updated_page,
                "agent_decisions": agent_decisions,
                "quality_status": "retry_extract",
                "llm_call_count": llm_count + 1,
            }

    if decision.action == "mark_degraded":
        # 标注降级：更新结果状态（兼容 dict 和 PageResult 实例）
        updated_results = list(results)
        last = updated_results[-1]
        if isinstance(last, dict):
            last["extract_status"] = "degraded"
            if decision.degraded_reason:
                last["error_msg"] = decision.degraded_reason
        else:
            last.extract_status = "degraded"
            if decision.degraded_reason:
                last.error_msg = decision.degraded_reason
        logger.info("内容质量 Agent：标注降级 - {}", decision.degraded_reason)
        return {
            "results": updated_results,
            "agent_decisions": agent_decisions,
            "quality_status": "degraded",
            "llm_call_count": llm_count + 1,
        }

    if decision.action == "manual_review":
        # 转人工：更新结果状态（兼容 dict 和 PageResult 实例）
        updated_results = list(results)
        last = updated_results[-1]
        if isinstance(last, dict):
            last["extract_status"] = "manual_review"
        else:
            last.extract_status = "manual_review"
        logger.info("内容质量 Agent：转人工审核")
        return {
            "results": updated_results,
            "agent_decisions": agent_decisions,
            "quality_status": "manual_review",
            "llm_call_count": llm_count + 1,
        }

    # accept：接受当前结果
    logger.info("内容质量 Agent：接受当前结果")
    return {
        "agent_decisions": agent_decisions,
        "quality_status": "accepted",
        "llm_call_count": llm_count + 1,
    }
