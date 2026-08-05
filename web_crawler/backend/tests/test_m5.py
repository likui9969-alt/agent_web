"""M5 存储与验证自测脚本。

运行方式：
    cd backend
    python tests/test_m5.py
"""

from __future__ import annotations

import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from config import settings
from graph.nodes.generate_html import generate_html_node
from graph.nodes.save_result import save_result_node
from graph.nodes.validate_html import validate_html_node
from graph.state import AgentState
from models.content import ContentBlock, PageResult
from models.db import db

# 测试时使用临时输出目录和数据库
TEST_OUTPUT_DIR = backend_dir / "tests" / "output"
settings._config["output"]["root_dir"] = str(TEST_OUTPUT_DIR)


def make_state(
    page_result: PageResult,
    task_id: str = "test-task-m5",
    original_html: str = "",
) -> AgentState:
    return {
        "task_id": task_id,
        "user_input": page_result.url,
        "root_url": page_result.url,
        "company_name": page_result.gsmc,
        "url_queue": [],
        "processed_urls": [],
        "current_url": page_result.url,
        "current_page": {
            "url": page_result.url,
            "html_content": original_html,
            "page_type": "detail",
            "ywlx1": page_result.ywlx1,
            "source_note": "pc",
        },
        "nav_nodes": [],
        "results": [page_result],
        "output_dir": "",
        "config": {},
        "summary": {},
    }


def test_save_and_validate():
    """测试保存结果和 HTML 验证（含内容一致性）。"""
    original_html = """
    <html><body>
        <nav>首页 | 关于我们</nav>
        <h1>公司简介</h1>
        <p>河南邦农种业有限公司成立于2010年，是一家专注于种子研发、生产和销售的企业。</p>
        <img src="/company.jpg" alt="公司大楼">
        <footer>版权所有</footer>
    </body></html>
    """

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
            ContentBlock(type="paragraph", content="河南邦农种业有限公司成立于2010年，是一家专注于种子研发、生产和销售的企业。"),
            ContentBlock(type="image", src="http://example.com/company.jpg", alt="公司大楼"),
        ],
        extract_status="success",
    )

    state = make_state(page_result, original_html=original_html)

    # 1. 生成 HTML
    result = generate_html_node(state)
    generated = result["results"][-1]
    assert generated.file_path
    assert Path(generated.file_path).exists()
    print(f"✅ HTML 生成正常: {generated.file_path}")

    # 2. 更新 state 并保存结果
    state["results"] = result["results"]
    save_result_node(state)

    record = db.get_page_by_url(page_result.url)
    assert record is not None
    assert record.status == "done"
    assert record.title == "公司简介"
    print("✅ 结果保存到数据库正常")

    # 3. 验证 HTML（带原网页，触发内容一致性验证）
    validate_state = make_state(generated, original_html=original_html)
    validate_state["results"] = [generated]
    result = validate_html_node(validate_state)

    errors = result["summary"].get("validation_errors", [])
    url_errors = [e for e in errors if e["url"] == page_result.url]
    assert len(url_errors) == 0, f"验证不应失败: {url_errors}"
    # 重试路径不含 extract_content，重试结果与首次一致，已彻底移除重试链路
    assert "retry_flag" not in result
    print("✅ HTML 验证通过（含内容一致性）")


def test_validate_detects_relative_image():
    """测试验证节点能检测出相对路径图片。"""
    html_content = """<!-- url：http://example.com/bad.html -->
<!-- 发布时间：2024-03-15 -->
<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>bad</title></head>
<body>
<div class="container">
    <h1 class="page-title">标题</h1>
    <div class="page-meta"><span>发布时间：2024-03-15</span></div>
    <div class="page-content">
        <img src="/relative.jpg">
    </div>
    <div class="page-footer"><p>原文链接</p></div>
</div>
</body>
</html>
"""
    test_file = TEST_OUTPUT_DIR / "bad_validation.html"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(html_content, encoding="utf-8")

    page_result = PageResult(
        gsmc="测试公司",
        title="bad",
        url="http://example.com/bad.html",
        file_path=str(test_file),
        extract_status="success",
    )

    state = make_state(page_result)
    state["results"] = [page_result]
    result = validate_html_node(state)

    errors = result["summary"].get("validation_errors", [])
    url_errors = [e for e in errors if e["url"] == page_result.url]
    assert any(e["rule"] == "absolute_path" for e in url_errors)
    print("✅ 验证节点正确检测出相对路径图片")


