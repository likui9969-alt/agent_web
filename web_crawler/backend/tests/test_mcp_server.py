"""MCP Server 单元测试。

覆盖三个工具的直接调用（不经 stdio 协议）：
- crawl_site：mock task_manager + db
- extract_content：mock 提取助手
- query_archive：mock db

运行方式：
    cd backend
    python tests/test_mcp_server.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

import mcp_server  # noqa: E402


# ──────────────────────────────────────────────────────────────────────────
# crawl_site
# ──────────────────────────────────────────────────────────────────────────

def test_crawl_site_wait_false_returns_immediately():
    """wait=False 时立即返回 task_id 不等待。"""
    with patch.object(mcp_server.task_manager, "start_task", return_value="task-1"), \
         patch.object(mcp_server.task_manager, "get_status") as mock_status:
        mock_status.return_value = {"status": "pending"}

        result = mcp_server.crawl_site("https://www.example.com", wait=False)

    assert result["task_id"] == "task-1"
    assert result["status"] == "pending"
    assert "后台启动" in result["note"]


def test_crawl_site_wait_true_blocks_until_completed():
    """wait=True 时轮询直到任务完成，返回 summary 与 pages。"""
    running_status = {"status": "running", "progress": {"total": 10, "completed": 3, "percent": 30}, "error": None, "result": None}
    done_status = {"status": "completed", "progress": {"total": 10, "completed": 10, "percent": 100}, "error": None, "result": {"total": 10}}

    fake_page = MagicMock()
    fake_page.id = 1
    fake_page.task_id = "task-1"
    fake_page.gsmc = "示例公司"
    fake_page.ywlx1 = "新闻"
    fake_page.ywlx2 = "无"
    fake_page.ywlx3 = "无"
    fake_page.ywlx4 = "无"
    fake_page.riqi = "2026-01-01"
    fake_page.title = "示例标题"
    fake_page.url = "https://www.example.com/news/1"
    fake_page.status = "done"
    fake_page.page_type = "detail"
    fake_page.source_note = ""
    fake_page.error_msg = ""
    fake_page.created_at = None

    with patch.object(mcp_server.task_manager, "start_task", return_value="task-1"), \
         patch.object(mcp_server.task_manager, "get_status", side_effect=[running_status, running_status, done_status, done_status]), \
         patch.object(mcp_server.db, "get_pages_by_task", return_value=[fake_page]):
        result = mcp_server.crawl_site("https://www.example.com", wait=True, timeout_seconds=5)

    assert result["status"] == "completed"
    assert result["summary"] == {"total": 10}
    assert len(result["pages"]) == 1
    assert result["pages"][0]["title"] == "示例标题"
    assert result["pages"][0]["url"] == "https://www.example.com/news/1"


def test_crawl_site_empty_url_raises():
    """空 URL 抛出 ValueError。"""
    try:
        mcp_server.crawl_site("", wait=False)
        assert False, "应抛出 ValueError"
    except ValueError:
        pass


# ──────────────────────────────────────────────────────────────────────────
# extract_content
# ──────────────────────────────────────────────────────────────────────────

def test_extract_content_reuses_llm_extraction():
    """use_llm=True 时走 LLM 提取并返回结构化字段。"""
    mock_output = MagicMock()
    mock_output.title = "标题"
    mock_output.riqi = "2026-08-13"
    mock_output.source = ""
    mock_output.author = ""
    mock_output.extract_status = "success"
    mock_output.content_blocks = [{"type": "paragraph", "content": "正文"}]

    with patch("graph.nodes.extract_content._extract_with_llm", return_value=mock_output) as mock_llm, \
         patch("graph.nodes.extract_content._extract_with_rules") as mock_rules, \
         patch("mcp_server.settings") as mock_settings:
        mock_settings.llm_api_key = "fake-key"
        result = mcp_server.extract_content("<html><body><h1>标题</h1></body></html>", url="https://example.com")

    mock_llm.assert_called_once()
    mock_rules.assert_not_called()
    assert result["title"] == "标题"
    assert result["extract_status"] == "success"
    assert result["content_blocks"] == [{"type": "paragraph", "content": "正文"}]


def test_extract_content_falls_back_to_rules_on_llm_failure():
    """LLM 失败时回退到规则提取。"""
    mock_output = MagicMock()
    mock_output.title = "规则标题"
    mock_output.riqi = ""
    mock_output.source = ""
    mock_output.author = ""
    mock_output.extract_status = "success"
    mock_output.content_blocks = []

    with patch("graph.nodes.extract_content._extract_with_llm", side_effect=RuntimeError("LLM 不可用")), \
         patch("graph.nodes.extract_content._extract_with_rules", return_value=mock_output) as mock_rules, \
         patch("mcp_server.settings") as mock_settings:
        mock_settings.llm_api_key = "fake-key"
        result = mcp_server.extract_content("<html><body>内容</body></html>", url="https://example.com")

    mock_rules.assert_called_once()
    assert result["title"] == "规则标题"


def test_extract_content_rules_only_without_llm():
    """use_llm=False 或无 key 时只用规则。"""
    mock_output = MagicMock()
    mock_output.title = "规则标题"
    mock_output.riqi = ""
    mock_output.source = ""
    mock_output.author = ""
    mock_output.extract_status = "failed"
    mock_output.content_blocks = []

    with patch("graph.nodes.extract_content._extract_with_rules", return_value=mock_output) as mock_rules, \
         patch("graph.nodes.extract_content._extract_with_llm") as mock_llm, \
         patch("mcp_server.settings") as mock_settings:
        mock_settings.llm_api_key = ""
        result = mcp_server.extract_content("<html>内容</html>", use_llm=True)

    mock_rules.assert_called_once()
    mock_llm.assert_not_called()
    assert result["extract_status"] == "failed"


def test_extract_content_empty_html_raises():
    """空 HTML 抛出 ValueError。"""
    try:
        mcp_server.extract_content("", url="https://example.com")
        assert False, "应抛出 ValueError"
    except ValueError:
        pass


# ──────────────────────────────────────────────────────────────────────────
# query_archive
# ──────────────────────────────────────────────────────────────────────────

def test_query_archive_returns_records():
    """按条件查询归档并返回序列化记录。"""
    fake_record = MagicMock()
    fake_record.id = 1
    fake_record.task_id = "task-1"
    fake_record.gsmc = "示例公司"
    fake_record.ywlx1 = "关于"
    fake_record.ywlx2 = "无"
    fake_record.ywlx3 = "无"
    fake_record.ywlx4 = "无"
    fake_record.riqi = ""
    fake_record.title = "公司简介"
    fake_record.url = "https://www.example.com/about"
    fake_record.status = "done"
    fake_record.page_type = "detail"
    fake_record.source_note = ""
    fake_record.error_msg = ""
    fake_record.created_at = None

    mock_session = MagicMock()
    mock_query = MagicMock()
    mock_session.query.return_value = mock_query
    mock_query.filter.return_value = mock_query
    mock_query.order_by.return_value = mock_query
    mock_query.limit.return_value = mock_query
    mock_query.count.return_value = 1
    mock_query.all.return_value = [fake_record]

    with patch.object(mcp_server.db, "get_session") as mock_get_session:
        mock_get_session.return_value.__enter__.return_value = mock_session
        result = mcp_server.query_archive(company="示例公司")

    assert result["total"] == 1
    assert result["items"][0]["title"] == "公司简介"
    assert result["items"][0]["status"] == "done"


def test_query_archive_limit_clamped():
    """limit 超过 200 时被钳制。"""
    mock_session = MagicMock()
    mock_query = MagicMock()
    mock_session.query.return_value = mock_query
    mock_query.filter.return_value = mock_query
    mock_query.order_by.return_value = mock_query
    mock_query.limit.return_value = mock_query
    mock_query.count.return_value = 0
    mock_query.all.return_value = []

    with patch.object(mcp_server.db, "get_session") as mock_get_session:
        mock_get_session.return_value.__enter__.return_value = mock_session
        result = mcp_server.query_archive(limit=999)

    assert result["total"] == 0
    mock_query.limit.assert_called_with(200)


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-v"]))
