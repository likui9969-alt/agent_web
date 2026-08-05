# 企业官网网页抓取与标准化 HTML 生成 — 项目实施计划

> 基于原始 5 份需求文档 + 整合版理解，采用 **LangGraph + LangChain + FastAPI + Vue** 技术栈。
> **原则**：执行规范为总纲，所有实现以原文为准；Vue 前端仅作为操作入口，不改变后端抓取/清洗/归档逻辑。

---

## 一、项目概述

### 1.1 目标
构建一个带 Web 操作界面的企业官网内容标准化归档工具：
- **用户侧**：通过 Vue 前端输入官网 URL、查看任务进度、浏览生成的 HTML、下载文件、查看日志。
- **后端侧**：LangGraph 驱动抓取流水线：自动发现 URL → 判断页面类型 → 提取/清洗内容 → 生成标准化 HTML5 → 本地归档 + SQLite 记录。

### 1.2 核心约束（原文不可违背）
- 页面类型必须按 6 种分类：`single_content` / `list` / `list_with_pagination` / `detail` / `picture_list` / `unknown`。
- `ywlx1` 含“新闻”二字时，只采集当前页，不追溯历史分页。
- 非新闻分页列表：**默认限制为 1 页**（用户可配置）。
- 面包屑是唯一栏目层级来源；不足 4 级填“无”。
- HTML 首行必须包含 `url` 和 `发布时间` 两条注释。
- 图片/视频保留原始绝对 URL，不下载到本地。
- 内容零修改、零删减、零新增。

---

## 二、技术栈

### 2.1 后端

| 层级 | 选型 | 说明 |
|---|---|---|
| Web 框架 | **FastAPI** | 提供 RESTful API 给 Vue 调用 |
| 流程编排 | **LangGraph** | StateGraph 管理循环、分支、状态持久化 |
| LLM 调用 | **LangChain Chat Models** | OpenAI 兼容接口，支持多模型切换 |
| Prompt 管理 | **LangChain Prompt Templates** | 按节点拆分，支持变量注入 |
| 输出解析 | **PydanticOutputParser** / 自定义键值对解析 | JSON 节点用 Pydantic，清洗节点用键值对解析 |
| 网页抓取 | **httpx** + **Playwright** | 静态优先，动态兜底 |
| 备用抓取 | **fetchMarkdown**（封装） | 话术文件提及 |
| HTML 处理 | **BeautifulSoup4** / **lxml** | 预处理、路径绝对化、标签清理 |
| 数据库 | **SQLite** | 轻量单文件，支持断点续爬 |
| 任务队列 | **后台线程 / asyncio** | LangGraph 图在后台运行，前端轮询进度 |
| 配置 | **PyYAML** | `config.yaml` 管理全局参数 |
| 日志 | **loguru** | 结构化日志 |
| 测试 | **pytest** | 单元测试 + 集成测试 |

### 2.2 前端

| 层级 | 选型 | 说明 |
|---|---|---|
| 框架 | **Vue 3** | Composition API |
| 构建工具 | **Vite** | 快速开发 |
| UI 组件库 | **Element Plus** | 表单、表格、弹窗、进度条 |
| HTTP 客户端 | **axios** | 调用 FastAPI |
| 路由 | **Vue Router 4** | 多页面导航 |
| 状态管理 | **Pinia** | 任务状态、全局配置 |

---

## 三、项目结构

