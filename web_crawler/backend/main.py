"""企业官网网页抓取器入口。

提供两种启动方式：
1. FastAPI 服务：供 Vue 前端调用（默认，uvicorn main:app）。
2. 命令行模式：python main.py --input "https://example.com"。
"""

from __future__ import annotations

from dotenv import load_dotenv

load_dotenv()

import argparse
import json
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes.config import router as config_router
from api.routes.crawl import router as crawl_router
from api.routes.files import router as files_router
from api.routes.pages import router as pages_router
from config import load_config, settings
from logger import logger
from models.db import db

# 注意：T4b — 不在模块级 import graph.builder / graph.state。
# 它们依赖 langgraph/langchain（import ~8s），服务启动只加载 API 层，
# CLI 任务内惰性加载（见 run_cli）。

@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """T2c：启动时将上次运行中/排队中的历史任务标记为 interrupted。

    不复活线程（进程已死），但保留记录可见、可强制重跑。
    """
    try:
        count = db.mark_interrupted_tasks()
        if count:
            logger.info("已将 {} 个中断任务标记为 interrupted", count)
    except Exception as e:
        logger.warning("标记中断任务失败: {}", e)
    yield


# FastAPI 应用实例
app = FastAPI(
    title="企业官网网页抓取与标准化 HTML 生成",
    description="LangGraph 驱动的企业官网内容抓取后端 API",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS：默认只允许 Vue 开发服务器，生产环境通过环境变量 CORS_ORIGINS 配置
_cors_origins_env = os.getenv("CORS_ORIGINS", "http://localhost:5173")
ALLOWED_ORIGINS = [origin.strip() for origin in _cors_origins_env.split(",") if origin.strip()]

# CORS 规范禁止 allow_origins=["*"] 与 allow_credentials=True 同时使用。
# 若配置为通配符，则关闭 credentials 以避免浏览器拒绝请求。
_is_wildcard = ALLOWED_ORIGINS == ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=not _is_wildcard,
    allow_methods=["GET", "POST", "DELETE", "PUT", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key"],
)

# 注册路由
app.include_router(crawl_router)
app.include_router(pages_router)
app.include_router(files_router)
app.include_router(config_router)

# 生产环境：挂载前端构建产物（frontend/dist），实现单容器前后端一体部署
# 开发环境（无 dist）时跳过，仍走 Vite dev server + 代理
from pathlib import Path

_frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _frontend_dist.exists():
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=str(_frontend_dist), html=True), name="frontend")


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(description="企业官网网页抓取与标准化 HTML 生成")
    parser.add_argument(
        "--input",
        default=None,
        help="用户输入，通常为官网 URL 或包含官网 URL 的自然语言描述",
    )
    parser.add_argument(
        "--task-id",
        default=None,
        help="任务 ID，默认自动生成 UUID",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="强制重抓：忽略数据库已 done/skipped 的断点续爬记录，重新抓取全部页面",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="自定义配置文件路径（YAML），默认使用 backend/config.yaml",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="FastAPI 服务监听地址，默认 127.0.0.1（生产部署需显式指定 0.0.0.0）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="FastAPI 服务监听端口，默认 8000",
    )
    return parser.parse_args()


def run_cli(args: argparse.Namespace) -> None:
    """命令行模式：直接运行一次抓取任务。"""
    if args.config:
        settings._config = load_config(args.config)

    task_id = args.task_id or str(uuid.uuid4())

    # T4b 惰性导入：graph.builder 依赖 langgraph/langchain（import ~8s）
    from graph.builder import build_graph
    from graph.state import AgentState, build_initial_state

    initial_state: AgentState = build_initial_state(
        task_id=task_id,
        user_input=args.input,
        force_refresh=args.force,
    )

    graph = build_graph()
    from services.task_manager import GRAPH_RECURSION_LIMIT

    final_state = graph.invoke(
        initial_state,
        config={"recursion_limit": GRAPH_RECURSION_LIMIT},
    )

    summary = final_state.get("summary", {})
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))


def main() -> None:
    """入口：有 --input 则走 CLI，否则启动 FastAPI 服务。"""
    args = parse_args()
    if args.input:
        run_cli(args)
    else:
        import uvicorn
        # 直接传 app 对象，避免字符串形式导致模块级代码二次执行产生重复实例
        uvicorn.run(app, host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
