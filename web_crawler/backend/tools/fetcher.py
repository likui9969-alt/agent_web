"""网页抓取工具模块。

实现三级抓取降级策略：
1. httpx（静态抓取，最快）
2. Playwright（JS 渲染，处理动态页面）
3. fetchMarkdown（正文提取兜底，使用 trafilatura）

支持请求间隔、重试、User-Agent、超时等配置。
Playwright browser 默认单例复用，避免每次抓取都启动/关闭 Chromium。
"""

from __future__ import annotations

import atexit
import html
import ipaddress
import re
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from trafilatura import extract, fetch_url

from config import settings
from logger import logger

# 响应体大小上限（10 MB），防止 OOM
MAX_RESPONSE_BYTES = 10 * 1024 * 1024


# ──────────────────────────────────────────────────────────────────────────
# Playwright 共享 browser 单例
#
# 多线程共享同一个 browser，每个抓取任务创建独立 context（隔离 cookie/缓存）。
# 避免每次抓取都启动/关闭 Chromium，节省 3-5s/次启动开销。
# 通过 atexit 在进程退出时关闭。
# ──────────────────────────────────────────────────────────────────────────
_playwright_ctx: Any = None
_browser: Any = None
_browser_lock = threading.Lock()

# Chromium 可执行文件回退路径缓存（None=未解析，空串=无需回退）
_chromium_exe_override: str | None = None


def _get_chromium_executable_override() -> str | None:
    """headless shell 缺失时返回完整版 Chromium 可执行路径，否则 None。

    Playwright ≥1.49 无头模式默认使用独立的 chromium-headless-shell；
    本机只装有完整版 chromium（如共享自其他项目的 chromium-1223）时，
    默认 launch 会报 "Executable doesn't exist"。
    此时回退用完整版 chrome.exe 以 headless 模式启动（已实测可行）。
    """
    global _chromium_exe_override
    if _chromium_exe_override is not None:
        return _chromium_exe_override or None

    import glob
    import os

    browsers_root = os.getenv("PLAYWRIGHT_BROWSERS_PATH") or os.path.join(
        os.getenv("LOCALAPPDATA", ""), "ms-playwright"
    )
    _chromium_exe_override = ""
    if browsers_root and os.path.isdir(browsers_root):
        has_shell = bool(
            glob.glob(
                os.path.join(
                    browsers_root, "chromium_headless_shell-*", "**", "chrome-headless-shell*"
                ),
                recursive=True,
            )
        )
        if not has_shell:
            # 找完整版 chromium，按版本号取最大（chromium-1223 > chromium-9xx）
            def _ver(path: str) -> int:
                m = re.search(r"chromium-(\d+)", path)
                return int(m.group(1)) if m else 0

            candidates = []
            for pattern in (
                os.path.join(browsers_root, "chromium-*", "chrome-win64", "chrome.exe"),
                os.path.join(browsers_root, "chromium-*", "chrome-win", "chrome.exe"),
                os.path.join(browsers_root, "chromium-*", "chrome-linux", "chrome"),
            ):
                candidates.extend(glob.glob(pattern))
            if candidates:
                best = max(candidates, key=_ver)
                _chromium_exe_override = best
                logger.info(
                    "chromium-headless-shell 缺失，回退完整版 Chromium: {}", best
                )
    return _chromium_exe_override or None


def _get_shared_browser() -> Any:
    """获取共享的 Playwright browser 实例（懒加载，线程安全）。

    若已启动且连接正常则直接返回；若崩溃则自动重建。
    配置 fetch.playwright_browser_reuse=false 时每次返回 None（回退到旧逻辑）。
    """
    global _playwright_ctx, _browser

    if not settings.playwright_browser_reuse:
        return None

    # 快路径：已存在且健康
    if _browser is not None:
        try:
            if _browser.is_connected():
                return _browser
        except Exception:
            pass
        # 不健康，重建
        _shutdown_browser()

    with _browser_lock:
        # 双检锁
        if _browser is not None:
            try:
                if _browser.is_connected():
                    return _browser
            except Exception:
                pass
            _shutdown_browser()

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return None

        try:
            _playwright_ctx = sync_playwright().start()
            _browser = _playwright_ctx.chromium.launch(
                headless=True,
                executable_path=_get_chromium_executable_override(),
            )
            logger.info("Playwright 共享 browser 已启动")
            return _browser
        except Exception as e:
            logger.error("Playwright 共享 browser 启动失败: {}", e)
            # 必须显式 stop：sync_playwright().start() 会在当前线程留下运行中的
            # 事件循环，若只置 None 不清理，该线程（线程池会复用）后续所有
            # sync_playwright() 调用都会报 "Sync API inside the asyncio loop"
            _shutdown_browser()
            return None