```
web_crawler/
├── backend/                          # FastAPI + LangGraph 后端
│   ├── config.yaml                   # 全局配置
│   ├── main.py                       # FastAPI 入口
│   ├── requirements.txt
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── routes/
│   │   │   ├── crawl.py              # 启动/查询/停止抓取任务
│   │   │   ├── pages.py              # 页面记录 CRUD
│   │   │   ├── files.py              # 文件浏览/下载
│   │   │   └── config.py             # 配置查询/更新
│   │   ├── schemas/
│   │   │   └── api_schemas.py        # Pydantic API 模型
│   │   └── dependencies.py           # 依赖注入
│   │
│   ├── graph/
│   │   ├── __init__.py
│   │   ├── state.py                  # AgentState / PageState 定义
│   │   ├── graph.py                  # LangGraph 图构建
│   │   ├── nodes/
│   │   │   ├── extract_root_url.py   # 从用户输入提取官网 URL
│   │   │   ├── discover_urls.py      # URL 全量发现（6 步）
│   │   │   ├── classify_page.py      # 页面类型判断
│   │   │   ├── fetch_page.py         # 页面抓取（三级降级）
│   │   │   ├── extract_links.py      # 列表页/分页链接提取
│   │   │   ├── clean_content.py      # LLM 内容清洗（键值对输出）
│   │   │   ├── generate_html.py      # 套模板生成 HTML5
│   │   │   ├── save_file.py          # 按层级落盘 + 首行注释
│   │   │   ├── save_db.py            # 写入 SQLite
│   │   │   └── validate.py           # 4 项强制验证
│   │   └── routers/
│   │       └── page_type_router.py   # 6 种页面类型路由
│   │
│   ├── prompts/
│   │   ├── url_extract.jinja2        # 官网 URL 提取
│   │   ├── nav_identify.jinja2       # 面包屑 + 导航叶子节点识别
│   │   ├── page_classify.jinja2      # 页面类型判断
│   │   ├── link_extract.jinja2       # 列表页详情链接提取
│   │   ├── pagination_extract.jinja2 # 分页链接提取
│   │   ├── content_extract.jinja2    # 正文结构化提取（JSON）
│   │   ├── content_clean_db.jinja2   # 含数据库字段清洗（键值对）
│   │   ├── content_clean_single.jinja2 # 单页清洗（键值对）
│   │   └── wechat_check.jinja2       # 微信来源判断
│   │
│   ├── tools/
│   │   ├── fetcher.py                # httpx / Playwright / fetchMarkdown
│   │   ├── html_cleaner.py           # HTML 预处理
│   │   ├── url_utils.py              # URL 标准化、去重、绝对化
│   │   ├── breadcrumb.py             # 面包屑解析辅助
│   │   └── file_utils.py             # 文件命名、重名处理、路径创建
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   ├── schemas.py                # Pydantic 内部模型
│   │   └── db.py                     # SQLite 模型与操作
│   │
│   ├── templates/
│   │   └── standard_page.html        # Jinja2 模板，CSS 全部内嵌
│   │
│   ├── services/
│   │   ├── task_manager.py           # 任务启动、状态管理、后台运行
│   │   └── report_generator.py       # 汇总报告生成
│   │
│   ├── output/                       # 默认输出目录
│   ├── logs/                         # 日志目录
│   └── tests/
│       ├── test_url_utils.py
│       ├── test_breadcrumb.py
│       ├── test_graph.py
│       └── fixtures/
│
├── frontend/                         # Vue 3 前端
│   ├── package.json
│   ├── vite.config.js
│   ├── index.html
│   ├── src/
│   │   ├── main.js
│   │   ├── App.vue
│   │   ├── router/
│   │   │   └── index.js
│   │   ├── stores/
│   │   │   └── taskStore.js          # Pinia 任务状态
│   │   ├── api/
│   │   │   └── request.js            # axios 封装
│   │   ├── views/
│   │   │   ├── HomeView.vue          # 任务创建与总览
│   │   │   ├── TaskView.vue          # 任务进度、日志
│   │   │   ├── PagesView.vue         # 页面记录列表
│   │   │   └── FilesView.vue         # 文件浏览器
│   │   └── components/
│   │       ├── UrlInput.vue
│   │       ├── TaskProgress.vue
│   │       ├── PageTable.vue
│   │       ├── FileTree.vue
│   │       └── LogViewer.vue
│   └── public/
│
└── README.md
```

---

## 四、里程碑与阶段划分

### 里程碑总览

