"""页面记录相关 API。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import or_

from api.schemas.api_schemas import PageDetailResponse, PageListItem, PageListResponse
from logger import logger
from models.db import PageRecord, db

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
