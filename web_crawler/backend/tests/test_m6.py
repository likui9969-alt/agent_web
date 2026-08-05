"""M6 LangGraph 全图集成测试。

通过 monkeypatch 替换真实网络抓取，验证从 URL 输入到任务摘要的完整流程。
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from config import settings
from graph.builder import build_graph
from graph.state import AgentState
from models.db import Database, db
from tools.fetcher import FetchResult, fetcher

# 测试使用独立输出目录和数据库
TEST_OUTPUT_DIR = backend_dir / "tests" / "output_m6"
TEST_DB_PATH = TEST_OUTPUT_DIR / "test_m6.db"

settings._config["output"]["root_dir"] = str(TEST_OUTPUT_DIR)
settings._config["llm"]["api_key"] = ""

# 替换全局 db 实例为测试数据库
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink(missing_ok=True)
test_db = Database(TEST_DB_PATH)
db.engine = test_db.engine
db.SessionLocal = test_db.SessionLocal
db.db_path = test_db.db_path


FIXED_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>测试公司官网</title>
</head>
<body>
    <h1>关于我们</h1>
    <p>河南邦农种业有限公司成立于2010年，是一家专注于种子研发、生产和销售的企业。</p>
    <p>公司总部位于河南省郑州市高新技术产业开发区。</p>
    <p>主营玉米、小麦、大豆等农作物种子的研发与销售。</p>
</body>
</html>
"""


def _mock_fetch(
    url: str,
    use_js: bool = False,
    retry: int | None = None,
    custom_headers: dict[str, str] | None = None,
) -> FetchResult:
    """Mock 抓取：无论请求哪个 URL，都返回固定 HTML。"""
    return FetchResult(
        url=url,
        html=FIXED_HTML,
        method="mock",
        status="success",
        title="测试公司官网",
    )


def _build_initial_state(user_input: str) -> AgentState:
    task_id = f"test-m6-{uuid.uuid4().hex[:8]}"
    return {
        "task_id": task_id,
        "user_input": user_input,
        "root_url": "",
        "company_name": "",
        "url_queue": [],
        "processed_urls": [],
        "current_url": "",
        "current_page": {},
        "nav_nodes": [],
        "results": [],
        "output_dir": str(TEST_OUTPUT_DIR),
        "config": settings.to_dict(),
        "summary": {},
    }


def test_full_graph_pipeline():
    """测试完整图流程：从 URL 输入到生成 HTML 与任务摘要。"""
    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch
    try:
        graph = build_graph()
        initial_state = _build_initial_state("http://example.com")
        final_state = graph.invoke(initial_state)

        task_id = initial_state["task_id"]

        # 1. 任务摘要存在
        summary = final_state.get("summary", {})
        assert summary, "任务结束后应生成 summary"
        assert summary.get("task_id") == task_id

        # 2. 数据库中存在记录
        db_summary = db.get_task_summary(task_id)
        assert db_summary["total"] >= 1, f"数据库中应至少有一条记录: {db_summary}"
        assert db_summary["done"] >= 1, f"应至少有一条 done 记录: {db_summary}"

        # 3. 结果列表非空且包含文件路径
        results = final_state.get("results", [])
        assert len(results) >= 1, "应至少有一个 PageResult"
        last_result = results[-1]
        assert last_result.file_path, "生成结果应包含 file_path"
        assert Path(last_result.file_path).exists(), f"HTML 文件应存在: {last_result.file_path}"

        # 4. 数量校验通过
        assert summary.get("count_match") is True, f"数量校验应通过: {summary}"

        print(f"✅ M6 全图集成测试通过：task_id={task_id}, done={db_summary['done']}")
    finally:
        fetcher.fetch = original_fetch


def test_validation_error_no_retry():
    """测试 validate_html 检测到错误后不重试，直接进入下一个 URL。

    重试路径（prepare_retry → clean_content → generate_html）不含 extract_content，
    重试结果与首次一致，只会产生重复 _2.html 文件且浪费 LLM token，已彻底移除重试链路。
    本测试验证：验证错误仍记录到 summary.validation_errors，且流程正常结束。
    """
    bad_original = """<!DOCTYPE html>
<html><body>
    <h1>缺失内容</h1>
    <p>这是一段原网页有但生成 HTML 中没有的文字。</p>
</body></html>
"""

    def _mock_fetch_bad(
        url: str,
        use_js: bool = False,
        retry: int | None = None,
        custom_headers: dict[str, str] | None = None,
    ) -> FetchResult:
        return FetchResult(
            url=url,
            html=bad_original,
            method="mock",
            status="success",
            title="缺失内容",
        )

    # 让内容提取节点返回空内容块，制造生成 HTML 缺少原文文字的场景
    from graph.nodes import extract_content as extract_content_module

    original_extract_rules = extract_content_module._extract_with_rules

    def _bad_extract_rules(
        page_url: str,
        ywlx1: str,
        ywlx2: str,
        ywlx3: str,
        ywlx4: str,
        html_content: str,
    ):
        # 只返回标题块，不返回正文段落，使生成 HTML 缺少原网页段落
        return extract_content_module.ExtractContentOutput(
            title="缺失内容",
            content_blocks=[{"type": "heading", "content": "缺失内容"}],
            extract_status="success",
        )

    original_fetch = fetcher.fetch
    fetcher.fetch = _mock_fetch_bad
    extract_content_module._extract_with_rules = _bad_extract_rules
    try:
        graph = build_graph()
        initial_state = _build_initial_state("http://example.com/bad")
        final_state = graph.invoke(initial_state)

        summary = final_state.get("summary", {})
        errors = summary.get("validation_errors", [])
        # 至少存在一处内容一致性错误，错误被记录供前端展示
        assert any(
            e["rule"] == "text_consistency" for e in errors
        ), f"应存在内容一致性错误: {errors}"

        # 重试链路已移除，最终状态不应出现 retry_flag
        assert "retry_flag" not in final_state, "不应再返回 retry_flag"

        print("✅ 验证错误不重试测试通过")
    finally:
        fetcher.fetch = original_fetch
        extract_content_module._extract_with_rules = original_extract_rules


if __name__ == "__main__":
    print("\n=== M6 LangGraph 全图集成测试 ===\n")
    test_full_graph_pipeline()
    test_validation_error_no_retry()
    print("\n=== M6 测试完成 ===")