| 阶段 | 名称 | 目标 | 预计工期 |
|---|---|---|---|
| M1 | 后端基础设施 | 配置、工具、数据库、LLM 封装、抓取可用 | 1 天 |
| M2 | URL 全量发现 | 根 URL → 叶子节点 URL 列表 | 1 天 |
| M3 | 页面类型判断与抓取 | 6 种类型判断 + 三级抓取降级 + PC/Wechat | 1 天 |
| M4 | 内容提取与清洗 | 正文提取 JSON + 清洗键值对 + HTML 生成 | 2 天 |
| M5 | 存储与验证 | 文件落盘、数据库写入、4 项验证 | 1 天 |
| M6 | LangGraph 全图集成 | 全图打通、断点续爬、日志报告 | 1 天 |
| M7 | FastAPI 接口层 | RESTful API、任务管理、文件服务 | 1 天 |
| M8 | Vue 前端开发 | 页面、组件、状态管理、与后端联调 | 1 天 |
| M9 | 测试与调优 | 真实网站测试、Prompt 迭代、Bug 修复 | 2 天 |
| **合计** | | | **11 天** |

---

## 五、阶段详细任务

### M1：后端基础设施搭建（第 1 天）

| 任务 | 说明 | 交付物 |
|---|---|---|
| M1.1 后端骨架 | 创建 backend/ 目录结构、requirements.txt | 后端目录 |
| M1.2 配置模块 | `config.yaml` + `config.py` | `config.yaml` |
| M1.3 日志模块 | 结构化日志 | `logger.py` |
| M1.4 LLM 封装 | 统一 Chat Models 接口，支持 JSON / 键值对 | `llm.py` |
| M1.5 数据库模块 | SQLite 建表、`pages` CRUD | `db.py` |
| M1.6 抓取工具 | `fetcher.py`：httpx → Playwright → fetchMarkdown | `fetcher.py` |
| M1.7 URL 工具 | URL 标准化、去重、绝对化、合法性校验 | `url_utils.py` |
| M1.8 HTML 预处理 | 删除 script/style/注释/外部 CSS | `html_cleaner.py` |

**验收标准**：能成功抓取任意企业官网首页；LLM 能返回结构化输出；数据库能写入/读取记录。

---

### M2：URL 全量发现（第 2 天）

| 任务 | 说明 | 交付物 |
|---|---|---|
| M2.1 根 URL 提取 | 从用户自然语言中提取官网 URL | Prompt + Node |
| M2.2 首页抓取 | 获取首页完整 HTML，不禁用媒体资源 | `fetch_page` |
| M2.3 面包屑识别 | 识别 `breadcrumb/bread/path/location` 容器 | Prompt + Node |
| M2.4 导航叶子节点提取 | 只输出最深层栏目 URL，最多 4 级 | Prompt + Node |
| M2.5 嵌套 URL 二次提取 | 遍历已发现 URL，再次提取子页面链接 | Node |
| M2.6 全局去重 | URL 标准化后去重，输出 JSON 数组 | `url_utils.py` |

**验收标准**：给定一个官网 URL，能输出去重后的叶子节点 URL；不输出首页/分页/辅助链接。

---

### M3：页面类型判断与抓取（第 3 天）

| 任务 | 说明 | 交付物 |
|---|---|---|
| M3.1 页面类型判断 Prompt | 基于证据判断 6 种类型 | `page_classify.jinja2` |
| M3.2 页面类型路由 | LangGraph 条件边分流 | `page_type_router.py` |
| M3.3 新闻栏目特殊规则 | `ywlx1` 含“新闻”时只取当前页 | 嵌入 classify / pagination 节点 |
| M3.4 非新闻分页限制 | 默认限制为 1 页，可配置 | `config.yaml` |
| M3.5 PC/Wechat 数据源判断 | 检测微信来源，走不同分支 | `wechat_check.jinja2` |
| M3.6 三级抓取降级 | httpx → Playwright → fetchMarkdown | `fetcher.py` |
| M3.7 页面证据准备 | 为 LLM 准备结构证据 | `evidence_builder` |

**验收标准**：6 类页面正确路由；新闻栏目不触发翻页；动态渲染页面能 fallback。

---

### M4：内容提取与清洗（第 4~5 天）

