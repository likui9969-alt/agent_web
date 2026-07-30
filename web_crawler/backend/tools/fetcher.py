"""网页抓取工具模块。

实现三级抓取降级策略：
1. httpx（静态抓取，最快）
2. Playwright（JS 渲染，处理动态页面）
3. fetchMarkdown（正文提取兜底，使用 trafilatura）

支持请求间隔、重试、User-Agent、超时等配置。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

import httpx
from trafilatura import fetch_url, extract

from config import settings
from logger import logger


@dataclass
class FetchResult:
    """抓取结果。"""

    url: str
    html: str
    method: str  # httpx / playwright / fetchMarkdown / failed
    status: str  # success / failed
    error: str = ""
    title: str = ""


class WebFetcher:
    """网页抓取器，支持三级降级。"""

    def __init__(self):
        self.user_agent = settings.user_agent
        self.httpx_timeout = settings.fetch_timeout
        self.playwright_timeout = settings.playwright_timeout
        self.retry_times = settings.retry_times
        self.request_interval = settings.request_interval
        self.js_reader_fallback = settings.js_reader_fallback
        self._last_request_time: float = 0.0

    def _throttle(self) -> None:
        """控制请求间隔，避免对目标站点造成压力。"""
        elapsed = time.time() - self._last_request_time
        if elapsed < self.request_interval:
            time.sleep(self.request_interval - elapsed)
        self._last_request_time = time.time()

    def fetch(
        self,
        url: str,
        use_js: bool = False,
        retry: int | None = None,
    ) -> FetchResult:
        """同步入口：抓取指定 URL。

        Args:
            url: 目标 URL。
            use_js: 是否优先使用 JS 渲染（默认 False，失败后会按配置 fallback）。
            retry: 重试次数，默认读取配置。

        Returns:
            FetchResult
        """
        retry = retry or self.retry_times

        # 如果明确要求用 JS，直接走 Playwright
        if use_js:
            return self._fetch_with_fallback(url, skip_httpx=True, retry=retry)

        return self._fetch_with_fallback(url, skip_httpx=False, retry=retry)

    def _fetch_with_fallback(
        self,
        url: str,
        skip_httpx: bool,
        retry: int,
    ) -> FetchResult:
        """三级抓取降级。"""
        # Level 1: httpx
        if not skip_httpx:
            result = self._fetch_httpx(url, retry=retry)
            if result.status == "success":
                return result
            logger.warning("httpx 抓取失败: {}，尝试 Playwright", url)
        else:
            logger.info("跳过 httpx，直接使用 Playwright: {}", url)

        # Level 2: Playwright
        result = self._fetch_playwright(url, retry=retry)
        if result.status == "success":
            return result
        logger.warning("Playwright 抓取失败: {}，尝试 fetchMarkdown", url)

        # Level 3: fetchMarkdown (trafilatura)
        result = self._fetch_markdown(url)
        if result.status == "success":
            return result

        return FetchResult(
            url=url,
            html="",
            method="failed",
            status="failed",
            error="三级抓取全部失败",
        )

    def _fetch_httpx(self, url: str, retry: int) -> FetchResult:
        """使用 httpx 抓取静态页面。"""
        last_error = ""
        for attempt in range(1, retry + 1):
            try:
                self._throttle()
                with httpx.Client(
                    timeout=self.httpx_timeout,
                    headers={"User-Agent": self.user_agent},
                    follow_redirects=True,
                ) as client:
                    resp = client.get(url)
                    resp.raise_for_status()
                    html = resp.text
                    title = self._extract_title(html)
                    logger.debug("httpx 抓取成功: {} ({} bytes)", url, len(html))
                    return FetchResult(
                        url=url,
                        html=html,
                        method="httpx",
                        status="success",
                        title=title,
                    )
            except Exception as e:
                last_error = str(e)
                logger.warning("httpx 第 {} 次失败: {} - {}", attempt, url, e)

        return FetchResult(
            url=url,
            html="",
            method="httpx",
            status="failed",
            error=last_error,
        )

    def _fetch_playwright(self, url: str, retry: int) -> FetchResult:
        """使用 Playwright 抓取动态渲染页面。"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return FetchResult(
                url=url,
                html="",
                method="playwright",
                status="failed",
                error="未安装 playwright",
            )

        last_error = ""
        for attempt in range(1, retry + 1):
            try:
                self._throttle()
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True)
                    context = browser.new_context(
                        user_agent=self.user_agent,
                        viewport={"width": 1920, "height": 1080},
                    )
                    page = context.new_page()
                    page.goto(url, timeout=self.playwright_timeout * 1000, wait_until="networkidle")
                    # 等待页面基本稳定
                    page.wait_for_timeout(1000)
                    html = page.content()
                    title = page.title()
                    browser.close()
                    logger.debug("Playwright 抓取成功: {} ({} bytes)", url, len(html))
                    return FetchResult(
                        url=url,
                        html=html,
                        method="playwright",
                        status="success",
                        title=title,
                    )
            except Exception as e:
                last_error = str(e)
                logger.warning("Playwright 第 {} 次失败: {} - {}", attempt, url, e)

        return FetchResult(
            url=url,
            html="",
            method="playwright",
            status="failed",
            error=last_error,
        )

    def _fetch_markdown(self, url: str) -> FetchResult:
        """使用 trafilatura 作为兜底抓取方案。

        这里返回的是把正文重新包装成极简 HTML 的结果，
        以保持后续流程统一处理 HTML。
        """
        try:
            self._throttle()
            downloaded = fetch_url(url)
            if not downloaded:
                return FetchResult(
                    url=url,
                    html="",
                    method="fetchMarkdown",
                    status="failed",
                    error="trafilatura 下载失败",
                )

            # 提取正文，保留图片链接
            text = extract(
                downloaded,
                url=url,
                include_images=True,
                include_links=True,
                output_format="html",
            )
            if not text:
                return FetchResult(
                    url=url,
                    html="",
                    method="fetchMarkdown",
                    status="failed",
                    error="trafilatura 未提取到正文",
                )

            # 包装成完整 HTML
            html = f"""<!DOCTYPE html><html><head><meta charset="UTF-8"><title></title></head><body>{text}</body></html>"""
            logger.debug("fetchMarkdown 抓取成功: {}", url)
            return FetchResult(
                url=url,
                html=html,
                method="fetchMarkdown",
                status="success",
            )
        except Exception as e:
            logger.warning("fetchMarkdown 失败: {} - {}", url, e)
            return FetchResult(
                url=url,
                html="",
                method="fetchMarkdown",
                status="failed",
                error=str(e),
            )

    @staticmethod
    def _extract_title(html: str) -> str:
        """从 HTML 中简单提取 title。"""
        import re

        match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
        return match.group(1).strip() if match else ""


# 全局默认抓取器
fetcher = WebFetcher()


def fetch_page(url: str, use_js: bool = False) -> FetchResult:
    """便捷函数：抓取单个页面。"""
    return fetcher.fetch(url, use_js=use_js)
