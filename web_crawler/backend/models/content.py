"""内容数据结构模型。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ContentBlock(BaseModel):
    """正文内容块。"""

    type: str = Field(default="paragraph", description="类型")
    content: str = Field(default="", description="文本内容")
    src: str = Field(default="", description="图片/视频 URL")
    alt: str = Field(default="", description="图片 alt")
    caption: str = Field(default="", description="图片/视频说明")
    headers: list[str] = Field(default_factory=list, description="表格表头")
    rows: list[list[str]] = Field(default_factory=list, description="表格行")
    form_html: str = Field(default="", description="表单 HTML")
    style_hint: str = Field(default="normal", description="样式提示")
    style: dict[str, str] = Field(default_factory=dict, description="样式字典")


class PageResult(BaseModel):
    """单个页面的提取结果。"""

    gsmc: str = Field(default="", description="公司名称")
    index: str = Field(default="", description="编号")
    ywlx1: str = Field(default="", description="一级栏目")
    ywlx2: str = Field(default="无", description="二级栏目")
    ywlx3: str = Field(default="无", description="三级栏目")
    ywlx4: str = Field(default="无", description="四级栏目")
    riqi: str = Field(default="", description="发文日期")
    source: str = Field(default="", description="来源")
    author: str = Field(default="", description="作者")
    views: str = Field(default="", description="浏览量")
    title: str = Field(default="", description="文章标题")
    title_style: dict[str, str] = Field(default_factory=dict, description="标题样式字典")
    url: str = Field(default="", description="页面 URL")
    zdr: str = Field(default="", description="重点人")
    timestamp: str = Field(default="", description="时间戳")
    download_link: str = Field(default="", description="下载链接")
    content_blocks: list[ContentBlock] = Field(default_factory=list, description="正文内容块")
    extract_status: str = Field(default="failed", description="提取状态")
    error_msg: str = Field(default="", description="错误信息（降级/失败时）")
    source_note: str = Field(default="", description="来源备注 pc/wechat_accessible/wechat_unavailable")
    file_path: str = Field(default="", description="生成的 HTML 文件路径")
