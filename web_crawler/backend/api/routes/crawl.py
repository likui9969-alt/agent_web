"""抓取任务相关 API。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api.schemas.api_schemas import (
    StartCrawlRequest,
    TaskLogsResponse,
    TaskResponse,
    TaskStatusResponse,
)
from services.task_manager import task_manager


router = APIRouter(prefix="/api/crawl", tags=["crawl"])


@router.post("/tasks", response_model=TaskResponse)
def start_crawl(payload: StartCrawlRequest) -> TaskResponse:
    """启动新的抓取任务。"""
    try:
        task_id = task_manager.start_task(
            user_input=payload.user_input,
            task_id=payload.task_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e

    status = task_manager.get_status(task_id)
    if status is None:
        raise HTTPException(status_code=500, detail="任务启动后无法获取状态")
    return TaskResponse(
        task_id=task_id,
        status=status["status"],
        created_at=status["created_at"],
    )


@router.get("/tasks/{task_id}", response_model=TaskStatusResponse)
def get_task_status(task_id: str) -> TaskStatusResponse:
    """查询任务状态与进度。"""
    status = task_manager.get_status(task_id)
    if status is None:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    return TaskStatusResponse(**status)


@router.post("/tasks/{task_id}/stop", response_model=TaskResponse)
def stop_task(task_id: str) -> TaskResponse:
    """请求停止任务。"""
    status = task_manager.get_status(task_id)
    if status is None:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    task_manager.stop_task(task_id)
    updated = task_manager.get_status(task_id)
    return TaskResponse(
        task_id=task_id,
        status=updated["status"],
        created_at=updated["created_at"],
    )


@router.get("/tasks/{task_id}/logs", response_model=TaskLogsResponse)
def get_task_logs(task_id: str, tail: int = 200) -> TaskLogsResponse:
    """获取任务相关日志（从全局日志文件中过滤）。"""
    if task_manager.get_status(task_id) is None:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    logs = task_manager.get_logs(task_id, tail=tail)
    return TaskLogsResponse(task_id=task_id, logs=logs)
