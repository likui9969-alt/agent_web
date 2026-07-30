"""PC/Wechat 数据源判断节点。

判断当前页面是否属于微信来源，以及是否可以访问。
"""

from __future__ import annotations

from urllib.parse import urlparse

from bs4 import BeautifulSoup

from graph.state import AgentState
from logger import logger


WECHAT_DOMAINS = {
    "mp.weixin.qq.com",
    "weixin.qq.com",
    "mp.weixinbridge.com",
}


def _is_wechat_url(url: str) -> bool:
    """根据 URL 域名判断是否为微信来源。"""
    domain = urlparse(url).netloc.lower()
    return any(wechat_domain in domain for wechat_domain in WECHAT_DOMAINS)


def _check_wechat_accessibility(html: str) -> tuple[bool, str]:
    """检查微信页面是否可访问。

    Returns:
        (是否可访问, source_note)
    """
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text()

    # 常见微信不可访问提示
    blocked_hints = [
        "请在微信客户端打开",
        "请在微信中打开",
        "仅支持在微信中访问",
        "需要微信环境",
        "请使用微信扫一扫",
        "登录超时",
        "该内容已被发布者删除",
        "此帐号已被屏蔽",
    ]

    for hint in blocked_hints:
        if hint in text:
            return False, "wechat_unavailable"

    return True, "wechat_accessible"


def check_wechat_node(state: AgentState) -> dict:
    """LangGraph Node：判断 PC/Wechat 数据源。

    输入：state.current_url, state.current_page.html_content
    输出：state.current_page.source_note
    """
    current_url = state.get("current_url", "")
    html_content = state.get("current_page", {}).get("html_content", "")

    if not current_url:
        return {"current_page": {"source_note": ""}}

    if _is_wechat_url(current_url):
        accessible, source_note = _check_wechat_accessibility(html_content)
        logger.info("微信来源判断: {} -> {}", current_url, source_note)
        return {
            "current_page": {
                "source_note": source_note,
                "is_wechat": True,
            }
        }

    logger.debug("PC 来源: {}", current_url)
    return {
        "current_page": {
            "source_note": "pc",
            "is_wechat": False,
        }
    }
