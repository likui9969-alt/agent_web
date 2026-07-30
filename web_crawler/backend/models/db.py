"""SQLite 数据库模块。

使用 SQLAlchemy ORM 定义数据模型和 CRUD 操作。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import Integer, String, Text, DateTime, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from config import settings
from logger import logger


class Base(DeclarativeBase):
    pass


class PageRecord(Base):
    """页面处理记录表。"""

    __tablename__ = "pages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(
        String(64), index=True, default=lambda: str(uuid.uuid4())
    )
    gsmc: Mapped[str] = mapped_column(String(255), default="")
    ywlx1: Mapped[str] = mapped_column(String(255), default="")
    ywlx2: Mapped[str] = mapped_column(String(255), default="无")
    ywlx3: Mapped[str] = mapped_column(String(255), default="无")
    ywlx4: Mapped[str] = mapped_column(String(255), default="无")
    riqi: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(500), default="")
    url: Mapped[str] = mapped_column(String(2048), unique=True, index=True, default="")
    html: Mapped[str] = mapped_column(Text, default="")
    file_path: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(
        String(32), default="pending"
    )  # pending / done / failed / skipped
    page_type: Mapped[str] = mapped_column(String(64), default="")
    source_note: Mapped[str] = mapped_column(String(64), default="")
    error_msg: Mapped[str] = mapped_column(Text, default="")
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now(timezone.utc),
        onupdate=datetime.now(timezone.utc),
    )


class Database:
    """数据库管理类。"""

    def __init__(self, db_path: Path | str | None = None):
        self.db_path = Path(db_path) if db_path else settings.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            f"sqlite:///{self.db_path}",
            echo=False,
            connect_args={"check_same_thread": False},
        )
        self.SessionLocal = sessionmaker(bind=self.engine)
        self._init_tables()

    def _init_tables(self) -> None:
        Base.metadata.create_all(self.engine)
        logger.info("数据库初始化完成: {}", self.db_path)

    def get_session(self) -> Session:
        return self.SessionLocal()

    def add_or_update_page(
        self,
        url: str,
        task_id: str,
        gsmc: str = "",
        ywlx1: str = "",
        ywlx2: str = "无",
        ywlx3: str = "无",
        ywlx4: str = "无",
        riqi: str = "",
        title: str = "",
        html: str = "",
        file_path: str = "",
        status: str = "pending",
        page_type: str = "",
        source_note: str = "",
        error_msg: str = "",
    ) -> PageRecord:
        """添加或更新页面记录。"""
        with self.get_session() as session:
            record = session.query(PageRecord).filter_by(url=url).first()
            if record is None:
                record = PageRecord(url=url)
                session.add(record)

            record.task_id = task_id
            record.gsmc = gsmc or record.gsmc
            record.ywlx1 = ywlx1 or record.ywlx1
            record.ywlx2 = ywlx2 or record.ywlx2
            record.ywlx3 = ywlx3 or record.ywlx3
            record.ywlx4 = ywlx4 or record.ywlx4
            record.riqi = riqi or record.riqi
            record.title = title or record.title
            record.html = html or record.html
            record.file_path = file_path or record.file_path
            record.status = status
            record.page_type = page_type or record.page_type
            record.source_note = source_note or record.source_note
            record.error_msg = error_msg or record.error_msg
            record.updated_at = datetime.now(timezone.utc)

            session.commit()
            session.refresh(record)
            logger.debug("页面记录已保存: {}", url)
            return record

    def get_page_by_url(self, url: str) -> PageRecord | None:
        with self.get_session() as session:
            return session.query(PageRecord).filter_by(url=url).first()

    def get_pages_by_task(self, task_id: str) -> list[PageRecord]:
        with self.get_session() as session:
            return (
                session.query(PageRecord)
                .filter_by(task_id=task_id)
                .order_by(PageRecord.created_at)
                .all()
            )

    def get_task_summary(self, task_id: str) -> dict[str, Any]:
        """获取任务统计摘要。"""
        with self.get_session() as session:
            total = session.query(PageRecord).filter_by(task_id=task_id).count()
            done = (
                session.query(PageRecord)
                .filter_by(task_id=task_id, status="done")
                .count()
            )
            failed = (
                session.query(PageRecord)
                .filter_by(task_id=task_id, status="failed")
                .count()
            )
            skipped = (
                session.query(PageRecord)
                .filter_by(task_id=task_id, status="skipped")
                .count()
            )
            pending = (
                session.query(PageRecord)
                .filter_by(task_id=task_id, status="pending")
                .count()
            )
            return {
                "task_id": task_id,
                "total": total,
                "done": done,
                "failed": failed,
                "skipped": skipped,
                "pending": pending,
            }


# 全局默认数据库实例
db = Database()
