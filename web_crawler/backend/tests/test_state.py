"""graph.state 模块单元测试。

覆盖 build_initial_state 的 output_dir 聚合逻辑：
- 默认按 company_name 构造 output_dir = output_root_dir/{company_name}
- 显式传入 output_dir 时尊重显式值
- 公司名含非法字符时安全化
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from config import Config
from graph.state import _safe_path_part, build_initial_state


@pytest.fixture
def isolated_settings(tmp_path: Path, monkeypatch):
    """临时替换 graph.state.settings，避免污染实际输出目录。"""
    test_settings = Config({
        "output": {"root_dir": str(tmp_path / "outputs")},
        "llm": {"provider": "openai", "model": "gpt-4o", "api_key": ""},
    })
    monkeypatch.setattr("graph.state.settings", test_settings)
    yield test_settings


def test_safe_path_part():
    """路径片段安全化：过滤非法字符和路径穿越关键字。"""
    assert _safe_path_part("测试公司") == "测试公司"
    assert _safe_path_part("A/B") == "A_B"
    assert _safe_path_part("A\\B") == "A_B"
    assert _safe_path_part("A:B") == "A_B"
    assert _safe_path_part("A..B") == "A_B"
    assert _safe_path_part("  trim  ") == "__trim__"
    assert _safe_path_part("") == "unknown"


def test_build_initial_state_default_output_dir(isolated_settings):
    """默认 output_dir 为 output_root_dir / company_name。"""
    state = build_initial_state(
        task_id="t1",
        user_input="http://example.com",
        company_name="测试公司",
    )
    expected_suffix = str(Path(isolated_settings.output_root_dir) / "测试公司")
    assert state["output_dir"].endswith("测试公司")
    assert state["output_dir"].endswith(expected_suffix)
    assert state["company_name"] == "测试公司"


def test_build_initial_state_explicit_output_dir(isolated_settings):
    """显式传入 output_dir 时尊重显式值，不再追加公司名。"""
    explicit_dir = str(Path(isolated_settings.output_root_dir) / "custom_dir")
    state = build_initial_state(
        task_id="t2",
        user_input="http://example.com",
        company_name="测试公司",
        output_dir=explicit_dir,
    )
    assert state["output_dir"] == explicit_dir


def test_build_initial_state_company_name_fallback(isolated_settings):
    """company_name 为空时兜底为 unknown_company，output_dir 也同步。"""
    state = build_initial_state(
        task_id="t3",
        user_input="http://example.com",
        company_name="",
    )
    assert state["company_name"] == "unknown_company"
    assert state["output_dir"].endswith("unknown_company")


def test_build_initial_state_company_name_with_spaces(isolated_settings):
    """公司名含空格时安全化，output_dir 使用安全化后的名字。"""
    state = build_initial_state(
        task_id="t4",
        user_input="http://example.com",
        company_name="广东 聚石化学",
    )
    assert state["company_name"] == "广东 聚石化学"  # state 中保留原值
    assert state["output_dir"].endswith("广东_聚石化学")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
