# 企业官网网页抓取与标准化 HTML 生成

> 基于 LangGraph + FastAPI + Vue 3 的企业官网内容标准化归档工具。

## 功能概述

- 输入企业官网 URL，自动发现站内有效页面。
- 按 6 种页面类型分类：单页、列表、分页列表、详情、图集、未知。
- 提取正文内容并清洗，生成标准化 HTML5 文件。
- 图片/视频保留原始绝对 URL，不下载到本地。
- 输出文件按面包屑层级归档，并写入 SQLite 数据库。
- 提供 Vue 3 前端操作界面：启动任务、查看进度、浏览页面记录、下载文件。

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
web_crawler/
├── backend/                  # FastAPI + LangGraph 后端
│   ├── main.py               # 服务入口
│   ├── config.yaml           # 全局配置
│   ├── api/routes/           # RESTful API
│   ├── graph/                # LangGraph 节点与路由
│   ├── tools/                # URL、HTML、抓取工具
│   ├── models/               # 数据库与 Pydantic 模型
│   ├── services/             # 任务管理
│   └── tests/                # 单元/集成测试
└── frontend/                 # Vue 3 前端
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── api/              # axios 封装
        ├── views/            # 页面视图
        ├── components/       # 公共组件
        ├── stores/           # Pinia 状态
        ├── composables/      # 可复用逻辑
        └── tests/            # 前端测试
```

## 快速开始

### 1. 后端

```powershell
cd web_crawler/backend

# 安装依赖（使用你当前环境的 Python）
pip install -r requirements.txt

# 配置环境变量（可选，不配置则走规则 fallback）
$env:OPENAI_API_KEY = "sk-..."

# 启动服务
python main.py
```

后端默认监听 `http://localhost:8000`。

### 2. 前端

```powershell
cd web_crawler/frontend

# 安装依赖
npm install

# 开发服务
npm run dev
```

前端默认监听 `http://localhost:5173`，并通过 Vite 代理将 `/api` 请求转发到 `http://localhost:8000`。

### 3. 使用

1. 打开前端首页 `http://localhost:5173`。
2. 在输入框中填入企业官网 URL，例如 `https://www.example.com`。
3. 点击"开始抓取"，跳转到任务详情页查看进度。
4. 任务完成后，可在"页面记录"浏览结果，在"文件浏览"下载 HTML。

## 配置说明

主要配置文件：`backend/config.yaml`

```yaml
output:
  root_dir: "./output"   # HTML 输出根目录

llm:
  api_key: ${OPENAI_API_KEY}      # 支持环境变量注入
  model: gpt-4o

limits:
  max_pagination_pages: 1         # 非新闻分页列表默认只取 1 页

validation:
  enabled: true
  retry_once_on_fail: true        # 验证失败时重试一次
```

## 测试

### 后端测试

```powershell
cd web_crawler/backend
python tests/test_m1.py
python tests/test_m2.py
python tests/test_m3.py
python tests/test_m4.py
python tests/test_m5.py
python tests/test_m6.py
python tests/test_m7.py
python tests/test_m9_utils.py
python tests/test_m9_integration.py
```

### 前端测试

```powershell
cd web_crawler/frontend
# PowerShell 执行策略限制时，使用 node 直接运行 vitest
node ./node_modules/vitest/vitest.mjs run
```

### 测试覆盖汇总

| 测试文件 | 覆盖范围 |
|---|---|
| test_m1.py | 配置加载、URL 工具、HTML 清洗、数据库、抓取器、LLM |
| test_m2.py | 根 URL 提取、导航节点识别、嵌套 URL 发现、去重 |
| test_m3.py | 6 种页面类型分类、路由表、PC/微信来源判断 |
| test_m4.py | 正文提取、详情链接、分页（含新闻限制）、图片列表、HTML 生成 |
| test_m5.py | 数据库保存、HTML 结构验证、内容一致性、重试标志 |
| test_m6.py | LangGraph 全图集成、重试路由、任务摘要 |
| test_m7.py | FastAPI 接口、TaskManager 线程安全、并发任务、文件预览 |
| test_m9_utils.py | URL 标准化/校验、HTML 清洗边界场景 |
| test_m9_integration.py | 企业官网全流程集成（mock 网络）、新闻分页限制、断点续爬 |
| frontend tests | taskStore 状态管理、usePolling 生命周期、UrlInput 校验 |

## API 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/crawl/tasks` | 启动抓取任务 |
| GET | `/api/crawl/tasks/{task_id}` | 查询任务状态 |
| POST | `/api/crawl/tasks/{task_id}/stop` | 停止任务 |
| GET | `/api/crawl/tasks/{task_id}/logs` | 获取任务日志 |
| GET | `/api/pages` | 分页查询页面记录 |
| GET | `/api/pages/{page_id}` | 页面详情 |
| GET | `/api/files/tree` | 输出目录树 |
| GET | `/api/files/preview` | 在线预览 HTML |
| GET | `/api/files/download` | 下载文件 |
| GET | `/api/config` | 读取全局配置 |
| POST | `/api/config` | 更新全局配置 |

## 安全

- **XSS 防护**：前端使用 DOMPurify 清洗所有 `v-html` 渲染内容，白名单见 `frontend/src/config/constants.js`。
- **路径穿越防护**：后端 `files.py` 使用 `resolve() + relative_to` 校验，拒绝越界路径。
- **CORS**：默认仅允许本地开发环境跨域，生产环境通过配置限定来源。
- **线程安全**：`TaskManager` 使用 `threading.RLock` 保护任务字典。
- **API Key**：LLM 密钥通过环境变量注入，不硬编码；配置接口对敏感字段脱敏返回。

## 文档

- `backend/docs/module_qa_log.md`：32 个核心模块的功能、输入输出、异常处理、依赖和测试命令。
- `backend/review_report_m*.md`：各里程碑审查报告与修复记录。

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
|---|---|---|
| M1 | 后端基础设施 | ✅ |
| M2 | URL 全量发现 | ✅ |
| M3 | 页面类型判断与抓取 | ✅ |
| M4 | 内容提取与清洗 | ✅ |
| M5 | 存储与验证 | ✅ |
| M6 | LangGraph 全图集成 | ✅ |
| M7 | FastAPI 接口层 | ✅ |
| M8 | Vue 前端开发 | ✅ |
| M9 | 测试与调优 | ✅ |