| 任务 | 说明 | 交付物 |
|---|---|---|
| M4.1 正文结构化提取 Prompt | 输出 `content_blocks`（6 种类型）+ 元数据 | `content_extract.jinja2` |
| M4.2 Pydantic 模型 | `ContentBlock` / `PageResult` | `schemas.py` |
| M4.3 含数据库字段清洗 Prompt | 输出 9 个键值对 + 完整清洗 HTML | `content_clean_db.jinja2` |
| M4.4 单页清洗 Prompt | 输出完整独立 HTML5 | `content_clean_single.jinja2` |
| M4.5 键值对解析器 | 严格按固定顺序解析 9 个字段 | `kv_parser.py` |
| M4.6 HTML 模板 | 内嵌 CSS，四大模块，900px 宽度 | `standard_page.html` |
| M4.7 首行注释注入 | 注入 `url` 和 `发布时间` 注释 | `generate_html.py` |
| M4.8 图片/视频处理 | 路径绝对化、`referrerpolicy`、删除尺寸 | `html_cleaner.py` |
| M4.9 标题/图片去重 | 标题保留首次；图片保留后出现的 | `html_cleaner.py` |

**验收标准**：清洗后 HTML 保留核心内容，无导航/页脚/广告；图片/视频 URL 绝对路径；首行注释格式正确。

---

### M5：存储与验证（第 6 天）

| 任务 | 说明 | 交付物 |
|---|---|---|
| M5.1 面包屑层级建文件夹 | 按公司 > ywlx1 > ywlx2 > ywlx3 > ywlx4 创建 | `save_file.py` |
| M5.2 文件命名与重名处理 | 最低一级标题命名，重名加 `2/3/4...` | `file_utils.py` |
| M5.3 数据库写入 | 写入 9 个业务字段 + file_path + status | `save_db.py` |
| M5.4 4 项强制验证 | 文字内容、段落位置、图片/视频存在、位置 | `validate.py` |
| M5.5 验证失败重生成 | 不一致时重新生成一次 | 集成到 graph |
| M5.6 文件数量校验 | 生成数 = 应处理数 - 跳过数 | `report_generator.py` |

**验收标准**：文件存入正确层级；数据库记录完整；验证不通过能重试一次。

---

### M6：LangGraph 全图集成（第 7 天）

| 任务 | 说明 | 交付物 |
|---|---|---|
| M6.1 State 设计 | `AgentState` / `PageState` | `state.py` |
| M6.2 Graph 构建 | add_node / add_edge / add_conditional_edges | `graph.py` |
| M6.3 循环处理 URL 列表 | `Send` 或子图批量处理 | `graph.py` |
| M6.4 断点续爬 | SQLite 状态 + LangGraph checkpoint | Checkpoint |
| M6.5 日志与追踪 | 每节点记录操作、URL、耗时、状态 | `logger.py` |
| M6.6 汇总报告 | 成功/失败/跳过统计、文件数量校验 | `report_generator.py` |
| M6.7 命令行入口 | `main.py` 支持本地命令行启动 | `main.py` |

**验收标准**：给定一个官网 URL，能端到端跑完全流程；中断后重启能跳过已处理 URL。

---

### M7：FastAPI 接口层（第 8 天）

| 任务 | 说明 | 交付物 |
|---|---|---|
| M7.1 FastAPI 应用搭建 | 路由注册、CORS、异常处理 | `main.py` |
| M7.2 任务管理 API | 启动任务、停止任务、查询任务状态 | `/api/crawl/*` |
| M7.3 页面记录 API | 列表、详情、搜索、筛选 | `/api/pages/*` |
| M7.4 文件服务 API | 文件树、HTML 预览、下载 | `/api/files/*` |
| M7.5 配置 API | 查询/更新配置 | `/api/config/*` |
| M7.6 后台任务运行 | LangGraph 在后台线程/asyncio 中运行 | `task_manager.py` |
| M7.7 进度推送 | 前端轮询任务进度 | 轮询接口 |

**验收标准**：前端能通过 API 启动任务、查询进度、查看页面记录、下载文件。

---

### M8：Vue 前端开发（第 9 天）

