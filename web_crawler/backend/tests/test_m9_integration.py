"""M9 企业官网全流程集成测试。

使用 mock 抓取模拟一个典型企业官网：
- 首页带导航
- 关于我们（单页/详情）
- 新闻中心（列表页，含两条新闻详情链接）
- 两条新闻详情

验证从 URL 发现到 HTML 归档、数据库写入、数量校验的完整流程。
"""

from __future__ import annotations

import re
import sys
import uuid
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

import pytest

from config import settings
from graph.builder import build_graph
from graph.state import NavNode, build_initial_state
from models.db import Database, db
from tools.fetcher import FetchResult, fetcher

# 测试使用独立输出目录和数据库
TEST_OUTPUT_DIR = backend_dir / "tests" / "output_m9"
TEST_DB_PATH = TEST_OUTPUT_DIR / "test_m9.db"

URL_COMMENT_PATTERN = re.compile(r"<!--\s*url\s*[：:]\s*\S+\s*-->", re.IGNORECASE)
IMG_SRC_PATTERN = re.compile(r'<img[^>]+src="([^"]+)"', re.IGNORECASE)


HOME_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>测试科技有限公司</title></head>
<body>
  <nav>
    <a href="/">首页</a>
    <a href="/about.html">关于我们</a>
    <a href="/news.html">新闻中心</a>
    <a href="/contact.html">联系我们</a>
  </nav>
  <div class="breadcrumb"><a href="/">首页</a> &gt; <span>首页</span></div>
  <h1>测试科技有限公司</h1>
  <p>欢迎访问测试科技有限公司官网。</p>
</body>
</html>
"""

ABOUT_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>关于我们 - 测试科技有限公司</title></head>
<body>
  <nav>
    <a href="/">首页</a>
    <a href="/about.html">关于我们</a>
    <a href="/news.html">新闻中心</a>
  </nav>
  <div class="breadcrumb"><a href="/">首页</a> &gt; <span>关于我们</span></div>
  <h1>公司简介</h1>
  <p>测试科技有限公司成立于2015年，总部位于北京市海淀区。</p>
  <p>公司专注于人工智能与大数据技术研发，致力于为客户提供智能化解决方案。</p>
  <img src="/images/office.jpg" alt="公司办公环境">
</body>
</html>
"""

NEWS_LIST_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>新闻中心 - 测试科技有限公司</title></head>
<body>
  <nav>
    <a href="/">首页</a>
    <a href="/about.html">关于我们</a>
    <a href="/news.html">新闻中心</a>
  </nav>
  <div class="breadcrumb"><a href="/">首页</a> &gt; <span>新闻中心</span></div>
  <h1>新闻中心</h1>
  <ul class="news-list">
    <li><a href="/news/1.html">测试科技发布新一代 AI 平台</a><span>2024-05-20</span></li>
    <li><a href="/news/2.html">测试科技荣获行业创新奖</a><span>2024-06-15</span></li>
  </ul>
  <div class="pagination"><a href="/news.html?page=2">下一页</a></div>
</body>
</html>
"""

NEWS_DETAIL_1_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>测试科技发布新一代 AI 平台</title></head>
<body>
  <nav>
    <a href="/">首页</a>
    <a href="/about.html">关于我们</a>
    <a href="/news.html">新闻中心</a>
  </nav>
  <div class="breadcrumb"><a href="/">首页</a> &gt; <a href="/news.html">新闻中心</a> &gt; <span>测试科技发布新一代 AI 平台</span></div>
  <h1>测试科技发布新一代 AI 平台</h1>
  <p><time>2024-05-20</time></p>
  <p>今日，测试科技有限公司正式发布了新一代人工智能平台，该平台在性能和易用性方面均有重大突破。</p>
  <p>新平台支持自然语言处理、计算机视觉等多种 AI 能力，将广泛应用于金融、医疗、教育等行业。</p>
</body>
</html>
"""

