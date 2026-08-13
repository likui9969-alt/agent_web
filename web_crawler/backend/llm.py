"""LLM 调用封装模块。

支持：
- 通过配置切换 provider/model
- 调用 LangChain Chat Model
- JSON 结构化输出（配合 Pydantic 模型）
- 键值对文本输出（用于清洗阶段）
- 自动重试
"""

from __future__ import annotations

import re
from typing import Any, TypeVar

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers import PydanticOutputParser
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from config import settings
from logger import logger

T = TypeVar("T", bound=BaseModel)


class LLMClient:
    """统一的 LLM 客户端封装。"""

    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ):
        self.provider = (provider or settings.llm_provider).lower()
        self.model = model or settings.llm_model
        self.api_key = api_key or settings.llm_api_key
        self.base_url = base_url or settings.llm_base_url
        self.temperature = temperature if temperature is not None else settings.llm_temperature
        self.max_tokens = max_tokens if max_tokens is not None else settings.llm_max_tokens

        self._client: ChatOpenAI | None = None

    def _ensure_client(self) -> ChatOpenAI:
        """延迟构建 LLM 客户端。"""
        if self._client is None:
            self._client = self._build_client()
        return self._client

    def _build_client(self) -> ChatOpenAI:
        """根据 provider 构建对应的 LangChain Chat Model。

        当前默认支持 openai 兼容接口。
        """
        if self.provider in ("openai", "azure"):
            kwargs: dict[str, Any] = {
                "model": self.model,
                "temperature": self.temperature,
                "max_tokens": self.max_tokens,
                "timeout": settings.get("llm.request_timeout", 60),
            }
            if self.api_key:
                kwargs["api_key"] = self.api_key
            if self.base_url:
                kwargs["base_url"] = self.base_url
            return ChatOpenAI(**kwargs)

        # 未来可扩展 ollama / claude / qwen 等
        raise ValueError(f"不支持的 LLM provider: {self.provider}")

    def chat(
        self,
        system_prompt: str | None,
        user_prompt: str,
        max_retries: int = 3,
    ) -> str:
        """最基础的对话调用，返回字符串。

        Args:
            system_prompt: 系统提示词，可选。
            user_prompt: 用户提示词。
            max_retries: 最大重试次数。

        Returns:
            LLM 返回的字符串内容。
        """
        messages = []
        if system_prompt:
            messages.append(SystemMessage(content=system_prompt))
        messages.append(HumanMessage(content=user_prompt))

        if not self.api_key:
            raise RuntimeError("未配置 LLM API key，无法调用 LLM")

        client = self._ensure_client()
        last_error: Exception | None = None
        for attempt in range(1, max_retries + 1):
            try:
                response = client.invoke(messages)
                content = response.content
                if isinstance(content, str):
                    return content
                # 某些模型返回 list
                return "\n".join(str(x) for x in content)
            except Exception as e:
                last_error = e
                logger.warning("LLM 调用失败，第 {} 次重试: {}", attempt, e)

        raise RuntimeError(f"LLM 调用在 {max_retries} 次重试后仍然失败: {last_error}")

    def invoke_json(
        self,
        system_prompt: str | None,
        user_prompt: str,
        output_model: type[T],
        max_retries: int | None = None,
    ) -> T:
        """调用 LLM 并解析为 Pydantic 模型（JSON 输出）。

        Args:
            system_prompt: 系统提示词。
            user_prompt: 用户提示词。
            output_model: 期望输出的 Pydantic 模型类。
            max_retries: 最大重试次数，默认读取配置 llm.json_retries。

        Returns:
            Pydantic 模型实例。
        """
        if max_retries is None:
            max_retries = int(settings.get("llm.json_retries", 3))

        parser = PydanticOutputParser(pydantic_object=output_model)
        format_instructions = parser.get_format_instructions()

        # 将 format instructions 追加到 system prompt
        full_system = system_prompt or ""
        if full_system:
            full_system += "\n\n"
        full_system += format_instructions

        last_error: Exception | None = None
        for attempt in range(1, max_retries + 1):
            try:
                raw = self.chat(full_system, user_prompt, max_retries=1)
                # 尝试从 markdown 代码块中提取 JSON
                raw = self._extract_json(raw)
                return parser.parse(raw)
            except Exception as e:
                last_error = e
                logger.warning("JSON 解析失败，第 {} 次重试: {}", attempt, e)

        raise RuntimeError(f"JSON 输出解析在 {max_retries} 次重试后失败: {last_error}")

    def invoke_tools(
        self,
        system_prompt: str,
        user_prompt: str,
        tools: list[Any],
        max_retries: int = 2,
    ) -> list[dict[str, Any]]:
        """让 LLM 自主调用工具，返回 tool_call 列表。

        使用 ChatOpenAI.bind_tools 让模型直接产出工具调用。若模型未调用任何
        工具（直接回答或拒绝），返回空列表，由调用方决定降级策略。

        Args:
            system_prompt: 系统提示词。
            user_prompt: 用户提示词。
            tools: LangChain BaseTool 列表（@tool 装饰器产出的工具）。
            max_retries: 调用失败时的重试次数。

        Returns:
            list[dict]，每个元素形如
                {"name": "retry_with_headers", "args": {...}}
            模型未调用工具时返回空列表。
        """
        if not self.api_key:
            raise RuntimeError("未配置 LLM API key，无法调用 LLM")

        client = self._ensure_client()
        model_with_tools = client.bind_tools(tools)

        last_error: Exception | None = None
        for attempt in range(1, max_retries + 1):
            try:
                response = model_with_tools.invoke(
                    [
                        SystemMessage(content=system_prompt),
                        HumanMessage(content=user_prompt),
                    ]
                )
                tool_calls = getattr(response, "tool_calls", None) or []
                if not tool_calls:
                    return []
                return [
                    {
                        "name": tc["name"],
                        "args": tc.get("args", {}),
                    }
                    for tc in tool_calls
                ]
            except Exception as e:
                last_error = e
                logger.warning("Tool calling 调用失败，第 {} 次重试: {}", attempt, e)

        raise RuntimeError(f"Tool calling 在 {max_retries} 次重试后仍然失败: {last_error}")

    def invoke_kv(
        self,
        system_prompt: str | None,
        user_prompt: str,
        keys: list[str],
        max_retries: int | None = None,
    ) -> dict[str, str]:
        """调用 LLM 并解析为固定键值对。

        适用于清洗阶段：输出类似
            公司名称：xxx
            一级栏目：xxx
            ...

        Args:
            system_prompt: 系统提示词。
            user_prompt: 用户提示词。
            keys: 期望的键列表。
            max_retries: 最大重试次数，默认读取配置 llm.kv_retries。

        Returns:
            键值对字典，未找到的值保留为空字符串。
        """
        if max_retries is None:
            max_retries = int(settings.get("llm.kv_retries", 3))

        # 构造强制格式说明
        format_hint = "\n".join([f"{k}：" for k in keys])
        full_system = system_prompt or ""
        if full_system:
            full_system += "\n\n"
        full_system += f"请严格按以下格式输出，每行一个字段，字段名后必须加中文冒号“：”：\n{format_hint}"

        last_error: Exception | None = None
        for attempt in range(1, max_retries + 1):
            try:
                raw = self.chat(full_system, user_prompt, max_retries=1)
                return self._parse_kv(raw, keys)
            except Exception as e:
                last_error = e
                logger.warning("键值对解析失败，第 {} 次重试: {}", attempt, e)

        raise RuntimeError(f"键值对输出解析在 {max_retries} 次重试后失败: {last_error}")

    @staticmethod
    def _extract_json(text: str) -> str:
        """从可能包含 markdown 代码块或多余说明的文本中提取 JSON。"""
        text = text.strip()
        # 去掉 ```json ... ``` 包裹
        if text.startswith("```"):
            # 找到第一个和最后一个 ```
            start = text.find("\n") + 1
            end = text.rfind("```")
            if end > start:
                text = text[start:end].strip()
        return text

    @staticmethod
    def _parse_kv(text: str, keys: list[str]) -> dict[str, str]:
        """解析中文冒号键值对文本。

        支持以下形式：
            公司名称：xxx
            公司名称: xxx
        """
        result: dict[str, str] = {k: "" for k in keys}
        lines = text.splitlines()

        for line in lines:
            line = line.strip()
            if not line:
                continue
            # 匹配“键：值”或“键:值”，支持中英文冒号
            match = re.match(rf"^({'|'.join(re.escape(k) for k in keys)})\s*[:：]\s*(.*)$", line)
            if match:
                key = match.group(1)
                value = match.group(2).strip()
                result[key] = value

        return result


# 全局默认 LLM 客户端
llm_client = LLMClient()


def get_llm_client(
    provider: str | None = None,
    model: str | None = None,
) -> LLMClient:
    """获取 LLM 客户端实例。

    不带参数时返回全局默认实例；带参数时返回新的实例。
    """
    if provider is None and model is None:
        return llm_client
    return LLMClient(provider=provider, model=model)
