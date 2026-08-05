"""任务管理服务。

负责在后台线程中运行 LangGraph 抓取流水线，并维护任务状态。
"""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Self

from config import settings
from graph.builder import build_graph
from graph.state import build_initial_state
from logger import logger
from models.db import db


@dataclass
class Task:
    """单个抓取任务的状态。"""

    task_id: str
    user_input: str
    status: str = "pending"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    stopped: bool = False
    result: dict[str, Any] | None = None
    error: str | None = None

    def touch(self) -> None:
        self.updated_at = datetime.now(timezone.utc)


class TaskManager:
    """抓取任务管理器（单例）。"""

    _instance: TaskManager | None = None

    def __new__(cls) -> Self:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._tasks: dict[str, Task] = {}
            cls._instance._lock = threading.RLock()
            cls._instance._executor = ThreadPoolExecutor(
                max_workers=settings.max_workers,
                thread_name_prefix="crawler-",
            )
        return cls._instance

    def start_task(self, user_input: str, task_id: str | None = None) -> str:
        """启动一个新任务并返回 task_id。

        若传入的 task_id 已有运行中/排队中的任务，直接返回原任务 ID；
        若 task_id 已存在且已完成/失败/停止，则抛出 ValueError，避免覆盖历史结果。
        """
        with self._lock:
            task_id = task_id or str(uuid.uuid4())
            if task_id in self._tasks:
                existing = self._tasks[task_id]
                if existing.status in ("running", "pending"):
                    return task_id
                raise ValueError(
                    f"task_id {task_id} 已存在且状态为 {existing.status}，请使用新 task_id"
                )

            task = Task(task_id=task_id, user_input=user_input)
            self._tasks[task_id] = task

        self._executor.submit(self._run_task, task)
        logger.info("任务已启动: {} - {}", task_id, user_input)
        return task_id

    def _run_task(self, task: Task) -> None:
        """在后台线程中运行抓取图。"""
        with self._lock:
            task.status = "running"
            task.touch()

        try:
            graph = build_graph()
            initial_state = build_initial_state(
                task_id=task.task_id,
                user_input=task.user_input,
            )
            final_state = graph.invoke(initial_state)
            summary = final_state.get("summary", {})

            with self._lock:
                task.result = dict(summary)
                task.status = "stopped" if task.stopped else "completed"
                task.touch()
            logger.info("任务结束: {} - {}", task.task_id, task.status)
        except Exception as e:
            logger.error("任务执行失败: {} - {}", task.task_id, e)
            with self._lock:
                task.status = "failed"
                task.error = str(e)
                task.touch()

    def get_status(self, task_id: str) -> dict[str, Any] | None:
        """获取任务状态与进度。"""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return None
            snapshot = {
                "task_id": task.task_id,
                "status": task.status,
                "result": task.result,
                "error": task.error,
                "created_at": task.created_at,
                "updated_at": task.updated_at,
            }

        db_summary = {"total": 0, "done": 0, "failed": 0, "skipped": 0, "pending": 0}
        try:
            db_summary.update(db.get_task_summary(task_id))
        except Exception as e:
            logger.warning("查询任务数据库摘要失败: {} - {}", task_id, e)

        total = db_summary.get("total", 0) or 0
        completed = (
            db_summary.get("done", 0)
            + db_summary.get("failed", 0)
            + db_summary.get("skipped", 0)
        )
        progress_percent = (
            100
            if snapshot["status"] in ("completed", "stopped", "failed")
            else ((completed / total * 100) if total else 0)
        )

        return {
            **snapshot,
            "progress": {
                "total": total,
                "completed": completed,
                "percent": round(progress_percent, 2),
            },
        }

    def stop_task(self, task_id: str) -> bool:
        """请求停止任务。"""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return False
            if task.status in ("completed", "failed", "stopped"):
                return False
            task.stopped = True
            task.status = "stopping"
            task.touch()

        logger.info("任务停止请求已接收: {}", task_id)
        return True

    def get_logs(self, task_id: str, tail: int = 200) -> list[str]:
        """读取日志文件中与任务相关的最近行。"""
        log_file = settings.log_file
        if not log_file.exists():
            return []
        try:
            text = log_file.read_text(encoding="utf-8")
            lines = [line.rstrip() for line in text.splitlines() if task_id in line]
            return lines[-tail:] if tail else lines
        except Exception as e:
            logger.warning("读取任务日志失败: {} - {}", task_id, e)
            return []

    def list_tasks(self) -> list[dict[str, Any]]:
        """列出所有任务的状态摘要（供删除端点校验是否运行中）。"""
        with self._lock:
            return [
                {
                    "task_id": t.task_id,
                    "user_input": t.user_input,
                    "status": t.status,
                }
                for t in self._tasks.values()
            ]

    def has_running_tasks(self) -> bool:
        """是否存在运行中/排队中/停止中的任务。"""
        with self._lock:
            return any(
                t.status in ("running", "pending", "stopping")
                for t in self._tasks.values()
            )


# 全局任务管理器实例
task_manager = TaskManager()
