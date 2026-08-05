"""post_process 模块单元测试。

覆盖 6 个核心用例：
1. normalize_trailing_slash：尾斜杠归一化
2. dedup_records：URL 去重
3. filter_records：列表页 / 空URL / failed 过滤
4. fill_ywlx_placeholders：ywlx2-4 空值补"无"
5. sort_records：同栏目内 riqi 倒序，不同栏目按 ywlx 正序
6. export_json：端到端导出（含 html 从 file_path 读取）
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from models.content import PageResult
from services.post_process import (
    dedup_records,
    export_json,
    fill_ywlx_placeholders,
    filter_records,
    normalize_trailing_slash,
    sort_records,
)


def _make_result(**overrides) -> PageResult:
    """构造测试用 PageResult。"""
    defaults = {
        "gsmc": "测试公司",
        "ywlx1": "关于我们",
        "ywlx2": "无",
        "ywlx3": "无",
        "ywlx4": "无",
        "url": "http://example.com/about",
        "title": "标题",
        "riqi": "",
        "extract_status": "success",
    }
    defaults.update(overrides)
    return PageResult(**defaults)


# ---------- 1. normalize_trailing_slash ----------

def test_normalize_trailing_slash():
    """尾斜杠归一化：路径尾斜杠去掉，根路径保留，纯域名补 /。"""
    assert normalize_trailing_slash("http://example.com/about/") == "http://example.com/about"
    assert normalize_trailing_slash("http://example.com/about") == "http://example.com/about"
    # 根路径保留
    assert normalize_trailing_slash("http://example.com/") == "http://example.com/"
    # 纯域名补 /
    assert normalize_trailing_slash("http://example.com") == "http://example.com/"
    # 空字符串
    assert normalize_trailing_slash("") == ""
    # 多层路径
    assert normalize_trailing_slash("http://example.com/a/b/c/") == "http://example.com/a/b/c"
    # 保留 query 和 fragment
    assert normalize_trailing_slash("http://example.com/about/?id=1") == "http://example.com/about?id=1"
    # 回归：query 中包含与 path 相同的子串时不应误替换
    assert normalize_trailing_slash("http://example.com/about/?path=/about") == "http://example.com/about?path=/about"
    assert normalize_trailing_slash("http://example.com/news/?ref=/news") == "http://example.com/news?ref=/news"


# ---------- 2. dedup_records ----------

def test_dedup_records():
    """按归一化 URL 去重，保留首次出现的记录。"""
    r1 = _make_result(url="http://example.com/about", title="第一条")
    r2 = _make_result(url="http://example.com/about/", title="第二条")  # 尾斜杠变体
    r3 = _make_result(url="http://example.com/contact", title="第三条")

    result = dedup_records([r1, r2, r3])

    assert len(result) == 2
    assert result[0].title == "第一条"  # 保留首次出现
    assert result[1].title == "第三条"


# ---------- 3. filter_records ----------

def test_filter_records():
    """过滤空 URL、failed 记录、列表/未知页。"""
    records = [
        _make_result(url="http://example.com/a", extract_status="success"),  # 保留
        _make_result(url="", extract_status="success"),  # 过滤：空 URL
        _make_result(url="http://example.com/b", extract_status="failed"),  # 过滤：failed
        _make_result(url="http://example.com/list", extract_status="success"),  # 过滤：列表页
        _make_result(url="http://example.com/unknown", extract_status="success"),  # 过滤：unknown
    ]
    page_types = [
        {"url": "http://example.com/list", "page_type": "list"},
        {"url": "http://example.com/unknown", "page_type": "unknown"},
    ]

    result = filter_records(records, page_types)

    assert len(result) == 1
    assert result[0].url == "http://example.com/a"


# ---------- 4. fill_ywlx_placeholders ----------

def test_fill_ywlx_placeholders():
    """ywlx2-4 空值补'无'，已有值保留。"""
    records = [
        _make_result(ywlx2="", ywlx3="", ywlx4=""),
        _make_result(ywlx2="公司简介", ywlx3="组织架构", ywlx4="无"),
    ]

    result = fill_ywlx_placeholders(records)

    assert result[0].ywlx2 == "无"
    assert result[0].ywlx3 == "无"
    assert result[0].ywlx4 == "无"
    assert result[1].ywlx2 == "公司简介"
    assert result[1].ywlx3 == "组织架构"
    assert result[1].ywlx4 == "无"


# ---------- 5. sort_records ----------

def test_sort_records():
    """排序：同栏目内 riqi 倒序（新→旧），不同栏目按 ywlx1→4 正序，无日期排最后。"""
    records = [
        # 栏目 A，不同日期
        _make_result(ywlx1="A栏目", riqi="2025-01-01", title="A旧"),
        _make_result(ywlx1="A栏目", riqi="2026-03-01", title="A新"),
        _make_result(ywlx1="A栏目", riqi="", title="A无日期"),
        # 栏目 B
        _make_result(ywlx1="B栏目", riqi="2025-06-01", title="B1"),
    ]

    result = sort_records(records)

    # 期望顺序：A新(2026) -> A旧(2025) -> A无日期 -> B1
    assert [r.title for r in result] == ["A新", "A旧", "A无日期", "B1"]


# ---------- 6. export_json 端到端 ----------

def test_export_json(tmp_path: Path):
    """端到端导出：去重 + 过滤 + 补无 + 排序 + html 从 file_path 读取。"""
    # 准备一个临时 HTML 文件
    html_file = tmp_path / "page.html"
    html_file.write_text("<html><body><h1>测试内容</h1></body></html>", encoding="utf-8")

    records = [
        # 列表页 - 应被过滤
        _make_result(
            url="http://example.com/news",
            ywlx1="新闻资讯",
            title="新闻列表",
            file_path="",
        ),
        # 详情页 - 保留（riqi 较新，ywlx3 有值）
        _make_result(
            url="http://example.com/news/1",
            ywlx1="新闻资讯",
            ywlx2="公司新闻",
            ywlx3="公告",
            riqi="2026-01-01",
            title="新闻一",
            file_path=str(html_file),
        ),
        # 详情页 - 保留（riqi 较旧，ywlx3 空 -> 补"无"）
        _make_result(
            url="http://example.com/news/2",
            ywlx1="新闻资讯",
            ywlx2="公司新闻",
            ywlx3="",  # 空值，待补"无"
            riqi="2025-06-01",
            title="新闻二",
            file_path=str(html_file),
        ),
        # 重复记录（与 news/2 同 URL 但尾斜杠不同）
        _make_result(
            url="http://example.com/news/2/",
            ywlx1="新闻资讯",
            title="应被去重",
            file_path="",
        ),
    ]
    page_types = [
        {"url": "http://example.com/news", "page_type": "list"},
    ]

    output_path = export_json(
        records=records,
        page_types=page_types,
        company_name="测试公司",
        output_dir=tmp_path,
    )

    # 文件存在
    assert output_path.exists()
    assert output_path.name == "测试公司.json"

    # 解析内容
    data = json.loads(output_path.read_text(encoding="utf-8"))

    # 应剩 2 条（列表页过滤 1，重复去重 1）
    assert len(data) == 2

    # 同栏目内 riqi 倒序：新闻一(2026) 在前，新闻二(2025) 在后
    # （ywlx3 "公告" < "无" 字典序，稳定排序保留 riqi 倒序）
    assert data[0]["title"] == "新闻一"
    assert data[1]["title"] == "新闻二"

    # ywlx3 空值已补"无"
    assert data[0]["ywlx3"] == "公告"
    assert data[1]["ywlx3"] == "无"

    # html 字段从 file_path 读取
    assert "测试内容" in data[0]["html"]

    # 不应包含 download_link / img_url / img_title 字段
    assert "download_link" not in data[0]
    assert "img_url" not in data[0]
    assert "img_title" not in data[0]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
