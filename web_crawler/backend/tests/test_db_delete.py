"""Database 删除方法单元测试。

覆盖：
- delete_by_company：按公司名删除，返回删除条数，未匹配返回 0
- delete_all：清空全部，返回删除条数
- 空公司名安全返回 0
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from models.db import Database


@pytest.fixture
def isolated_db(tmp_path: Path):
    """使用临时数据库，测试完自动清理。"""
    db_path = tmp_path / "test_delete.db"
    db = Database(db_path)
    yield db


def _add_page(db: Database, url: str, gsmc: str = "测试公司", status: str = "done") -> None:
    db.add_or_update_page(
        url=url,
        task_id="t1",
        gsmc=gsmc,
        title=f"页面-{url}",
        status=status,
    )


def test_delete_by_company(isolated_db: Database):
    """按公司名删除，应删除该公司所有记录，保留其他公司。"""
    _add_page(isolated_db, "http://a.com/1", gsmc="公司A")
    _add_page(isolated_db, "http://a.com/2", gsmc="公司A")
    _add_page(isolated_db, "http://b.com/1", gsmc="公司B")

    deleted = isolated_db.delete_by_company("公司A")
    assert deleted == 2

    # 公司B 应保留
    pages = isolated_db.get_pages_by_task("t1")
    assert len(pages) == 1
    assert pages[0].gsmc == "公司B"


def test_delete_by_company_no_match(isolated_db: Database):
    """未匹配公司名返回 0，不抛异常。"""
    _add_page(isolated_db, "http://a.com/1", gsmc="公司A")
    deleted = isolated_db.delete_by_company("不存在的公司")
    assert deleted == 0


def test_delete_by_company_empty_name(isolated_db: Database):
    """空公司名安全返回 0。"""
    _add_page(isolated_db, "http://a.com/1", gsmc="公司A")
    deleted = isolated_db.delete_by_company("")
    assert deleted == 0


def test_delete_all(isolated_db: Database):
    """清空全部记录。"""
    _add_page(isolated_db, "http://a.com/1", gsmc="公司A")
    _add_page(isolated_db, "http://b.com/1", gsmc="公司B")
    _add_page(isolated_db, "http://b.com/2", gsmc="公司B")

    deleted = isolated_db.delete_all()
    assert deleted == 3

    # 应全部清空
    pages = isolated_db.get_pages_by_task("t1")
    assert len(pages) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
