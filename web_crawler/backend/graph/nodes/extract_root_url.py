"""从用户输入中提取官网根 URL。"""

from __future__ import annotations

from pathlib import Path

from jinja2 import Template

from config import settings
from graph.state import AgentState
from llm import llm_client
from logger import logger
from tools.url_utils import extract_root_url_from_text, normalize_url


PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "url_extract.jinja2"


def extract_root_url_node(state: AgentState) -> dict:
    """LangGraph Node：从用户输入中提取官网根 URL。

    优先使用正则提取；若正则失败且配置了 LLM，则调用 LLM。
    """
    user_input = state["user_input"]
    logger.info("开始提取官网 URL，输入: {}", user_input)

    # 第一步：正则提取
    root_url = extract_root_url_from_text(user_input)
    if root_url:
        logger.info("正则提取到官网 URL: {}", root_url)
        return {"root_url": root_url}

    # 第二步：LLM 提取（需要 API key）
    api_key = settings.llm_api_key
    if not api_key:
        logger.warning("正则未提取到 URL，且未配置 LLM API key")
        return {"root_url": ""}

    try:
        with open(PROMPT_PATH, "r", encoding="utf-8") as f:
            template = Template(f.read())
        prompt = template.render(user_input=user_input)
        result = llm_client.chat(
            system_prompt="你是一个严格的 URL 提取助手，只输出 URL。",
            user_prompt=prompt,
        )
        root_url = normalize_url(result.strip())
        logger.info("LLM 提取到官网 URL: {}", root_url)
        return {"root_url": root_url}
    except Exception as e:
        logger.error("LLM 提取 URL 失败: {}", e)
        return {"root_url": ""}
