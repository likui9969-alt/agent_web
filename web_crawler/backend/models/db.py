"""SQLite 数据库模块。

使用 SQLAlchemy ORM 定义数据模型和 CRUD 操作。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from config import settings
from logger import logger


class Base(DeclarativeBase):
    pass


class TaskRecord(Base):
    """任务记录表（T2c：SQLite 持久化，服务重启不丢任务）。

    status 取值：pending / running / stopping / completed / failed / stopped /
    interrupted（启动时将上次运行中的历史任务标记为此，线程不复活）。
    """

    __tablename__ = "tasks"

    task_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_input: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="pending")
    force_refresh: Mapped[bool] = mapped_column(Boolean, default=False)
    # summary JSON 字符串（可空）
    result: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now(timezone.utc),
        onupdate=datetime.now(timezone.utc),
    )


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
        # 开启 WAL 模式，允许并发读写，避免多线程 "database is locked"
        from sqlalchemy import event

        @event.listens_for(self.engine, "connect")
        def _set_wal(dbapi_conn, _):
            try:
                cursor = dbapi_conn.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=5000")
                cursor.close()
            except Exception:
                pass

        self.SessionLocal = sessionmaker(bind=self.engine)
        self._init_tables()

    def _init_tables(self) -> None:
        Base.metadata.create_all(self.engine)
        logger.info("数据库初始化完成: {}", self.db_path)

    def get_session(self) -> Session:
        return self.SessionLocal()

    # ---------- 任务持久化（T2c） ----------

    def save_task(
        self,
        task_id: str,
        user_input: str,
        status: str,
        force_refresh: bool = False,
        result: dict[str, Any] | None = None,
        error: str = "",
    ) -> None:
        """upsert 任务记录（每次状态变更调用，频率低：开始/结束/异常/停止）。"""
        with self.get_session() as session:
            record = session.get(TaskRecord, task_id)
            if record is None:
                record = TaskRecord(task_id=task_id)
                session.add(record)
            record.user_input = user_input
            record.status = status
            record.force_refresh = bool(force_refresh)
            if result is not None:
                record.result = json.dumps(result, ensure_ascii=False, default=str)
            if error:
                record.error = error
            record.updated_at = datetime.now(timezone.utc)
            session.commit()

    def get_task_record(self, task_id: str) -> TaskRecord | None:
        """查询单条任务记录。"""
        with self.get_session() as session:
            return session.get(TaskRecord, task_id)

    def list_task_records(self, limit: int = 200) -> list[TaskRecord]:
        """按创建时间倒序列出任务记录。"""
        with self.get_session() as session:
            return (
                session.query(TaskRecord)
                .order_by(TaskRecord.created_at.desc())
                .limit(limit)
                .all()
            )

    def mark_interrupted_tasks(self) -> int:
        """启动时把上次运行中/排队中的任务标记为 interrupted（线程不复活）。"""
        with self.get_session() as session:
            count = (
                session.query(TaskRecord)
                .filter(TaskRecord.status.in_(["pending", "running", "stopping"]))
                .update(
                    {
                        TaskRecord.status: "interrupted",
                        TaskRecord.error: "服务重启，任务中断",
                        TaskRecord.updated_at: datetime.now(timezone.utc),
                    },
                    synchronize_session=False,
                )
            )
            session.commit()
            if count:
                logger.warning("已标记 {} 个中断任务为 interrupted", count)
        return count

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

    def get_pages_by_urls(self, urls: list[str]) -> dict[str, PageRecord]:
        """批量查询多个 URL 的页面记录，返回 url -> PageRecord 映射。

        用于避免循环内逐条查询导致的 N+1 问题。
        """
        if not urls:
            return {}
        with self.get_session() as session:
            records = (
                session.query(PageRecord).filter(PageRecord.url.in_(urls)).all()
            )
            return {r.url: r for r in records}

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
            pending_review = (
                session.query(PageRecord)
                .filter_by(task_id=task_id, status="pending_review")
                .count()
            )
            return {
                "task_id": task_id,
                "total": total,
                "done": done,
                "failed": failed,
                "skipped": skipped,
                "pending": pending,
                # T3：待人工审核（unknown 页面不再直接 skipped，转人工决定）
                "pending_review": pending_review,
            }

    def delete_by_company(self, company_name: str) -> int:
        """删除指定公司名的所有页面记录。

        Args:
            company_name: 公司名（gsmc 字段精确匹配）

        Returns:
            被删除的记录数
        """
        if not company_name:
            return 0
        with self.get_session() as session:
            deleted = (
                session.query(PageRecord)
                .filter(PageRecord.gsmc == company_name)
                .delete(synchronize_session=False)
            )
            session.commit()
            logger.info("已删除公司页面记录: {} - {} 条", company_name, deleted)
            return deleted

    def delete_all(self) -> int:
        """清空所有页面记录（高危）。

        Returns:
            被删除的记录数
        """
        with self.get_session() as session:
            deleted = session.query(PageRecord).delete(synchronize_session=False)
            session.commit()
            logger.warning("已清空全部页面记录: {} 条", deleted)
            return deleted


# 全局默认数据库实例
db = Database()
