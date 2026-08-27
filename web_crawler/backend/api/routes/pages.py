"""页面记录相关 API。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_

from api.routes.config import verify_api_key
from api.schemas.api_schemas import (
    PageDetailResponse,
    PageListItem,
    PageListResponse,
    TaskResponse,
)
from logger import logger
from models.db import PageRecord, db
from services.task_manager import task_manager

router = APIRouter(prefix="/api/pages", tags=["pages"])


def _record_to_item(record: PageRecord) -> PageListItem:
    return PageListItem(
        id=record.id,
        task_id=record.task_id,
        url=record.url,
        title=record.title,
        gsmc=record.gsmc,
        ywlx1=record.ywlx1,
        ywlx2=record.ywlx2,
        ywlx3=record.ywlx3,
        ywlx4=record.ywlx4,
        status=record.status,
        page_type=record.page_type,
        file_path=record.file_path,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _escape_like(value: str) -> str:
    """转义 LIKE 通配符 % 和 _，以及转义符本身。

    避免用户输入 "50%" 或 "a_b" 被当作通配符匹配。
    """
    return (
        value.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )


@router.get("", response_model=PageListResponse)
def list_pages(
    task_id: str | None = Query(None, description="按任务 ID 筛选"),
    status: str | None = Query(None, description="按状态筛选"),
    q: str | None = Query(None, description="按 URL 或标题模糊搜索"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
) -> PageListResponse:
    """分页查询页面记录。"""
    try:
        with db.get_session() as session:
            query = session.query(PageRecord)
            if task_id:
                query = query.filter(PageRecord.task_id == task_id)
            if status:
                query = query.filter(PageRecord.status == status)
            if q:
                # 转义 LIKE 通配符，使用 escape 指定转义符
                escaped = _escape_like(q)
                like_pattern = f"%{escaped}%"
                query = query.filter(
                    or_(
                        PageRecord.url.ilike(like_pattern, escape="\\"),
                        PageRecord.title.ilike(like_pattern, escape="\\"),
                    )
                )

            total = query.count()
            records = (
                query.order_by(PageRecord.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
                .all()
            )

        return PageListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[_record_to_item(r) for r in records],
        )
    except Exception as e:
        logger.error("查询页面记录失败: {}", e)
        raise HTTPException(status_code=500, detail="数据库查询失败") from e


@router.get("/{page_id}", response_model=PageDetailResponse)
def get_page_detail(page_id: int) -> PageDetailResponse:
    """获取单条页面记录详情。"""
    try:
        with db.get_session() as session:
            record = session.get(PageRecord, page_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"页面记录不存在: {page_id}")
        return PageDetailResponse(
            **_record_to_item(record).model_dump(),
            html=record.html,
            error_msg=record.error_msg,
            source_note=record.source_note,
        )
    except Exception as e:
        logger.error("查询页面详情失败: {} - {}", page_id, e)
        raise HTTPException(status_code=500, detail="数据库查询失败") from e


def _update_status(page_id: int, status: str) -> PageRecord:
    """将页面记录状态改为指定值（T3 审核操作辅助）。"""
    with db.get_session() as session:
        record = session.get(PageRecord, page_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"页面记录不存在: {page_id}")
        record.status = status
        record.error_msg = "人工忽略：标记为跳过"
        session.commit()
        session.refresh(record)
        logger.info("页面记录状态更新: {} -> {}", page_id, status)
        return record


@router.post(
    "/{page_id}/ignore",
    response_model=PageDetailResponse,
    dependencies=[Depends(verify_api_key)],
)
def ignore_page(page_id: int) -> PageDetailResponse:
    """待审核页面：人工忽略，标记为 skipped（不再处理）。"""
    record = _update_status(page_id, "skipped")
    return PageDetailResponse(
        **_record_to_item(record).model_dump(),
        html=record.html,
        error_msg=record.error_msg,
        source_note=record.source_note,
    )


@router.post(
    "/{page_id}/refetch",
    response_model=TaskResponse,
    dependencies=[Depends(verify_api_key)],
)
def refetch_page(page_id: int) -> TaskResponse:
    """待审核页面：强制重抓（force_refresh 单页重跑）。

    以该页 URL 启动新任务，force_refresh=True 忽略 DB 断点记录，
    重新完整走一遍抓取流水线，产出归档到新的公司目录。
    """
    with db.get_session() as session:
        record = session.get(PageRecord, page_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"页面记录不存在: {page_id}")
        target_url = record.url

    if not target_url:
        raise HTTPException(status_code=400, detail="页面记录缺少 URL，无法重抓")

    try:
        new_task_id = task_manager.start_task(
            user_input=target_url,
            force_refresh=True,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e

    status = task_manager.get_status(new_task_id)
    if status is None:
        raise HTTPException(status_code=500, detail="重抓任务启动后无法获取状态")
    return TaskResponse(
        task_id=new_task_id,
        status=status["status"],
        created_at=status["created_at"],
    )