NEWS_DETAIL_2_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>测试科技荣获行业创新奖</title></head>
<body>
  <nav>
    <a href="/">首页</a>
    <a href="/about.html">关于我们</a>
    <a href="/news.html">新闻中心</a>
  </nav>
  <div class="breadcrumb"><a href="/">首页</a> &gt; <a href="/news.html">新闻中心</a> &gt; <span>测试科技荣获行业创新奖</span></div>
  <h1>测试科技荣获行业创新奖</h1>
  <p><time>2024-06-15</time></p>
  <p>在近日举办的行业峰会上，测试科技有限公司凭借突出的技术创新能力荣获年度行业创新奖。</p>
  <p>公司表示将继续加大研发投入，推动 AI 技术在更多领域的落地应用。</p>
</body>
</html>
"""

CONTACT_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>联系我们 - 测试科技有限公司</title></head>
<body>
  <nav>
    <a href="/">首页</a>
    <a href="/about.html">关于我们</a>
    <a href="/news.html">新闻中心</a>
    <a href="/contact.html">联系我们</a>
  </nav>
  <div class="breadcrumb"><a href="/">首页</a> &gt; <span>联系我们</span></div>
  <h1>联系我们</h1>
  <p>电话：010-12345678</p>
  <p>邮箱：contact@testtech.com</p>
</body>
</html>
"""

PICTURE_LIST_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>产品图集 - 测试科技有限公司</title></head>
<body>
  <nav>
    <a href="/">首页</a>
    <a href="/about.html">关于我们</a>
    <a href="/gallery.html">产品图集</a>
  </nav>
  <div class="breadcrumb"><a href="/">首页</a> &gt; <span>产品图集</span></div>
  <h1>产品图集</h1>
  <img src="/images/p1.jpg" alt="产品1">
  <img src="/images/p2.jpg" alt="产品2">
  <img src="/images/p3.jpg" alt="产品3">
  <img src="/images/p4.jpg" alt="产品4">
  <img src="/images/p5.jpg" alt="产品5">
