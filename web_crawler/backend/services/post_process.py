"""抓取结果后处理与汇总 JSON 导出模块。

职责边界（决策 01_架构决策.md）：
- 抓取节点负责"采"（不改 url_utils / save_result / discover_urls 等既有契约）
- 本模块负责"整"：URL 尾斜杠归一化、去重、过滤、层级补齐、排序、JSON 导出

输出 JSON 字段（按用户决策精简）：
- 去掉 download_link（与 html 100% 冗余）
- 去掉 img_url / img_title（消费方未明确，且与 content_blocks 中 image 块重复）
- html 字段从 PageResult.file_path 读取文件内容
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

from logger import logger
from models.content import PageResult

# 不输出到汇总 JSON 的页面类型（仅用于提取链接，不作为最终记录）
EXCLUDED_PAGE_TYPES = {"list", "list_with_pagination", "unknown"}


def normalize_trailing_slash(url: str) -> str:
    """URL 尾斜杠归一化。

    规则：
    - 路径以 / 结尾且长度 > 1 时去掉尾部斜杠
    - 根路径 / 保留
    - 纯域名（无 path）补 /
    - 空字符串原样返回

    使用 urlunparse 重组，避免 str.replace 在 query 中包含 path 字符串时误替换
    （如 http://example.com/about/?path=/about）。
    """
    if not url:
        return ""

    parsed = urlparse(url)
    path = parsed.path

    if not path:
        # 纯域名，补 /
        return url if url.endswith("/") else url + "/"

    if path == "/":
        return url

    if path.endswith("/") and len(path) > 1:
        new_path = path.rstrip("/")
        # 用 urlunparse 重组，避免误替换 query/fragment 中的相同子串
        return urlunparse((
            parsed.scheme,
            parsed.netloc,
            new_path,
            parsed.params,
            parsed.query,
            parsed.fragment,
        ))

    return url


def _is_excluded_page_type(url: str, page_types: list[dict[str, str]]) -> bool:
    """根据 classify_page 记录判断 URL 是否属于不输出的页面类型。"""
    for pt in page_types:
        if pt.get("url") == url and pt.get("page_type") in EXCLUDED_PAGE_TYPES:
            return True
    return False


def dedup_records(records: list[PageResult]) -> list[PageResult]:
    """按归一化 URL 去重，保留首次出现的记录。

    Args:
        records: PageResult 列表

    Returns:
        去重后的列表，保持原有顺序
    """
    seen: set[str] = set()
    result: list[PageResult] = []
    for record in records:
        key = normalize_trailing_slash(record.url or "")
        if not key:
            continue
        if key in seen:
            logger.debug("去重丢弃重复记录: {}", record.url)
            continue
        seen.add(key)
        result.append(record)
    return result


def filter_records(
    records: list[PageResult],
    page_types: list[dict[str, str]],
) -> list[PageResult]:
    """过滤不应出现在汇总 JSON 中的记录。

    过滤条件：
    - URL 为空
    - extract_status == "failed"
    - page_type 为 list / list_with_pagination / unknown
    """
    result: list[PageResult] = []
    for record in records:
        if not (record.url or "").strip():
            logger.debug("过滤空 URL 记录")
            continue
        if record.extract_status == "failed":
            logger.debug("过滤 failed 记录: {}", record.url)
            continue
        if _is_excluded_page_type(record.url, page_types):
            logger.debug("过滤列表/未知页: {} ({})", record.url, record.extract_status)
            continue
        result.append(record)
    return result


def fill_ywlx_placeholders(records: list[PageResult]) -> list[PageResult]:
    """ywlx2-4 空值补"无"。

    PageResult 默认值已是"无"，但 extract_content 会用 nav_node.get("ywlx3","无")
    拿到空串覆盖默认值，这里统一兜底。
    """
    result = []
    for record in records:
        updated = record.model_copy(update={
            "ywlx2": record.ywlx2 or "无",
            "ywlx3": record.ywlx3 or "无",
            "ywlx4": record.ywlx4 or "无",
        })
        result.append(updated)
    return result


def _sort_key_riqi(record: PageResult) -> str:
    """riqi 排序键：空日期排最后。

    用 riqi 字符串本身排序（ISO 格式可直接字典序比较）。
    空值返回空串，使无日期记录排在升序最前；后续用 reverse=True 倒序，
    会把空串排到最后，正好满足"无日期排最后"。
    """
    return record.riqi or ""


def sort_records(records: list[PageResult]) -> list[PageResult]:
    """排序：同栏目内 riqi 倒序，不同栏目按 ywlx1→ywlx2→ywlx3→ywlx4 正序。

    采用两次稳定排序：
    1. 先按 riqi 倒序（无日期排最后）
    2. 再按 ywlx1→ywlx4 正序

    Python sort 是稳定排序，最终效果：同栏目内 riqi 倒序，不同栏目按字典序聚合。
    """
    # 1. riqi 倒序：reverse=True 使空字符串（无日期）排最后
    sorted_by_riqi = sorted(records, key=_sort_key_riqi, reverse=True)

    # 2. ywlx 正序（稳定排序保留同栏目内 riqi 倒序）
    def ywlx_key(r: PageResult) -> tuple[str, str, str, str]:
        return (
            r.ywlx1 or "",
            r.ywlx2 or "无",
            r.ywlx3 or "无",
            r.ywlx4 or "无",
        )

    return sorted(sorted_by_riqi, key=ywlx_key)


def _read_html_from_file(file_path: str) -> str:
    """从 PageResult.file_path 读取 HTML 文件内容。

    决策：缺口1 方案 A——避免 state 膨胀，不在 PageResult 中冗余存 html。
    """
    if not file_path:
        return ""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        logger.warning("HTML 文件不存在: {}", file_path)
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except OSError as e:
        logger.error("读取 HTML 文件失败: {} - {}", file_path, e)
        return ""


def build_export_record(record: PageResult) -> dict[str, Any]:
    """将单条 PageResult 转为导出 JSON 的字典。

    字段对齐「广东聚石化学股份有限公司.json」参考格式，但去掉：
    - download_link（与 html 100% 冗余，按用户决策精简）
    - img_url / img_title（消费方未明确）
    """
    html_content = _read_html_from_file(record.file_path)
    return {
        "gsmc": record.gsmc or "",
        "index": record.index or "",
        "ywlx1": record.ywlx1 or "",
        "ywlx2": record.ywlx2 or "无",
        "ywlx3": record.ywlx3 or "无",
        "ywlx4": record.ywlx4 or "无",
        "riqi": record.riqi or "",
        "source": record.source or "",
        "author": record.author or "",
        "views": record.views or "",
        "title": record.title or "",
        "title_style": record.title_style or {},
        "url": record.url or "",
        "zdr": record.zdr or "",
        "timestamp": record.timestamp or "",
        "html": html_content,
        "extract_status": record.extract_status or "",
        "source_note": record.source_note or "",
        "file_path": record.file_path or "",
    }


def export_json(
    records: list[PageResult],
    page_types: list[dict[str, str]],
    company_name: str,
    output_dir: str | Path,
) -> Path:
    """主入口：处理 PageResult 列表并写入 {公司名称}.json。

    Returns:
        写入的 JSON 文件路径
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 流水线
    deduped = dedup_records(records)
    filtered = filter_records(deduped, page_types)
    filled = fill_ywlx_placeholders(filtered)
    sorted_records = sort_records(filled)

    # 转换为导出字典
    export_data = [build_export_record(r) for r in sorted_records]

    # 文件名：公司名清洗（与 generate_html._safe_path_part 风格一致）
    safe_name = re.sub(r'[\\/:*?"<>|]', "_", company_name or "unknown_company").strip(" .") or "unknown_company"

    output_path = output_dir / f"{safe_name}.json"

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(export_data, f, ensure_ascii=False, indent=2)

    logger.info(
        "汇总 JSON 导出完成：{} 条记录 -> {}（输入 {}，去重 {}，过滤后 {}）",
        len(export_data),
        output_path,
        len(records),
        len(deduped),
        len(filtered),
    )

    return output_path