def test_validate_detects_missing_content():
    """测试验证节点能检测出生成 HTML 缺少原网页内容。"""
    original_html = """
    <html><body>
        <h1>公司简介</h1>
        <p>河南邦农种业有限公司成立于2010年，是一家专注于种子研发、生产和销售的企业。</p>
        <p>公司总部位于河南省郑州市。</p>
        <img src="/company.jpg" alt="公司大楼">
    </body></html>
    """

    # 生成的 HTML 缺少第二段文字和图片
    generated_html = """<!-- url：http://example.com/missing.html -->
<!-- 发布时间：2024-03-15 -->
<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>missing</title></head>
<body>
<div class="container">
    <h1 class="page-title">公司简介</h1>
    <div class="page-meta"><span>发布时间：2024-03-15</span></div>
    <div class="page-content">
        <p>河南邦农种业有限公司成立于2010年，是一家专注于种子研发、生产和销售的企业。</p>
    </div>
    <div class="page-footer"><p>原文链接：http://example.com/missing.html</p></div>
</div>
</body>
</html>
"""
    test_file = TEST_OUTPUT_DIR / "missing_content.html"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(generated_html, encoding="utf-8")

    page_result = PageResult(
        gsmc="测试公司",
        title="公司简介",
        url="http://example.com/missing.html",
        file_path=str(test_file),
        extract_status="success",
    )

    state = make_state(page_result, original_html=original_html)
    state["results"] = [page_result]
    result = validate_html_node(state)

    errors = result["summary"].get("validation_errors", [])
    url_errors = [e for e in errors if e["url"] == page_result.url]
    assert any(e["rule"] == "text_consistency" for e in url_errors)
    assert any(e["rule"] == "image_consistency" for e in url_errors)
    # 重试链路已彻底移除（重试路径不含 extract_content，会产生重复 _2.html 文件），
    # 错误仍记录到 summary 供前端展示，节点不再返回 retry_flag。
    assert "retry_flag" not in result
    print("✅ 验证节点正确检测出内容缺失")


def test_validate_detects_video_missing():
    """测试 image/video rule 区分：只缺视频时不应误报 image_consistency。"""
    original_html = """
    <html><body>
        <h1>产品展示</h1>
        <img src="http://example.com/product.jpg" alt="产品图">
        <video src="http://example.com/demo.mp4" controls></video>
    </body></html>
    """

    # 生成的 HTML 保留图片，但缺失视频
    generated_html = """<!-- url：http://example.com/product.html -->
<!-- 发布时间：2024-03-15 -->
<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>产品展示</title></head>
<body>
<div class="container">
    <h1 class="page-title">产品展示</h1>
    <div class="page-meta"><span>发布时间：2024-03-15</span></div>
    <div class="page-content">
        <img src="http://example.com/product.jpg" alt="产品图">
    </div>
    <div class="page-footer"><p>原文链接：http://example.com/product.html</p></div>
</div>
</body>
</html>
"""
    test_file = TEST_OUTPUT_DIR / "video_missing.html"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(generated_html, encoding="utf-8")

    page_result = PageResult(
        gsmc="测试公司",
        title="产品展示",
        url="http://example.com/product.html",
        file_path=str(test_file),
        extract_status="success",
    )

    state = make_state(page_result, original_html=original_html)
    state["results"] = [page_result]
    result = validate_html_node(state)

    errors = result["summary"].get("validation_errors", [])
    url_errors = [e for e in errors if e["url"] == page_result.url]
    assert any(e["rule"] == "video_consistency" for e in url_errors), f"应检测到视频缺失: {url_errors}"
    assert not any(e["rule"] == "image_consistency" for e in url_errors), f"不应误报图片缺失: {url_errors}"
    print("✅ image/video rule 区分正确")


def test_validate_detects_text_order_error():
    """测试段落顺序错位检测：生成 HTML 顺序 C→B→A 应触发 text_order。"""
    original_html = """
    <html><body>
        <h1>公司简介</h1>
        <p>段落A：河南邦农种业有限公司成立于2010年。</p>
        <p>段落B：公司总部位于河南省郑州市高新技术产业开发区。</p>
        <p>段落C：主营玉米、小麦、大豆等农作物种子研发与销售。</p>
    </body></html>
    """

    # 生成的 HTML 三段文字都在，但顺序为 C→B→A
    generated_html = """<!-- url：http://example.com/order.html -->
<!-- 发布时间：2024-03-15 -->
<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>公司简介</title></head>
<body>
<div class="container">
    <h1 class="page-title">公司简介</h1>
    <div class="page-meta"><span>发布时间：2024-03-15</span></div>
    <div class="page-content">
        <p>段落C：主营玉米、小麦、大豆等农作物种子研发与销售。</p>
        <p>段落B：公司总部位于河南省郑州市高新技术产业开发区。</p>
        <p>段落A：河南邦农种业有限公司成立于2010年。</p>
    </div>
    <div class="page-footer"><p>原文链接：http://example.com/order.html</p></div>
</div>
</body>
</html>
"""
    test_file = TEST_OUTPUT_DIR / "text_order.html"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(generated_html, encoding="utf-8")

    page_result = PageResult(
        gsmc="测试公司",
        title="公司简介",
        url="http://example.com/order.html",
        file_path=str(test_file),
        extract_status="success",
    )

    state = make_state(page_result, original_html=original_html)
    state["results"] = [page_result]
    result = validate_html_node(state)

    errors = result["summary"].get("validation_errors", [])
    url_errors = [e for e in errors if e["url"] == page_result.url]
    assert any(e["rule"] == "text_order" for e in url_errors), f"应检测到段落顺序错误: {url_errors}"
    assert not any(e["rule"] == "text_consistency" for e in url_errors), f"不应误报文字缺失: {url_errors}"
    print("✅ 段落顺序错位检测正确")


if __name__ == "__main__":
    print("\n=== M5 存储与验证自测 ===\n")
    test_save_and_validate()
    test_validate_detects_relative_image()
    test_validate_detects_missing_content()
    test_validate_detects_video_missing()
    test_validate_detects_text_order_error()
    print("\n=== M5 自测完成 ===")
