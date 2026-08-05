"""export_json_node 节点单元测试。

覆盖节点本身的 state 交互边界，区别于 test_post_process.py 的端到端测试：
- 空 results -> export_path 为空串
- 空 output_dir -> export_path 为空串
- 正常输入（PageResult 列表）-> export_path 写入文件
- dict 形态记录兼容
- 混杂 dict/PageResult 形态
- 异常输入（未知类型）跳过且不崩溃
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from graph.nodes.export_json import export_json_node
from models.content import PageResult


def _make_state(**overrides) -> dict:
    """构造测试用 AgentState 字典。"""
    defaults = {
        "task_id": "test-task",
        "company_name": "测试公司",
        "output_dir": "",
        "results": [],
        "page_types": [],
    }
    defaults.update(overrides)
    return defaults


def _make_result(**overrides) -> PageResult:
    """构造测试用 PageResult。"""
    defaults = {
        "gsmc": "测试公司",
        "ywlx1": "关于我们",
        "ywlx2": "无",
        "ywlx3": "无",
        "ywlx4": "无",
        "url": "http://example.com/about",
        "title": "公司简介",
        "riqi": "2026-01-01",
        "extract_status": "success",
    }
    defaults.update(overrides)
    return PageResult(**defaults)


# ---------- 1. 空 results ----------

def test_empty_results(tmp_path: Path):
    """results 为空时应跳过导出，export_path 为空串，不抛异常。"""
    state = _make_state(output_dir=str(tmp_path), results=[])
    result = export_json_node(state)
    assert result == {"export_path": ""}
    # 不应生成任何文件
    assert not list(tmp_path.glob("*.json"))


# ---------- 2. 空 output_dir ----------

def test_empty_output_dir(tmp_path: Path):
    """output_dir 为空时应报错并返回空 export_path。"""
    records = [_make_result(url="http://example.com/a")]
    state = _make_state(output_dir="", results=records)
    result = export_json_node(state)
    assert result == {"export_path": ""}


# ---------- 3. 正常 PageResult 列表 ----------

def test_normal_page_result_list(tmp_path: Path):
    """正常 PageResult 列表应导出 JSON 文件，export_path 写回 state。"""
    html_file = tmp_path / "page.html"
    html_file.write_text("<html><body><h1>内容</h1></body></html>", encoding="utf-8")

    records = [
        _make_result(
            url="http://example.com/about",
            title="关于我们",
            file_path=str(html_file),
        ),
        _make_result(
            url="http://example.com/contact",
            title="联系我们",
            file_path=str(html_file),
        ),
    ]
    state = _make_state(output_dir=str(tmp_path), results=records, company_name="测试公司")

    result = export_json_node(state)

    export_path = result["export_path"]
    assert export_path
    assert Path(export_path).exists()
    assert Path(export_path).name == "测试公司.json"

    data = json.loads(Path(export_path).read_text(encoding="utf-8"))
    assert len(data) == 2
    # html 字段从 file_path 读取
    assert "内容" in data[0]["html"]


# ---------- 4. dict 形态兼容 ----------

def test_dict_form_records(tmp_path: Path):
    """dict 形态记录应被正确解析为 PageResult 后导出。"""
    html_file = tmp_path / "page.html"
    html_file.write_text("<html><body>正文</body></html>", encoding="utf-8")

    records = [
        {
            "gsmc": "测试公司",
            "ywlx1": "新闻",
            "ywlx2": "无",
            "ywlx3": "无",
            "ywlx4": "无",
            "url": "http://example.com/news/1",
            "title": "新闻一",
            "riqi": "2026-01-01",
            "extract_status": "success",
            "file_path": str(html_file),
        },
    ]
    state = _make_state(output_dir=str(tmp_path), results=records, company_name="测试公司")

    result = export_json_node(state)
    export_path = result["export_path"]
    assert Path(export_path).exists()

    data = json.loads(Path(export_path).read_text(encoding="utf-8"))
    assert len(data) == 1
    assert data[0]["title"] == "新闻一"
    assert "正文" in data[0]["html"]


# ---------- 5. 混杂 dict / PageResult 形态 ----------

def test_mixed_record_forms(tmp_path: Path):
    """dict 与 PageResult 混杂时应全部处理，不抛异常。"""
    html_file = tmp_path / "page.html"
    html_file.write_text("<html><body>正文</body></html>", encoding="utf-8")

    records = [
        _make_result(url="http://example.com/a", title="A", file_path=str(html_file)),
        {
            "url": "http://example.com/b",
            "title": "B",
            "extract_status": "success",
            "file_path": str(html_file),
        },
    ]
    state = _make_state(output_dir=str(tmp_path), results=records, company_name="测试公司")

    result = export_json_node(state)
    export_path = result["export_path"]
    assert Path(export_path).exists()

    data = json.loads(Path(export_path).read_text(encoding="utf-8"))
    assert len(data) == 2
    titles = {d["title"] for d in data}
    assert titles == {"A", "B"}


# ---------- 6. 异常输入跳过 ----------

def test_invalid_records_skipped(tmp_path: Path):
    """未知类型记录和不合法 dict 应被跳过，不崩溃。"""
    html_file = tmp_path / "page.html"
    html_file.write_text("<html><body>正文</body></html>", encoding="utf-8")

    records = [
        _make_result(url="http://example.com/valid", title="有效", file_path=str(html_file)),
        "not_a_dict_or_page_result",  # 未知类型
        {"url": "http://example.com/invalid", "nonexistent_field": "xxx"},  # 不合法 dict
        42,  # 数字
    ]
    state = _make_state(output_dir=str(tmp_path), results=records, company_name="测试公司")

    # 不应抛异常
    result = export_json_node(state)
    export_path = result["export_path"]

    # 应只导出 1 条有效记录
    data = json.loads(Path(export_path).read_text(encoding="utf-8"))
    assert len(data) == 1
    assert data[0]["title"] == "有效"


# ---------- 7. company_name 缺失兜底 ----------

def test_missing_company_name(tmp_path: Path):
    """company_name 为空时应兜底为 'unknown_company'，不抛异常。"""
    html_file = tmp_path / "page.html"
    html_file.write_text("<html><body>正文</body></html>", encoding="utf-8")

    records = [_make_result(file_path=str(html_file))]
    state = _make_state(output_dir=str(tmp_path), results=records, company_name="")

    result = export_json_node(state)
    export_path = result["export_path"]
    assert Path(export_path).name == "unknown_company.json"


# ---------- 8. JSON 写入公司聚合目录 ----------

def test_export_json_writes_to_company_aggregated_dir(tmp_path: Path):
    """JSON 应写入 state.output_dir（公司聚合目录），与公司 HTML 顶层目录一致。"""
    html_file = tmp_path / "page.html"
    html_file.write_text("<html><body>正文</body></html>", encoding="utf-8")

    company_output_dir = tmp_path / "outputs" / "测试公司"
    company_output_dir.mkdir(parents=True, exist_ok=True)

    records = [_make_result(file_path=str(html_file))]
    state = _make_state(
        output_dir=str(company_output_dir),
        results=records,
        company_name="测试公司",
    )

    result = export_json_node(state)
    export_path = Path(result["export_path"])

    assert export_path.parent == company_output_dir
    assert export_path.name == "测试公司.json"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