| 任务 | 说明 | 交付物 |
|---|---|---|
| M8.1 Vue 项目初始化 | Vite + Element Plus + Vue Router + Pinia | `frontend/` |
| M8.2 axios 封装 | API 请求、错误处理 | `request.js` |
| M8.3 HomeView | URL 输入、任务启动、历史任务列表 | `HomeView.vue` |
| M8.4 TaskView | 任务进度条、实时日志、状态统计 | `TaskView.vue` |
| M8.5 PagesView | 页面记录表格、搜索、详情、状态筛选 | `PagesView.vue` |
| M8.6 FilesView | 文件树浏览、HTML 预览、下载 | `FilesView.vue` |
| M8.7 前后端联调 | 解决跨域、接口格式、状态同步问题 | 可运行系统 |

**验收标准**：用户能在前端输入 URL 启动抓取；能实时看到进度；能浏览/预览/下载生成的 HTML。

---

### M9：测试与调优（第 10~11 天）

| 任务 | 说明 | 交付物 |
|---|---|---|
| M9.1 单元测试 | URL 工具、面包屑解析、文件命名、键值对解析 | `tests/` |
| M9.2 集成测试 | 单个网站全流程测试 | 测试报告 |
| M9.3 Prompt 调优 | 根据真实输出修正 6 个核心 Prompt | Prompt 文件 |
| M9.4 边界情况修复 | 无面包屑、无标题、懒加载、Base64 图片 | 代码修复 |
| M9.5 前端体验优化 | 加载状态、错误提示、响应式布局 | 前端优化 |
| M9.6 文档完善 | README、使用说明、配置说明 | `README.md` |

**验收标准**：1~2 个真实企业官网能稳定跑通；核心字段提取准确率 ≥ 90%；HTML 与原网页基本一致。

---

## 六、关键交付物

| 阶段 | 交付物 |
|---|---|
| M1 | 后端骨架、配置、日志、LLM 封装、数据库、抓取工具、URL/HTML 工具 |
| M2 | URL 全量发现节点 + Prompt |
| M3 | 页面类型判断节点 + 路由 + 数据源判断 + 三级抓取 |
| M4 | 正文提取 Prompt、清洗 Prompt、Pydantic 模型、HTML 模板、解析器 |
| M5 | 文件落盘、数据库写入、4 项验证 |
| M6 | 完整 LangGraph、断点续爬、汇总报告、命令行入口 |
| M7 | FastAPI RESTful API、任务管理、文件服务 |
| M8 | Vue 前端（Home/Task/Pages/Files 四页面）、前后端联调 |
| M9 | 测试用例、调优后 Prompt、README |

---

## 七、LangGraph 核心设计

### 7.1 State 设计

```python
class PageState(TypedDict):
    gsmc: str
    index: str
    url: str
    ywlx1: str
    ywlx2: str
    ywlx3: str
    ywlx4: str
    title: str
    page_type: str
    next_action: str
    html_content: str
    content_blocks: list
    cleaned_html: str
    riqi: str
    source: str
    author: str
    views: str
    extract_status: str
    source_note: str
    file_path: str
    error_msg: str
    retry_count: int

class AgentState(TypedDict):
    task_id: str
    user_input: str
    root_url: str
    company_name: str
    url_queue: list[str]
    processed_urls: set[str]
    results: list[PageState]
    output_dir: str
    config: dict
    summary: dict
```

### 7.2 Graph 拓扑

```
START
  ↓
extract_root_url
  ↓
discover_urls ──→ url_queue
  ↓
check_db ──→ done? ──→ SKIP
  ↓
fetch_page
  ↓
classify_page
  ↓
[page_type_router]
  ├─ single_content/detail ──→ clean_content ──→ generate_html
  ├─ list ──→ extract_detail_links ──→ push to queue
  ├─ list_with_pagination ──→ extract_pagination ──→ extract_detail_links ──→ push
  ├─ picture_list ──→ extract_picture_links ──→ clean_content ──→ generate_html
  └─ unknown ──→ LOG_SKIP
  ↓
save_file
  ↓
save_db
  ↓
validate ──→ fail? ──→ clean_content (retry once)
  ↓
next_url? ──→ loop back to check_db
  ↓
summary_report
  ↓
END
```

