"""M4 内容提取、清洗、HTML 生成自测脚本。

运行方式：
    cd backend
    python tests/test_m4.py
"""

from __future__ import annotations

import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from graph.nodes.clean_content import clean_content_node
from graph.nodes.extract_content import extract_content_node
from graph.nodes.extract_detail_links import extract_detail_links_node
from graph.nodes.extract_picture_links import extract_picture_links_node
from graph.nodes.generate_html import generate_html_node
from graph.nodes.trace_pagination import trace_pagination_node
from config import settings
from graph.state import AgentState
from models.content import ContentBlock, PageResult

# 测试时使用临时输出目录，避免写入真实输出目录
TEST_OUTPUT_DIR = backend_dir / "tests" / "output"
settings._config["output"]["root_dir"] = str(TEST_OUTPUT_DIR)


def make_state(
    html: str,
    url: str,
    page_type: str = "detail",
    ywlx1: str = "关于我们",
    is_news: bool = False,
) -> AgentState:
    return {
        "user_input": url,
        "root_url": url,
        "task_id": "test-task-m4",
        "company_name": "测试公司",
        "url_queue": [url],
        "processed_urls": [],
        "current_url": url,
        "current_page": {
            "url": url,
            "html_content": html,
            "page_type": page_type,
            "ywlx1": ywlx1,
            "is_news": is_news,
            "source_note": "pc",
        },
        "nav_nodes": [
            {
                "gsmc": "测试公司",
                "ywlx1": ywlx1,
                "ywlx2": "公司简介",
                "ywlx3": "无",
                "ywlx4": "无",
                "url": url,
            }
        ],
        "results": [],
        "output_dir": "",
        "config": {},
        "summary": {},
    }


def test_extract_content():
    """测试正文提取。"""
    html = """
    <html><body>
        <h1>公司简介</h1>
        <p>河南邦农种业有限公司成立于2010年，是一家专注于种子研发、生产和销售的企业。</p>
        <p>公司总部位于河南省郑州市，拥有先进的种子加工设备和完善的质检体系。</p>
        <img src="/about/company.jpg" alt="公司大楼">
        <time>2024-03-15</time>
    </body></html>
    """
    state = make_state(html, "http://example.com/about.html")
    result = extract_content_node(state)

    assert "results" in result
    assert len(result["results"]) == 1
    page_result = result["results"][0]
    assert page_result.title == "公司简介"
    assert len(page_result.content_blocks) >= 2
    print(f"✅ 正文提取正常: title={page_result.title}, blocks={len(page_result.content_blocks)}")


def test_extract_detail_links():
    """测试详情链接提取。"""
    html = """
    <html><body>
        <h1>新闻中心</h1>
        <ul>
            <li><a href="/news/1.html">新闻标题一</a></li>
            <li><a href="/news/2.html">新闻标题二</a></li>
            <li><a href="/news/3.html">新闻标题三</a></li>
            <li><a href="/news/4.html">新闻标题四</a></li>
            <li><a href="/news/5.html">新闻标题五</a></li>
        </ul>
    </body></html>
    """
    state = make_state(html, "http://example.com/news.html", page_type="list", ywlx1="新闻中心", is_news=True)
    result = extract_detail_links_node(state)

    assert len(result["url_queue"]) > 1
    print(f"✅ 详情链接提取正常: {len(result['url_queue'])} 个 URL")


def test_trace_pagination():
    """测试分页链接提取（新闻栏目应不提取）。"""
    html = """
    <html><body>
        <h1>产品中心</h1>
        <div class="pagination">
            <a href="/product?page=1">1</a>
            <a href="/product?page=2">2</a>
            <a href="/product?page=3">3</a>
        </div>
    </body></html>
    """
    # 非新闻栏目，应提取分页
    state = make_state(html, "http://example.com/product.html", page_type="list_with_pagination", ywlx1="产品中心")
    result = trace_pagination_node(state)
    assert len(result["url_queue"]) > 1
    print(f"✅ 非新闻分页提取正常: {len(result['url_queue'])} 个 URL")

    # 新闻栏目，应不提取分页
    state_news = make_state(html, "http://example.com/news.html", page_type="list_with_pagination", ywlx1="新闻中心", is_news=True)
    result_news = trace_pagination_node(state_news)
    assert len(result_news["url_queue"]) == 1
    print("✅ 新闻栏目分页限制正常: 只取当前页")


def test_clean_content():
    """测试内容清洗。"""
    page_result = PageResult(
        title="测试标题",
        url="http://example.com/test.html",
        content_blocks=[
            ContentBlock(type="heading", content="测试标题"),
            ContentBlock(type="paragraph", content="第一段内容。"),
            ContentBlock(type="image", src="http://example.com/a.jpg", alt="图片1"),
            ContentBlock(type="image", src="http://example.com/a.jpg", alt="图片1重复"),
            ContentBlock(type="paragraph", content=""),
        ],
        extract_status="success",
    )
    state = {
        "results": [page_result],
    }
    result = clean_content_node(state)
    cleaned = result["results"][0]

    assert len(cleaned.content_blocks) == 3  # heading + paragraph + image（去重+空块删除）
    print(f"✅ 内容清洗正常: {len(cleaned.content_blocks)} 个有效块")


def test_generate_html():
    """测试 HTML 生成。"""
    page_result = PageResult(
        gsmc="测试公司",
        ywlx1="关于我们",
        ywlx2="公司简介",
        title="公司简介",
        url="http://example.com/about.html",
        riqi="2024-03-15",
        source="官网",
        author="管理员",
        content_blocks=[
            ContentBlock(type="heading", content="公司简介"),
            ContentBlock(type="paragraph", content="河南邦农种业有限公司成立于2010年。"),
            ContentBlock(type="image", src="http://example.com/company.jpg", alt="公司大楼"),
        ],
        extract_status="success",
    )
    state = {
        "results": [page_result],
    }
    result = generate_html_node(state)
    generated = result["results"][0]

    assert generated.file_path
    assert Path(generated.file_path).exists()
    content = Path(generated.file_path).read_text(encoding="utf-8")
    assert "<!-- url：http://example.com/about.html -->" in content
    assert "<!-- 发布时间：2024-03-15 -->" in content
    assert "河南邦农种业有限公司成立于2010年" in content
    print(f"✅ HTML 生成正常: {generated.file_path}")


if __name__ == "__main__":
    print("\n=== M4 内容提取、清洗、HTML 生成自测 ===\n")
    test_extract_content()
    test_extract_detail_links()
    test_trace_pagination()
    test_clean_content()
    test_generate_html()
    print("\n=== M4 自测完成 ===")
