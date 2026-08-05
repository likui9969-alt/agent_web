"""真实站点 E2E 冒烟测试。

仅在 `-m e2e` 时运行（CI nightly / 手动触发），默认 pytest 不跑。
依赖：
- 真实网络（能访问 example.com）
- DEEPSEEK_API_KEY 环境变量（真实 LLM 调用）
- Playwright 浏览器（仅当 httpx 抓取失败时降级使用）

验证要点：
1. 任务跑通（status == completed）
2. 数量校验通过（count_match == True）
3. 生成 HTML 文件存在且首行含 URL 注释
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from graph.builder import build_graph
from graph.state import build_initial_state

# 固定使用 example.com 作为冒烟站点（稳定、可访问、单页面）
SMOKE_URL = "https://www.example.com"


@pytest.fixture(scope="module")
def _compiled_graph():
    """编译一次图，整个模块复用，节省启动开销。"""
    return build_graph()


def _has_api_key() -> bool:
    """检查是否配置了真实 LLM API key。"""
    return bool(os.getenv("DEEPSEEK_API_KEY"))


@pytest.mark.e2e
def test_smoke_single_page_pipeline(_compiled_graph, tmp_path):
    """冒烟：example.com 单页面全流程跑通。

    覆盖：URL 提取 → 导航发现 → 抓取 → 分类 → 内容提取 → HTML 生成 → 验证 → 汇总。
    """
    if not _has_api_key():
        pytest.skip("DEEPSEEK_API_KEY 未配置，跳过真实 LLM 冒烟测试")

    task_id = "e2e-smoke-test"
    initial_state = build_initial_state(
        task_id=task_id,
        user_input=SMOKE_URL,
        output_dir=str(tmp_path),
    )

    final_state = _compiled_graph.invoke(
        initial_state,
        config={"recursion_limit": 50},
    )

    # 1. 任务有 summary 输出
    summary = final_state.get("summary", {})
    assert summary, "任务未产出 summary"

    # 2. 数量校验通过
    assert summary.get("count_match") is True, (
        f"数量校验失败: summary={summary}"
    )

    # 3. 至少有 1 个成功页面
    results = final_state.get("results", [])
    assert len(results) >= 1, "未生成任何 PageResult"

    # 4. 生成的 HTML 文件存在且首行含 URL 注释
    for result in results:
        result_dict = result if isinstance(result, dict) else result.model_dump()
        file_path = result_dict.get("file_path", "")
        if not file_path:
            continue

        html_file = Path(file_path)
        assert html_file.exists(), f"HTML 文件不存在: {file_path}"

        content = html_file.read_text(encoding="utf-8")
        first_line = content.splitlines()[0] if content else ""
        assert "url" in first_line.lower(), (
            f"首行缺少 url 注释: {first_line}"
        )

    # 5. 无致命错误（failed 计数应为 0，单页站点不应失败）
    db_summary = summary.get("db_summary", {})
    failed_count = db_summary.get("failed", 0)
    assert failed_count == 0, f"有 {failed_count} 个页面失败"


@pytest.mark.e2e
def test_smoke_task_manager_integration(_compiled_graph, tmp_path):
    """冒烟：通过 task_manager 启动任务，验证后台运行机制可用。

    覆盖：task_manager.start_task → 异步执行 → get_status 轮询 → completed。
    """
    if not _has_api_key():
        pytest.skip("DEEPSEEK_API_KEY 未配置，跳过真实 LLM 冒烟测试")

    from services.task_manager import task_manager

    task_id = task_manager.start_task(SMOKE_URL)

    try:
        # 轮询等待完成（最多 120 秒）
        import time
        max_wait = 120
        deadline = time.time() + max_wait
        status_data = {}
        while time.time() < deadline:
            status_data = task_manager.get_status(task_id)
            status = status_data.get("status", "")
            if status in ("completed", "failed", "stopped"):
                break
            time.sleep(2)

        assert status_data.get("status") == "completed", (
            f"任务未完成: {status_data.get('status')}, error={status_data.get('error')}"
        )
    finally:
        # 清理：若任务仍在运行则停止
        task_manager.stop_task(task_id)
