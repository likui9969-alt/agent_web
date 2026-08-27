# 企业官网网页抓取与标准化 HTML 生成

> 基于 LangGraph + FastAPI + Vue 3 的企业官网内容标准化归档工具。

[![CI](https://github.com/likui9969-alt/agent_web/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/likui9969-alt/agent_web/actions/workflows/ci.yml)
[![Lint](https://img.shields.io/badge/lint-ruff-black?logo=python)](https://github.com/likui9969-alt/agent_web/actions/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/tests-119_py_49_vue-brightgreen?logo=pytest)](https://github.com/likui9969-alt/agent_web/actions/workflows/ci.yml)

## 演示

> 演示视频待录制：`docker compose up` → 输入官网 URL → 查看进度/日志（含 Agent 决策来源）→ 浏览归档 HTML。

## 功能概述

- 输入企业官网 URL，自动发现站内有效页面。
- 按 6 种页面类型分类：单页、列表、分页列表、详情、图集、未知。
- 提取正文内容并清洗，生成标准化 HTML5 文件。
- 图片/视频保留原始绝对 URL，不下载到本地。
- 输出文件按面包屑层级归档，并写入 SQLite 数据库。
- 提供 Vue 3 前端操作界面：启动任务、查看进度、浏览页面记录、下载文件。
- 基于 LangGraph 的 20 节点抓取流水线，三个关键决策点（站点架构 / 反爬 / 内容质量）由 LLM Agent 承担，LLM 不可用时**受控降级到规则兜底**，保证流水线始终可完成。

## 技术栈

| 层级 | 技术 |
|---|---|
| 后端 Web 框架 | FastAPI |
| 流程编排 | LangGraph |
| LLM 调用 | LangChain OpenAI 兼容接口 |
| 网页抓取 | httpx / Playwright / trafilatura |
| HTML 处理 | BeautifulSoup4 / lxml |
| 数据库 | SQLite |
| 前端框架 | Vue 3 + Vite |
| UI 组件库 | Element Plus |
| 状态管理 | Pinia |

## 项目结构

```
agent-页面抓取web/
├── .gitignore
├── .env.example              # 环境变量模板（复制为 .env 后填写）
├── README.md
├── plan/                     # 架构决策、实施计划、问题诊断
├── web_crawler/
│   ├── backend/              # FastAPI + LangGraph 后端
│   │   ├── main.py           # 服务入口
│   │   ├── mcp_server.py     # MCP Server（crawl_site / extract_content / query_archive）
│   │   ├── config.yaml       # 全局配置
│   │   ├── config.py         # 配置加载（支持环境变量注入）
│   │   ├── .env.example      # 环境变量模板
│   │   ├── api/routes/       # RESTful API
│   │   ├── graph/            # LangGraph 节点与路由
│   │   ├── tools/            # URL、HTML、抓取工具
│   │   ├── models/           # 数据库与 Pydantic 模型
│   │   ├── services/         # 任务管理
│   │   ├── prompts/          # LLM Prompt 模板
│   │   └── tests/            # 单元/集成测试
│   └── frontend/             # Vue 3 前端
│       ├── package.json
│       ├── vite.config.js
│       └── src/
│           ├── api/          # axios 封装
│           ├── views/        # 页面视图
│           ├── components/   # 公共组件
│           ├── stores/       # Pinia 状态
│           ├── composables/  # 可复用逻辑
│           └── tests/        # 前端测试
```

## 快速开始

### 前置要求

| 工具 | 版本要求 | 说明 |
|------|----------|------|
| Python | ≥ 3.11 | 后端运行环境 |
| Node.js | ≥ 18 | 前端构建 |
| Git | 任意 | 版本控制 |

### 1. 克隆仓库

```powershell
git clone https://github.com/your-username/agent-页面抓取web.git
cd agent-页面抓取web
```

### 2. 配置环境变量

```powershell
cd web_crawler/backend
copy .env.example .env
```

用文本编辑器打开 `.env`，填入你的密钥：

```env
# DeepSeek API Key（必填）
DEEPSEEK_API_KEY=sk-你的实际密钥

# 管理接口鉴权密钥（必填，开发环境可填 dev）
ADMIN_API_KEY=dev
```

> **注意**：不设置 `ADMIN_API_KEY` 时，启动任务、修改配置等写操作将返回 503（fail-closed 策略）。

### 3. 启动后端

```powershell
cd web_crawler/backend

# 创建虚拟环境
python -m venv .venv
.venv\Scripts\activate

# 安装 Python 依赖
pip install -r requirements.txt

# 安装 Playwright 浏览器（必装，否则动态页面抓取会失败）
playwright install chromium

# 启动后端服务
python main.py
```

后端默认监听 `http://localhost:8000`。

### 4. 启动前端

```powershell
# 新开一个终端
cd web_crawler/frontend

# 安装前端依赖
npm install

# 启动开发服务器
npm run dev
```

前端默认监听 `http://localhost:5173`，并通过 Vite 代理将 `/api` 请求转发到 `http://localhost:8000`。

### 5. 开始使用

1. 打开前端首页 `http://localhost:5173`。
2. 在输入框中填入企业官网 URL，例如 `https://www.example.com`。
3. 点击"开始抓取"，跳转到任务详情页查看进度。
4. 任务完成后，可在"页面记录"浏览结果，在"文件浏览"下载 HTML。

## Docker 一键部署（推荐）

多阶段 Dockerfile 构建前端并运行后端，实现单容器前后端一体部署（含 Playwright 浏览器）。

```powershell
# 1. 在仓库根目录创建 .env，填入密钥
# DEEPSEEK_API_KEY=sk-xxx
# ADMIN_API_KEY=dev

# 2. 构建并启动（首次构建需下载依赖与 Chromium，约 5-10 分钟）
docker compose up --build -d

# 3. 访问 http://localhost:8000
```

数据持久化到仓库根目录 `data/`（`output/` 归档、`logs/` 日志、`crawler.db` 数据库），容器重建不丢失。

## 环境变量

所有环境变量通过 `.env` 文件配置（位于 `web_crawler/backend/` 目录下）。

| 变量名 | 必填 | 说明 |
|--------|------|------|
| `DEEPSEEK_API_KEY` | 是 | DeepSeek LLM API 密钥，用于内容提取、页面分类等 |
| `ADMIN_API_KEY` | 是 | 管理接口鉴权密钥，用于启动任务、修改配置、删除文件等写操作 |
| `CORS_ORIGINS` | 否 | CORS 允许来源，默认 `http://localhost:5173`，多个用逗号分隔 |

## 配置说明

主配置文件：`web_crawler/backend/config.yaml`

```yaml
# 输出配置
output:
  root_dir: "output"            # HTML 输出目录（相对于 backend 目录）
  naming_template: "{lowest_level}"

# LLM 配置
llm:
  provider: openai
  model: deepseek-v4-flash
  api_key: ${DEEPSEEK_API_KEY}  # 从 .env 注入
  base_url: "https://api.deepseek.com"
  temperature: 0.1
  max_tokens: 4096

# 网页抓取配置
fetch:
  httpx_timeout: 15
  playwright_timeout: 30
  retry_times: 3
  playwright_browser_reuse: true  # 复用 Playwright browser 单例

# 分页与深度限制
limits:
  max_pagination_pages: 1         # 非新闻分页列表默认只取 1 页
  max_workers: 4                  # 后台任务线程池最大并发数

# LLM 决策节点（Agent）配置
agents:
  enabled: true                   # 总开关，false 时回退到原逻辑
  max_llm_calls_per_page: 5       # 单页 LLM 调用全局上限
```

## API 接口

| 方法 | 路径 | 鉴权 | 说明 |
|------|------|------|------|
| POST | `/api/crawl/tasks` | 需要 | 启动抓取任务 |
| GET | `/api/crawl/tasks/{task_id}` | - | 查询任务状态 |
| POST | `/api/crawl/tasks/{task_id}/stop` | 需要 | 停止任务 |
| GET | `/api/crawl/tasks/{task_id}/logs` | - | 获取任务日志 |
| GET | `/api/pages` | - | 分页查询页面记录 |
| GET | `/api/pages/{page_id}` | - | 页面详情 |
| GET | `/api/files/tree` | - | 输出目录树 |
| GET | `/api/files/preview` | - | 在线预览 HTML |
| GET | `/api/files/download` | - | 下载文件 |
| DELETE | `/api/files/delete_dir` | 需要 | 删除目录 |
| DELETE | `/api/files/clear_all` | 需要 | 清空所有输出 |
| GET | `/api/config` | 需要 | 读取全局配置 |
| POST | `/api/config` | 需要 | 更新全局配置 |

> **鉴权方式**：需要鉴权的接口须在请求头中携带 `X-API-Key: <你的 ADMIN_API_KEY>`。

## 故障排查

### 启动后端报 `ModuleNotFoundError`

虚拟环境未激活或依赖未安装。确保执行了：

```powershell
cd web_crawler/backend
.venv\Scripts\activate
pip install -r requirements.txt
```

### 抓取动态页面报 `playwright._impl._api_types.Error: Executable doesn't exist`

Playwright 浏览器未安装。在激活的虚拟环境中执行：

```powershell
playwright install chromium
```

### 启动任务返回 503 `服务端未配置 ADMIN_API_KEY`

`.env` 文件中未设置 `ADMIN_API_KEY`。在 `web_crawler/backend/.env` 中添加：

```env
ADMIN_API_KEY=dev
```

### 前端页面打不开 / API 请求 404

1. 确认后端已启动（`http://localhost:8000` 可访问）。
2. 确认前端已启动（`http://localhost:5173` 可访问）。
3. 检查 Vite 代理配置（`frontend/vite.config.js` 中 `/api` 代理指向 `http://localhost:8000`）。

### LLM 调用报 401 / 429

- **401**：`DEEPSEEK_API_KEY` 无效或过期，检查 `.env` 中的密钥。
- **429**：API 调用频率超限，降低 `config.yaml` 中的 `limits.max_workers` 并发数。

### 端口被占用

```powershell
# 查看占用 8000 端口的进程
netstat -ano | findstr :8000
# 终止进程（替换 PID）
taskkill /PID <PID> /F

# 或指定其他端口启动后端
python main.py --port 8001
```

## 测试

### 后端测试

```powershell
cd web_crawler/backend
.venv\Scripts\activate
python -m pytest -q
```

### 前端测试

```powershell
cd web_crawler/frontend
node ./node_modules/vitest/vitest.mjs run
```

## 作为 MCP Server 使用

本项目把抓取 / 提取 / 归档能力封装为 MCP Server（Model Context Protocol），可供 Claude 等外部 Agent 直接调用。

### 暴露的 3 个工具

| 工具 | 作用 |
|------|------|
| `crawl_site` | 启动一个官网抓取任务，可阻塞等待完成并返回归档页面列表 |
| `extract_content` | 对给定 HTML 提取结构化正文（标题 / 日期 / 内容块），不重跑全图 |
| `query_archive` | 查询已归档的页面记录（按公司 / 状态筛选） |

### 启动

```powershell
cd web_crawler/backend
.venv\Scripts\activate
python mcp_server.py              # stdio 模式（默认）
python mcp_server.py --http       # HTTP SSE 模式，监听 8001
```

### 在 Claude Code 中接入

```bash
claude mcp add website-crawler -- python mcp_server.py
```

之后即可在对话中让 Claude 直接调用这三个工具完成「抓取某官网并归档」「提取某段 HTML 正文」「查询已归档页面」等操作。

## 安全

- **XSS 防护**：前端使用 DOMPurify 清洗所有 `v-html` 渲染内容。
- **SSRF 防护**：后端拒绝抓取内网/回环/链路本地地址。
- **路径穿越防护**：后端使用 `resolve() + relative_to` 校验，拒绝越界路径。
- **API 鉴权**：写操作（启动任务、修改配置、删除文件）要求 `X-API-Key` 请求头，fail-closed 策略。
- **CORS**：默认仅允许本地开发环境跨域，生产环境通过 `CORS_ORIGINS` 环境变量配置。
- **API Key 保护**：LLM 密钥通过环境变量注入，不硬编码；配置接口对敏感字段脱敏返回。

## 文档

- `plan/`：架构决策、实施计划、问题诊断报告。

## 核心约束

- 页面类型必须按 6 种分类：`single_content` / `list` / `list_with_pagination` / `detail` / `picture_list` / `unknown`。
- `ywlx1` 含"新闻"二字时，只采集当前页，不追溯历史分页。
- 非新闻分页列表默认限制为 1 页（可配置）。
- 面包屑是唯一栏目层级来源；不足 4 级填"无"。
- HTML 首行必须包含 `url` 和 `发布时间` 两条注释。
- 图片/视频保留原始绝对 URL，不下载到本地。
- 内容零修改、零删减、零新增。

## 里程碑

| 阶段 | 名称 | 状态 |
|------|------|------|
| M1 | 后端基础设施 | ✅ |
| M2 | URL 全量发现 | ✅ |
| M3 | 页面类型判断与抓取 | ✅ |
| M4 | 内容提取与清洗 | ✅ |
| M5 | 存储与验证 | ✅ |
| M6 | LangGraph 全图集成 | ✅ |
| M7 | FastAPI 接口层 | ✅ |
| M8 | 受控降级的 Agent 决策节点 | ✅ |
| M9 | 测试与调优 | ✅ |
