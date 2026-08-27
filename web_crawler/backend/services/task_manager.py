"""任务管理服务。

负责在后台线程中运行 LangGraph 抓取流水线，并维护任务状态。
"""

from __future__ import annotations

import json
import threading
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Self

from config import settings
from logger import logger
from models.db import db

# 注意：T4b — 不在此处 import graph.builder / graph.state。
# 它们依赖 langgraph/langchain，全链 import 约 8s；服务启动只加载 API 层，
# 首次任务时再惰性加载（见 _run_task），实现"服务就绪快、首任务稍慢"。

# 每任务内存日志环形缓冲上限（条）
TASK_LOG_BUFFER_SIZE = 1000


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
    # 强制重抓：忽略数据库 done/skipped 断点记录，全量重新抓取
    force_refresh: bool = False
    # 内存日志环形缓冲：任务线程产生的日志（deque 线程安全 append），
    # get_logs 直接读快照，避免每次轮询全量扫描日志文件
    logs: deque[str] = field(default_factory=lambda: deque(maxlen=TASK_LOG_BUFFER_SIZE))

    def touch(self) -> None:
        self.updated_at = datetime.now(timezone.utc)


# LangGraph 递归上限：每页约消耗 5-7 个 superstep，默认 25 只够 ~4 页即崩溃
# （2026-08-24 线上实测 CSDN 任务 "Recursion limit of 25 reached"）。
# 500 可支撑约 80-100 页的站点；超大会掩盖死循环，勿盲目调高。
GRAPH_RECURSION_LIMIT = 500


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

    def start_task(
        self,
        user_input: str,
        task_id: str | None = None,
        force_refresh: bool = False,
    ) -> str:
        """启动一个新任务并返回 task_id。

        若传入的 task_id 已有运行中/排队中的任务，直接返回原任务 ID；
        若 task_id 已存在且已完成/失败/停止，则抛出 ValueError，避免覆盖历史结果。
        force_refresh=True 时忽略数据库断点记录，全量重抓。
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
            task.force_refresh = force_refresh
            self._tasks[task_id] = task
            # T2c：任务落 SQLite，服务重启不丢（首条记录即持久化）
            try:
                db.save_task(
                    task_id=task_id,
                    user_input=user_input,
                    status="pending",
                    force_refresh=force_refresh,
                )
            except Exception as e:
                logger.warning("任务记录持久化失败: {} - {}", task_id, e)

        self._executor.submit(self._run_task, task)
        logger.info("任务已启动: {} - {}", task_id, user_input)
        return task_id

    def _run_task(self, task: Task) -> None:
        """在后台线程中运行抓取图。"""
        with self._lock:
            task.status = "running"
            task.touch()
            try:
                db.save_task(
                    task_id=task.task_id,
                    user_input=task.user_input,
                    status="running",
                    force_refresh=task.force_refresh,
                )
            except Exception as e:
                logger.warning("任务状态持久化失败: {} - {}", task.task_id, e)

        # 注册按线程过滤的 loguru sink：本任务线程（graph.invoke 单线程执行）
        # 产生的日志全部 append 进任务的内存环形缓冲，get_logs 免全文件扫描
        thread_id = threading.get_ident()

        def _sink(message) -> None:
            task.logs.append(str(message).rstrip())

        handler_id = logger.add(
            _sink,
            filter=lambda record, tid=thread_id: record["thread"].id == tid,
        )

        try:
            # T4b 惰性导入：graph.builder 依赖 langgraph/langchain（import ~8s），
            # 首次任务时才加载，服务启动只导入 API 层（~2s）
            from graph.builder import build_graph
            from graph.state import build_initial_state

            graph = build_graph()
            initial_state = build_initial_state(
                task_id=task.task_id,
                user_input=task.user_input,
                force_refresh=task.force_refresh,
            )
            final_state = graph.invoke(
                initial_state,
                config={"recursion_limit": GRAPH_RECURSION_LIMIT},
            )
            summary = final_state.get("summary", {})

            with self._lock:
                task.result = dict(summary)
                task.status = "stopped" if task.stopped else "completed"
                task.touch()
            logger.info("任务结束: {} - {}", task.task_id, task.status)
            try:
                db.save_task(
                    task_id=task.task_id,
                    user_input=task.user_input,
                    status=task.status,
                    force_refresh=task.force_refresh,
                    result=task.result,
                )
            except Exception as e:
                logger.warning("任务结果持久化失败: {} - {}", task.task_id, e)
        except Exception as e:
            logger.error("任务执行失败: {} - {}", task.task_id, e)
            with self._lock:
                task.status = "failed"
                task.error = str(e)
                task.touch()
            try:
                db.save_task(
                    task_id=task.task_id,
                    user_input=task.user_input,
                    status="failed",
                    force_refresh=task.force_refresh,
                    error=str(e),
                )
            except Exception as e2:
                logger.warning("任务失败状态持久化失败: {} - {}", task.task_id, e2)
        finally:
            logger.remove(handler_id)

    def get_status(self, task_id: str) -> dict[str, Any] | None:
        """获取任务状态与进度。

        T2c：内存任务优先；重启后内存丢失，回退查询 SQLite 任务表。
        """
        with self._lock:
            task = self._tasks.get(task_id)
            if task is not None:
                snapshot = {
                    "task_id": task.task_id,
                    "status": task.status,
                    # T2a：任务详情页"强制重抓"需要原始输入，随状态返回
                    "user_input": task.user_input,
                    "result": task.result,
                    "error": task.error,
                    "created_at": task.created_at,
                    "updated_at": task.updated_at,
                }
            else:
                # 重启后回退 DB 持久化记录
                record = db.get_task_record(task_id)
                if record is None:
                    return None
                snapshot = {
                    "task_id": record.task_id,
                    "status": record.status,
                    "user_input": record.user_input,
                    "result": json.loads(record.result) if record.result else None,
                    "error": record.error or None,
                    "created_at": record.created_at,
                    "updated_at": record.updated_at,
                }

        db_summary = {"total": 0, "done": 0, "failed": 0, "skipped": 0, "pending": 0, "pending_review": 0}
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
            try:
                db.save_task(
                    task_id=task.task_id,
                    user_input=task.user_input,
                    status="stopping",
                    force_refresh=task.force_refresh,
                )
            except Exception as e:
                logger.warning("任务停止状态持久化失败: {} - {}", task.task_id, e)

        logger.info("任务停止请求已接收: {}", task_id)
        return True

    def get_logs(self, task_id: str, tail: int = 200) -> list[str]:
        """读取任务日志：优先内存环形缓冲（任务线程产生），回退扫描日志文件。

        服务重启后内存缓冲丢失，此时回退到旧的文件过滤逻辑。
        """
        with self._lock:
            task = self._tasks.get(task_id)
            if task is not None and task.logs:
                lines = list(task.logs)
                return lines[-tail:] if tail else lines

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
        """列出所有任务的状态摘要（供删除端点校验是否运行中）。

        T2c：改查 SQLite 任务表——服务重启后历史任务仍可见
        （运行中的已被标记 interrupted，不复活线程）。
        保持返回字段 {task_id / user_input / status} 与既有测试约定一致。
        """
        try:
            records = db.list_task_records(limit=200)
            return [
                {
                    "task_id": r.task_id,
                    "user_input": r.user_input,
                    "status": r.status,
                }
                for r in records
            ]
        except Exception as e:
            logger.warning("查询任务记录失败，回退内存列表: {}", e)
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
