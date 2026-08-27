"""抓取任务相关 API。

安全设计：
- 写操作（启动/停止任务）要求 ADMIN_API_KEY 鉴权，避免未授权触发抓取（结合 SSRF 风险）。
- 日志查询的 tail 参数限制上限，防止内存耗尽。
- 批量提交受 max_batch_size 上限约束，避免线程池被一次性撑满。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from api.routes.config import verify_api_key
from api.schemas.api_schemas import (
    BatchRejectedItem,
    BatchStartCrawlRequest,
    BatchStartCrawlResponse,
    StartCrawlRequest,
    TaskLogsResponse,
    TaskResponse,
    TaskStatusResponse,
)
from config import settings
from services.task_manager import task_manager

router = APIRouter(prefix="/api/crawl", tags=["crawl"])


@router.post("/tasks", response_model=TaskResponse, dependencies=[Depends(verify_api_key)])
def start_crawl(payload: StartCrawlRequest) -> TaskResponse:
    """启动新的抓取任务。"""
    try:
        task_id = task_manager.start_task(
            user_input=payload.user_input,
            task_id=payload.task_id,
            force_refresh=payload.force_refresh,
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


@router.post(
    "/tasks/batch",
    response_model=BatchStartCrawlResponse,
    dependencies=[Depends(verify_api_key)],
)
def start_crawl_batch(payload: BatchStartCrawlRequest) -> BatchStartCrawlResponse:
    """批量启动抓取任务。

    - 单次最多 max_batch_size（默认 20）个 URL，防止线程池长期占满
    - 复用 task_manager.start_task，由 ThreadPoolExecutor(max_workers) 自动并行
    - 每个任务独立 task_id，独立进度
    - 部分失败（如 task_id 冲突）不影响其他任务，失败项进入 rejected
    """
    if not payload.user_inputs:
        raise HTTPException(status_code=422, detail="user_inputs 不能为空")
    max_batch = settings.max_batch_size
    if len(payload.user_inputs) > max_batch:
        raise HTTPException(
            status_code=422, detail=f"单次最多 {max_batch} 个任务"
        )

    task_ids = payload.task_ids or [None] * len(payload.user_inputs)
    if len(task_ids) != len(payload.user_inputs):
        raise HTTPException(
            status_code=422, detail="task_ids 长度需与 user_inputs 一致"
        )

    accepted: list[TaskResponse] = []
    rejected: list[BatchRejectedItem] = []
    for idx, (user_input, task_id) in enumerate(zip(payload.user_inputs, task_ids)):
        try:
            new_task_id = task_manager.start_task(
                user_input=user_input,
                task_id=task_id,
                force_refresh=payload.force_refresh,
            )
            status = task_manager.get_status(new_task_id)
            accepted.append(
                TaskResponse(
                    task_id=new_task_id,
                    status=status["status"] if status else "pending",
                    created_at=status["created_at"] if status else None,
                )
            )
        except ValueError as e:
            rejected.append(
                BatchRejectedItem(
                    index=idx, user_input=user_input, reason=str(e)
                )
            )

    return BatchStartCrawlResponse(tasks=accepted, rejected=rejected)


@router.get("/tasks", response_model=list[dict])
def list_tasks() -> list[dict]:
    """列出所有任务（供前端刷新任务列表，替代纯 localStorage）。

    读操作，不强制鉴权（与 GET /tasks/{id} 一致）。
    仅返回 task_id / user_input / status，不含敏感字段。
    """
    return task_manager.list_tasks()


@router.get("/tasks/{task_id}", response_model=TaskStatusResponse)
def get_task_status(task_id: str) -> TaskStatusResponse:
    """查询任务状态与进度。"""
    status = task_manager.get_status(task_id)
    if status is None:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    return TaskStatusResponse(**status)


@router.post("/tasks/{task_id}/stop", response_model=TaskResponse, dependencies=[Depends(verify_api_key)])
def stop_task(task_id: str) -> TaskResponse:
    """请求停止任务。"""
    status = task_manager.get_status(task_id)
    if status is None:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    task_manager.stop_task(task_id)
    updated = task_manager.get_status(task_id)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    return TaskResponse(
        task_id=task_id,
        status=updated["status"],
        created_at=updated["created_at"],
    )


@router.get("/tasks/{task_id}/logs", response_model=TaskLogsResponse)
def get_task_logs(
    task_id: str,
    tail: int = Query(200, ge=1, le=10000, description="返回最后 N 行日志"),
) -> TaskLogsResponse:
    """获取任务相关日志（从全局日志文件中过滤）。"""
    if task_manager.get_status(task_id) is None:
        raise HTTPException(status_code=404, detail=f"任务不存在: {task_id}")
    logs = task_manager.get_logs(task_id, tail=tail)
    return TaskLogsResponse(task_id=task_id, logs=logs)
