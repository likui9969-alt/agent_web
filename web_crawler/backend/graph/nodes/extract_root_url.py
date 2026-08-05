"""从用户输入中提取官网根 URL 和公司名。"""

from __future__ import annotations

from config import settings
from graph.state import AgentState
from llm import llm_client
from logger import logger
from tools.prompt_loader import load_prompt_safe
from tools.url_utils import extract_root_url_from_text, is_valid_url, normalize_url


def _extract_company_name_from_input(user_input: str) -> str:
    """从用户输入中启发式提取公司名。

    策略：
    - 若输入含 URL，取 URL 的主域名去掉公共后缀作为兜底（如 a.b polyrocks.cn -> polyrocks）；
    - 否则取输入文本前 30 字符作为公司名。
    """
    if not user_input:
        return ""
    url = extract_root_url_from_text(user_input)
    if url:
        from urllib.parse import urlparse
        host = urlparse(url).hostname or ""
        # 去掉公共后缀，取主域名标签
        parts = host.split(".")
        if len(parts) >= 2:
            return parts[-2]
        return host
    return user_input.strip()[:30]


def extract_root_url_node(state: AgentState) -> dict:
    """LangGraph Node：从用户输入中提取官网根 URL。

    优先使用正则提取；若正则失败且配置了 LLM，则调用 LLM。
    同时尝试从用户输入提取 company_name（若 state.company_name 为空或为默认值）。
    """
    user_input = state.get("user_input", "")
    if not user_input:
        logger.error("user_input 为空，无法提取 URL")
        return {"root_url": ""}

    logger.info("开始提取官网 URL，输入: {}", user_input)

    # company_name 兜底：若入口未传，从用户输入启发式提取
    existing_company = state.get("company_name", "")
    company_name = ""
    if not existing_company or existing_company == "unknown_company":
        company_name = _extract_company_name_from_input(user_input)
        if company_name:
            logger.info("从输入提取公司名: {}", company_name)

    # 第一步：正则提取
    root_url = extract_root_url_from_text(user_input)
    if root_url:
        logger.info("正则提取到官网 URL: {}", root_url)
        result: dict = {"root_url": root_url}
        if company_name:
            result["company_name"] = company_name
        return result

    # 第二步：LLM 提取（需要 API key）
    api_key = settings.llm_api_key
    if not api_key:
        logger.warning("正则未提取到 URL，且未配置 LLM API key")
        result = {"root_url": ""}
        if company_name:
            result["company_name"] = company_name
        return result

    try:
        template = load_prompt_safe("url_extract.jinja2")
        if template is None:
            logger.error("无法加载 url_extract.jinja2，跳过 LLM 提取")
            result = {"root_url": ""}
            if company_name:
                result["company_name"] = company_name
            return result
        prompt = template.render(user_input=user_input)
        result_text = llm_client.chat(
            system_prompt="你是一个严格的 URL 提取助手，只输出 URL。",
            user_prompt=prompt,
        )
        root_url = normalize_url(result_text.strip())
        # 校验 LLM 输出是否为合法 URL，避免把"无 URL"等解释性文字当作 URL
        if not is_valid_url(root_url):
            logger.warning("LLM 输出非合法 URL: {}", result_text[:100])
            root_url = ""
        logger.info("LLM 提取到官网 URL: {}", root_url)
        result = {"root_url": root_url}
        if company_name:
            result["company_name"] = company_name
        return result
    except Exception as e:
        logger.error("LLM 提取 URL 失败: {}", e)
        result = {"root_url": ""}
        if company_name:
            result["company_name"] = company_name
        return result
