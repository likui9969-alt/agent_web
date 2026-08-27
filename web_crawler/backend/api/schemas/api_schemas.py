"""FastAPI 请求/响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class StartCrawlRequest(BaseModel):
    """启动抓取任务请求。"""

    user_input: str = Field(..., description="用户输入，通常为官网 URL 或自然语言描述")
    task_id: str | None = Field(None, description="可选任务 ID，默认自动生成 UUID")
    force_refresh: bool = Field(
        default=False,
        description="强制重抓：忽略数据库已 done/skipped 的断点续爬记录，重新抓取全部页面",
    )


class BatchStartCrawlRequest(BaseModel):
    """批量启动抓取任务请求。"""

    user_inputs: list[str] = Field(..., description="多个公司 URL 或自然语言描述，每项一个任务")
    task_ids: list[str | None] | None = Field(
        None, description="可选任务 ID 列表，长度需与 user_inputs 一致；元素可为 None 表示自动生成"
    )
    force_refresh: bool = Field(
        default=False,
        description="强制重抓：忽略数据库已 done/skipped 的断点续爬记录，重新抓取全部页面",
    )


class BatchRejectedItem(BaseModel):
    """批量提交中被拒绝的项。"""

    index: int
    user_input: str
    reason: str


class BatchStartCrawlResponse(BaseModel):
    """批量启动抓取任务响应。"""

    tasks: list[TaskResponse]
    rejected: list[BatchRejectedItem]


class TaskResponse(BaseModel):
    """任务基本响应。"""

    task_id: str
    status: str
    created_at: datetime | None = None


class TaskStatusResponse(BaseModel):
    """任务状态查询响应。"""

    task_id: str
    status: str  # pending / running / completed / failed / stopping / stopped
    user_input: str = Field("", description="任务原始输入（详情页强制重抓复用）")
    progress: dict[str, int | float] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TaskLogsResponse(BaseModel):
    """任务日志响应。"""

    task_id: str
    logs: list[str]


class PageListItem(BaseModel):
    """页面记录列表项。"""

    id: int
    task_id: str
    url: str
    title: str
    gsmc: str
    ywlx1: str
    ywlx2: str
    ywlx3: str
    ywlx4: str
    status: str
    page_type: str
    file_path: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class PageListResponse(BaseModel):
    """页面记录分页响应。"""

    total: int
    page: int
    page_size: int
    items: list[PageListItem]


class PageDetailResponse(PageListItem):
    """页面记录详情响应。"""

    html: str = ""
    error_msg: str = ""
    source_note: str = ""


class FileTreeItem(BaseModel):
    """文件树节点。"""

    name: str
    path: str
    type: str  # file / directory
    children: list[FileTreeItem] | None = None


class FileTreeResponse(BaseModel):
    """文件树响应。"""

    root: str
    items: list[FileTreeItem]


class ConfigResponse(BaseModel):
    """配置响应。"""

    config: dict[str, Any]


class ConfigUpdateRequest(BaseModel):
    """配置更新请求。"""

    config: dict[str, Any]