### 7.3 路由规范

```python
def make_page_type_router():
    def router(state: AgentState) -> str:
        page_type = state["current_page"]["page_type"]
        return page_type  # 节点名与 page_type 值一致
    return router

graph.add_conditional_edges("classify_page", make_page_type_router())
```

---

## 八、FastAPI 核心接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/crawl/tasks` | 启动抓取任务 |
| GET | `/api/crawl/tasks/{task_id}` | 查询任务状态与进度 |
| POST | `/api/crawl/tasks/{task_id}/stop` | 停止任务 |
| GET | `/api/crawl/tasks/{task_id}/logs` | 获取任务日志 |
| GET | `/api/pages` | 分页查询页面记录 |
| GET | `/api/pages/{page_id}` | 页面详情 |
| GET | `/api/files/tree` | 获取输出目录文件树 |
| GET | `/api/files/preview` | 预览 HTML 内容 |
| GET | `/api/files/download` | 下载文件 |
| GET | `/api/config` | 查询配置 |
| POST | `/api/config` | 更新配置 |

---

## 九、Vue 前端页面

| 页面 | 功能 |
|---|---|
| **HomeView** | 输入官网 URL、选择配置、启动任务、历史任务列表 |
| **TaskView** | 任务进度、成功/失败/跳过统计、实时日志、停止按钮 |
| **PagesView** | 所有生成页面记录表格、搜索、按状态筛选、查看详情 |
| **FilesView** | 输出目录文件树、HTML 在线预览、单个/批量下载 |

---

## 十、风险与应对

| 风险 | 影响 | 应对 |
|---|---|---|
| LLM 输出格式不稳定 | 流程中断 | Pydantic 校验 + 重试 3 次；解析容错 |
| 目标网站反爬 | 抓取失败 | 合理 User-Agent、请求间隔、超时、失败跳过 |
| 动态渲染页面抓取不全 | 内容缺失 | Playwright 兜底 + fetchMarkdown 备用 |
| 面包屑缺失或错误 | 层级归档错误 | 降级到导航菜单推断；再失败则 ywlx1-4 填“无” |
| 图片/视频 URL 失效 | 生成 HTML 显示异常 | 保留原 URL，不验证可访问性 |
| URL 无限增长 | 抓取失控 | 配置 max_depth / max_pages；全局去重；默认分页 1 页 |
| Token 消耗过大 | 成本高 | HTML 预处理截断；只对必要内容调用 LLM |
| Prompt 泛化不足 | 不同网站效果差异大 | 先跑通 1~2 个网站，再迭代 3~5 轮 |
| 前后端联调问题 | 进度不同步 | 前端轮询 + 统一 API 响应格式 |

---

## 十一、配置项（config.yaml 初稿）

```yaml
# 存储
output:
  root_dir: "./output"
  naming_template: "{lowest_level}"  # 或 "{index}_{riqi}_{title}" 用于新闻
  max_filename_length: 200

# LLM
llm:
  provider: openai
  model: gpt-4o
  api_key: ${OPENAI_API_KEY}
  base_url: null
  temperature: 0.1
  max_tokens: 4096

# 抓取
fetch:
  httpx_timeout: 15
  playwright_timeout: 30
  user_agent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
  request_interval: 1.0
  retry_times: 3
  js_reader_fallback: true

# 分页与深度
limits:
  max_depth: null              # 默认不限制
  max_pagination_pages: 1      # 非新闻分页默认 1 页（用户可改）
  max_total_pages: null

# 验证
validation:
  enabled: true
  retry_once_on_fail: true

# 日志
logging:
  level: INFO
  file: "logs/crawler.log"

# 前端
frontend:
  poll_interval: 2.0           # 前端轮询间隔（秒）
```

---

## 十二、下一步行动

1. 确认更新后的 11 天计划与前端范围。
2. 确认 `max_pagination_pages: 1` 是否满足当前需求。
3. 开始 **M1：后端基础设施搭建**。