def _shutdown_browser() -> None:
    """关闭共享 browser 与 playwright context（进程退出或重建时调用）。"""
    global _playwright_ctx, _browser
    if _browser is not None:
        try:
            _browser.close()
        except Exception:
            pass
        _browser = None
    if _playwright_ctx is not None:
        try:
            _playwright_ctx.stop()
        except Exception:
            pass
        _playwright_ctx = None


atexit.register(_shutdown_browser)


@dataclass
class FetchResult:
    """抓取结果。"""

    url: str
    html: str
    method: str  # httpx / playwright / fetchMarkdown / failed
    status: str  # success / failed
    error: str = ""
    title: str = ""


def _is_private_or_loopback(host: str) -> bool:
    """判断主机名是否解析到内网/回环/链路本地地址。

    用于 SSRF 防护：拒绝抓取内网地址。
    """
    if not host:
        return False
    try:
        # 如果是 IP 字面量，直接判断
        try:
            ip = ipaddress.ip_address(host)
            return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
        except ValueError:
            pass
        # 域名则解析后再判断
        for info in socket.getaddrinfo(host, None):
            addr = info[4][0]
            try:
                ip = ipaddress.ip_address(addr)
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                    return True
            except ValueError:
                continue
        return False
    except OSError:
        return False


def is_ssrf_url(url: str) -> bool:
    """判断 URL 是否为 SSRF 风险地址（内网/回环/链路本地）。"""
    try:
        parsed = urlparse(url)
        host = parsed.hostname or ""
        return _is_private_or_loopback(host)
    except Exception:
        return False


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
        self._lock = threading.Lock()

    def _throttle(self) -> None:
        """控制请求间隔，避免对目标站点造成压力（线程安全）。"""
        with self._lock:
            elapsed = time.time() - self._last_request_time
            wait = self.request_interval - elapsed
        if wait > 0:
            time.sleep(wait)
        with self._lock:
            self._last_request_time = time.time()

    def fetch(
        self,
        url: str,
        use_js: bool = False,
        retry: int | None = None,
        custom_headers: dict[str, str] | None = None,
    ) -> FetchResult:
        """同步入口：抓取指定 URL。

        Args:
            url: 目标 URL。
            use_js: 是否优先使用 JS 渲染（默认 False，失败后会按配置 fallback）。
            retry: 重试次数，默认读取配置。显式传 0 表示不重试。
            custom_headers: 自定义请求头（反爬 Agent 介入时使用，如 Referer/User-Agent）。

        Returns:
            FetchResult
        """
        # SSRF 防护：拒绝内网/回环地址
        if is_ssrf_url(url):
            logger.error("SSRF 防护拦截，拒绝抓取内网地址: {}", url)
            return FetchResult(
                url=url,
                html="",
                method="failed",
                status="failed",
                error="目标地址属于内网/回环/链路本地，已拒绝",
            )

        # 显式 None 才走默认，避免 retry=0 被 or 吞掉
        retry = self.retry_times if retry is None else retry

        # 如果明确要求用 JS，直接走 Playwright
        if use_js:
            return self._fetch_with_fallback(url, skip_httpx=True, retry=retry, custom_headers=custom_headers)

        return self._fetch_with_fallback(url, skip_httpx=False, retry=retry, custom_headers=custom_headers)

    def _fetch_with_fallback(
        self,
        url: str,
        skip_httpx: bool,
        retry: int,
        custom_headers: dict[str, str] | None = None,
    ) -> FetchResult:
        """三级抓取降级。"""
        # Level 1: httpx
        if not skip_httpx:
            result = self._fetch_httpx(url, retry=retry, custom_headers=custom_headers)
            if result.status == "success":
                return result
            logger.warning("httpx 抓取失败: {}，尝试 Playwright", url)
        else:
            logger.info("跳过 httpx，直接使用 Playwright: {}", url)

        # Level 2: Playwright
        result = self._fetch_playwright(url, retry=retry, custom_headers=custom_headers)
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

    def _fetch_httpx(self, url: str, retry: int, custom_headers: dict[str, str] | None = None) -> FetchResult:
        """使用 httpx 抓取静态页面。"""
        # 合并默认 UA 与自定义 Header（自定义优先）
        headers = {"User-Agent": self.user_agent}
        if custom_headers:
            headers.update(custom_headers)

        last_error = ""
        for attempt in range(1, retry + 1):
            try:
                self._throttle()
                with httpx.Client(
                    timeout=self.httpx_timeout,
                    headers=headers,
                    follow_redirects=True,
                ) as client:
                    # 流式读取，限制响应体大小，防止 OOM
                    with client.stream("GET", url) as resp:
                        resp.raise_for_status()
                        chunks: list[bytes] = []
                        total = 0
                        for chunk in resp.iter_bytes(chunk_size=65536):
                            total += len(chunk)
                            if total > MAX_RESPONSE_BYTES:
                                raise httpx.HTTPError(
                                    f"响应体超过上限 {MAX_RESPONSE_BYTES} 字节"
                                )
                            chunks.append(chunk)
                        html = b"".join(chunks).decode(
                            resp.encoding or "utf-8",
                            errors="replace",
                        )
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

    def _fetch_playwright(self, url: str, retry: int, custom_headers: dict[str, str] | None = None) -> FetchResult:
        """使用 Playwright 抓取动态渲染页面。

        默认复用共享 browser 单例（仅创建/关闭 context，节省启动开销）；
        若配置 fetch.playwright_browser_reuse=false，则回退到每次启动独立 browser。
        """
        shared_browser = _get_shared_browser()

        # 回退路径：未启用复用，或共享 browser 不可用（如未安装/启动失败），
        # 使用独立启动逻辑兜底
        if shared_browser is None:
            return self._fetch_playwright_standalone(url, retry, custom_headers=custom_headers)

        # 合并默认 UA 与自定义 Header
        ua = self.user_agent
        if custom_headers and "User-Agent" in custom_headers:
            ua = custom_headers["User-Agent"]

        # 主路径：复用共享 browser，每次创建独立 context
        last_error = ""
        for attempt in range(1, retry + 1):
            context = None
            try:
                self._throttle()
                context = shared_browser.new_context(
                    user_agent=ua,
                    viewport={"width": 1920, "height": 1080},
                    extra_http_headers=custom_headers,
                )
                page = context.new_page()
                page.goto(
                    url,
                    timeout=self.playwright_timeout * 1000,
                    wait_until="networkidle",
                )
                # 等待页面基本稳定
                page.wait_for_timeout(1000)
                html_content = page.content()
                title = page.title()
                logger.debug(
                    "Playwright(共享) 抓取成功: {} ({} bytes)", url, len(html_content)
                )
                return FetchResult(
                    url=url,
                    html=html_content,
                    method="playwright",
                    status="success",
                    title=title,
                )
            except Exception as e:
                last_error = str(e)
                logger.warning("Playwright(共享) 第 {} 次失败: {} - {}", attempt, url, e)
            finally:
                # 只关 context，不关 browser（browser 是共享单例）
                if context is not None:
                    try:
                        context.close()
                    except Exception:
                        pass

        return FetchResult(
            url=url,
            html="",
            method="playwright",
            status="failed",
            error=last_error,
        )

    def _fetch_playwright_standalone(self, url: str, retry: int, custom_headers: dict[str, str] | None = None) -> FetchResult:
        """独立启动 browser 的 Playwright 抓取（回退路径，不复用单例）。"""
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

        # 合并默认 UA 与自定义 Header
        ua = self.user_agent
        if custom_headers and "User-Agent" in custom_headers:
            ua = custom_headers["User-Agent"]

        last_error = ""
        for attempt in range(1, retry + 1):
            browser = None
            try:
                self._throttle()
                with sync_playwright() as p:
                    browser = p.chromium.launch(
                        headless=True,
                        executable_path=_get_chromium_executable_override(),
                    )
                    context = browser.new_context(
                        user_agent=ua,
                        viewport={"width": 1920, "height": 1080},
                        extra_http_headers=custom_headers,
                    )
                    page = context.new_page()
                    page.goto(url, timeout=self.playwright_timeout * 1000, wait_until="networkidle")
                    # 等待页面基本稳定
                    page.wait_for_timeout(1000)
                    html = page.content()
                    title = page.title()
                    logger.debug("Playwright(独立) 抓取成功: {} ({} bytes)", url, len(html))
                    result = FetchResult(
                        url=url,
                        html=html,
                        method="playwright",
                        status="success",
                        title=title,
                    )
                    browser.close()
                    browser = None
                    return result
            except Exception as e:
                last_error = str(e)
                logger.warning("Playwright(独立) 第 {} 次失败: {} - {}", attempt, url, e)
            finally:
                # 确保异常时也释放浏览器进程
                if browser is not None:
                    try:
                        browser.close()
                    except Exception:
                        pass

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
    def _extract_title(html_content: str) -> str:
        """从 HTML 中简单提取 title，并反转义 HTML 实体。"""
        match = re.search(r"<title[^>]*>(.*?)</title>", html_content, re.IGNORECASE | re.DOTALL)
        if not match:
            return ""
        return html.unescape(match.group(1).strip())


# 全局默认抓取器
fetcher = WebFetcher()


def fetch_page(
    url: str,
    use_js: bool = False,
    custom_headers: dict[str, str] | None = None,
) -> FetchResult:
    """便捷函数：抓取单个页面。

    Args:
        url: 目标 URL。
        use_js: 是否启用 JS 渲染。
        custom_headers: 自定义请求头（反爬 Agent 传入 Referer/UA 等），None 时使用默认头。
    """
    return fetcher.fetch(url, use_js=use_js, custom_headers=custom_headers)
