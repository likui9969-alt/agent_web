"""文件服务相关 API。"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse

from api.schemas.api_schemas import FileTreeItem, FileTreeResponse
from config import settings


router = APIRouter(prefix="/api/files", tags=["files"])


def _resolve_path(relative_path: str) -> Path:
    """将相对路径解析为输出目录下的绝对路径，并拦截路径穿越。"""
    base_dir = settings.output_root_dir.resolve()
    target = (base_dir / relative_path.lstrip("/\\")).resolve()
    # 确保目标路径在 base_dir 之内
    try:
        target.relative_to(base_dir)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="非法路径") from exc
    return target


def _build_tree(directory: Path, relative_to: Path) -> list[FileTreeItem]:
    """递归构建目录树。"""
    items: list[FileTreeItem] = []
    if not directory.exists() or not directory.is_dir():
        return items

    try:
        entries = sorted(directory.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
    except OSError:
        return items

    for entry in entries:
        rel_path = entry.relative_to(relative_to).as_posix()
        if entry.is_dir():
            children = _build_tree(entry, relative_to)
            items.append(
                FileTreeItem(
                    name=entry.name,
                    path=rel_path,
                    type="directory",
                    children=children,
                )
            )
        else:
            items.append(
                FileTreeItem(
                    name=entry.name,
                    path=rel_path,
                    type="file",
                )
            )
    return items


@router.get("/tree", response_model=FileTreeResponse)
def get_file_tree(path: str = Query("", description="相对输出根目录的路径")) -> FileTreeResponse:
    """获取输出目录文件树。"""
    target = _resolve_path(path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="路径不存在")
    if not target.is_dir():
        raise HTTPException(status_code=400, detail="该路径不是目录")

    base_dir = settings.output_root_dir.resolve()
    items = _build_tree(target, base_dir)
    return FileTreeResponse(root=str(base_dir), items=items)


@router.get("/preview")
def preview_file(path: str = Query(..., description="相对输出根目录的文件路径")) -> PlainTextResponse:
    """预览文本/HTML 文件内容。"""
    target = _resolve_path(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    try:
        content = target.read_text(encoding="utf-8")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取文件失败: {e}") from e
    return PlainTextResponse(content=content)


@router.get("/download")
def download_file(path: str = Query(..., description="相对输出根目录的文件路径")) -> FileResponse:
    """下载文件。"""
    target = _resolve_path(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(
        path=str(target),
        filename=target.name,
        media_type="application/octet-stream",
    )


@router.get("/download_archive")
def download_archive(
    path: str = Query("", description="相对输出根目录的目录路径，空字符串表示根目录"),
) -> StreamingResponse:
    """打包目录为 zip 下载。

    支持下载整个输出目录或任意子目录，流式写入避免内存爆炸。
    """
    import io
    import zipfile

    target = _resolve_path(path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="路径不存在")
    if not target.is_dir():
        raise HTTPException(status_code=400, detail="该路径不是目录")

    base_dir = settings.output_root_dir.resolve()
    rel = target.relative_to(base_dir).as_posix() if target != base_dir else "output"
    zip_name = rel.replace("/", "_") or "output"

    def build_zip():
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for file_path in target.rglob("*"):
                if file_path.is_file():
                    arcname = file_path.relative_to(target).as_posix()
                    zf.write(file_path, arcname)
        buf.seek(0)
        while True:
            chunk = buf.read(65536)
            if not chunk:
                break
            yield chunk

    return StreamingResponse(
        build_zip(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_name}.zip"'},
    )