</body>
</html>
"""


@pytest.fixture(scope="function")
def isolated_settings(monkeypatch):
    """隔离全局 settings，每个测试结束后自动恢复。"""
    monkeypatch.setitem(settings._config["output"], "root_dir", str(TEST_OUTPUT_DIR))
    monkeypatch.setitem(settings._config["llm"], "api_key", "")
    monkeypatch.setitem(settings._config["limits"], "max_pagination_pages", 1)


@pytest.fixture(scope="function")
def isolated_db(isolated_settings):
    """每个测试复用独立数据库文件，但清空 pages 表避免测试间污染。"""
    TEST_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    test_db = Database(TEST_DB_PATH)
    db.engine = test_db.engine
    db.SessionLocal = test_db.SessionLocal
    db.db_path = test_db.db_path
    # 清空已有数据，避免测试间污染
    with db.SessionLocal() as session:
        from sqlalchemy import text
        session.execute(text("DELETE FROM pages"))
        session.commit()
    return db


@pytest.fixture(scope="function")
def mock_fetcher(isolated_db):
    """替换 fetcher.fetch 为 mock 实现，测试结束后自动恢复。"""
    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch
    try:
        yield
    finally:
        fetcher.fetch = original_fetch


def _url_path(url: str) -> str:
    from urllib.parse import urlparse
    return urlparse(url).path or "/"


def _mock_fetch(
    url: str,
    use_js: bool = False,
    retry: int | None = None,
    custom_headers: dict[str, str] | None = None,
) -> FetchResult:
    """根据 URL 返回对应页面 HTML；未知路径返回 404 失败。"""
    path = _url_path(url)
    mapping = {
        "/": HOME_HTML,
        "/index.html": HOME_HTML,
        "/about.html": ABOUT_HTML,
        "/news.html": NEWS_LIST_HTML,
        "/news/1.html": NEWS_DETAIL_1_HTML,
        "/news/2.html": NEWS_DETAIL_2_HTML,
        "/contact.html": CONTACT_HTML,
        "/gallery.html": PICTURE_LIST_HTML,
    }
    html = mapping.get(path)
    if html is None:
        return FetchResult(
            url=url,
            html="",
            method="mock",
            status="failed",
            error=f"404 Not Found: {path}",
            title="",
        )
    title = re.search(r"<title>(.*?)</title>", html, re.DOTALL)
    return FetchResult(
        url=url,
        html=html,
        method="mock",
        status="success",
        title=title.group(1) if title else "",
    )


def _build_initial_state(user_input: str) -> dict:
    """复用 graph.state 的 build_initial_state，避免字段重复和不同步。"""
    task_id = f"test-m9-{uuid.uuid4().hex[:8]}"
    return build_initial_state(
        task_id=task_id,
        user_input=user_input,
        output_dir=str(TEST_OUTPUT_DIR),
    )


def _assert_html_valid(result):
    """通用 HTML 归档断言：首行注释和图片绝对化。"""
    content = Path(result.file_path).read_text(encoding="utf-8")
    first_two_lines = "\n".join(content.split("\n")[:2])
    assert URL_COMMENT_PATTERN.search(first_two_lines), (
        f"HTML 首行/次行应包含 url 注释 (<!-- url: ... -->): {result.file_path}"
    )
    for src in IMG_SRC_PATTERN.findall(content):
        assert src.startswith(("http://", "https://")), (
            f"图片 src 必须为绝对 URL，实际为 {src!r}: {result.file_path}"
        )


def test_full_website_pipeline(mock_fetcher):
    """模拟企业官网全流程：URL 发现 → 分类 → 提取 → 保存 → 验证 → 报告。"""
    graph = build_graph()
    initial_state = _build_initial_state("http://example.com")
    final_state = graph.invoke(initial_state, config={"recursion_limit": 100})

    task_id = initial_state["task_id"]
    summary = final_state.get("summary", {})

    # 1. 任务完成
    assert summary.get("status") in ("completed", None), f"任务状态异常: {summary}"
    assert summary.get("task_id") == task_id

    # 2. 数据库记录
    db_summary = db.get_task_summary(task_id)
    print(f"数据库摘要: {db_summary}")
    assert db_summary["total"] >= 3, f"应至少生成 3 条页面记录: {db_summary}"
    assert db_summary["done"] >= 3, f"应至少完成 3 条页面记录: {db_summary}"

    # 3. 结果文件存在且格式正确
    results = final_state.get("results", [])
    assert len(results) >= 3, f"应至少生成 3 个 PageResult: {len(results)}"

    html_files = [r for r in results if r.file_path and Path(r.file_path).exists()]
    assert len(html_files) >= 3, f"应至少生成 3 个 HTML 文件: {len(html_files)}"

    for result in html_files:
        _assert_html_valid(result)

    # 4. 数量校验通过
    assert summary.get("count_match") is True, f"数量校验应通过: {summary}"

    print(f"✅ M9 企业官网全流程集成测试通过：task_id={task_id}, done={db_summary['done']}")


def test_news_list_no_pagination(mock_fetcher):
    """新闻中心（ywlx1 含'新闻'）应只取当前页，不追溯分页。"""
    graph = build_graph()
    initial_state = _build_initial_state("http://example.com/news.html")
    graph.invoke(initial_state, config={"recursion_limit": 100})

    task_id = initial_state["task_id"]
    db_summary = db.get_task_summary(task_id)
    print(f"新闻中心任务摘要: {db_summary}")

    # 新闻列表页本身 + 两条详情 = 3 条；不应访问 page=2
    assert db_summary["total"] <= 4, f"新闻栏目不应追溯历史分页: {db_summary}"


def test_picture_list(mock_fetcher, monkeypatch):
    """图集页面应进入 picture_list 分支并归档。

    通过 mock builder 中的 discover_urls 直接让队列只包含 gallery.html，
    验证 picture_list 分支能正确提取并归档至少 5 张图片。
    """
    from graph import builder as builder_module

    def _mock_discover_urls_node(state):
        return {
            "nav_nodes": [
                NavNode(
                    gsmc="测试科技有限公司",
                    index="",
                    ywlx1="产品图集",
                    ywlx2="无",
                    ywlx3="无",
                    ywlx4="无",
                    url="http://example.com/gallery.html",
                )
            ],
            "url_queue": ["http://example.com/gallery.html"],
            "company_name": "测试科技有限公司",
        }

    monkeypatch.setattr(builder_module, "discover_urls_node", _mock_discover_urls_node)

    graph = build_graph()
    initial_state = _build_initial_state("http://example.com/gallery.html")
    final_state = graph.invoke(initial_state, config={"recursion_limit": 100})

    results = final_state.get("results", [])
    html_files = [r for r in results if r.file_path and Path(r.file_path).exists()]
    assert len(html_files) >= 1, f"图集页应至少生成 1 个 HTML 文件: {html_files}"

    # 找到页面类型为 picture_list 的归档结果
    picture_files = [
        r for r in html_files
        if Path(r.file_path).name.startswith(("产品图集", "picture"))
    ]
    assert len(picture_files) >= 1, f"应生成图集文件: {html_files}"

    for result in picture_files:
        _assert_html_valid(result)
        content = Path(result.file_path).read_text(encoding="utf-8")
        assert content.count("<img") >= 5, f"图集页归档应保留至少 5 张图片: {result.file_path}"


def test_unknown_page(mock_fetcher, monkeypatch):
    """无法识别的页面应进入 unknown 分支，不崩溃。

    通过 mock builder 中的 discover_urls 让队列包含 unknown.html，再 mock classify_page
    强制返回 unknown，验证 manual_review 节点能正确跳过并结束，整个图不崩溃。
    """
    from graph import builder as builder_module

    def _mock_discover_urls_node(state):
        return {
            "nav_nodes": [
                NavNode(
                    gsmc="测试科技有限公司",
                    index="",
                    ywlx1="未知页",
                    ywlx2="无",
                    ywlx3="无",
                    ywlx4="无",
                    url="http://example.com/unknown.html",
                )
            ],
            "url_queue": ["http://example.com/unknown.html"],
            "company_name": "测试科技有限公司",
        }

    def _mock_classify_page_node(state):
        return {
            "current_page": {
                "url": state.get("current_url", ""),
                "page_type": "unknown",
                "next_action": "manual_review_or_extract_content",
                "ywlx1": "未知页",
                "is_news": False,
            }
        }

    monkeypatch.setattr(builder_module, "discover_urls_node", _mock_discover_urls_node)
    monkeypatch.setattr(builder_module, "classify_page_node", _mock_classify_page_node)

    graph = build_graph()
    initial_state = _build_initial_state("http://example.com/unknown.html")
    final_state = graph.invoke(initial_state, config={"recursion_limit": 100})

    task_id = initial_state["task_id"]
    summary = final_state.get("summary", {})
    assert summary.get("task_id") == task_id


def test_build_initial_state_fields(isolated_settings):
    """graph.state.build_initial_state 字段与 AgentState 保持一致。"""
    state = _build_initial_state("http://example.com")
    assert state["task_id"].startswith("test-m9-")
    assert state["user_input"] == "http://example.com"
    assert state["output_dir"] == str(TEST_OUTPUT_DIR)
    assert state["config"]["output"]["root_dir"] == str(TEST_OUTPUT_DIR)


if __name__ == "__main__":
    print("\n=== M9 企业官网全流程集成测试 ===\n")
    pytest.main([__file__, "-v"])
