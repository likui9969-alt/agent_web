# 企业官网网页抓取与标准化 HTML 生成 — 项目理解（以原文件为准 + 合理发挥）

> 理解原则：所有要求必须以 5 个原始文件为准；本文档中凡标注【发挥】的部分，属于为落地 LangGraph + LangChain 所做的合理设计补充，不属于原文硬性要求。

---

## 一、项目本质（原文推断）

这是一个**内容加工流水线**，不是单纯爬虫。

- 输入：企业官网根 URL（用户自然语言中给出）。
- 输出：
  - 按面包屑层级归档的标准化 HTML5 文件；
  - 每页一条结构化记录（含 gsmc/ywlx1-4/riqi/title/url/html 等字段）。
- 核心价值：抓取 → 页面类型判断 → 内容清洗 → 标准化 HTML 生成 → 本地归档 + 数据库记录。

【发挥】为支持断点续爬和状态管理，引入 SQLite 记录处理状态；为可配置性，引入 `config.yaml`。

---

## 二、输入与输出

### 2.1 输入（原文要求）

| 输入项 | 说明 | 来源 |
|---|---|---|
| 企业官网 URL | 用户文本中的官网根域名 | Coze 工作流 |
| 存储根路径 | `./output` | 执行规范 |

### 2.2 输出（原文要求 + 合理发挥）

| 输出项 | 说明 | 来源 |
|---|---|---|
| 标准化 HTML 文件 | 按层级落盘，首行含 url + 发布时间注释 | 执行规范、回写提示词 |
| 结构化记录 | gsmc/ywlx1-4/riqi/title/url/html 等字段 | 含数据库字段清洗提示词 |
| 日志 | 全流程记录 | 【发挥】 |
| 汇总报告 | 成功/失败/跳过统计 | 【发挥】 |

---

## 三、完整流程

### 3.1 节点 1：URL 全量抓取（6 步）

来源：执行规范。

1. 录入企业官网根域名总网址；
2. 识别面包屑导航，明确网站层级结构；
3. 提取官网所有一级、二级导航栏对应 URL；
4. 遍历已提取 URL，逐个抓取完整 HTML 源码；
5. 从抓取的 HTML 中二次提取所有嵌套 URL，防止二级导航下子页面遗漏；
6. 全局去重，以 JSON 数组格式输出有效 URL 列表。

【发挥】抓取工具采用三级降级：`httpx` → `Playwright/js_reader` → `fetchMarkdown`（话术文件提及），全部失败则跳过。

### 3.2 节点 2：逐 URL 内容处理（循环）

来源：Coze 工作流。

对每个 URL：
1. 抓取页面（默认非 JS，失败再启用 JS 渲染）；
2. LLM 判断页面类型；
3. 按类型分流处理；
4. LLM 提取/清洗内容；
5. 渲染为标准 HTML5；
6. 首行添加 url + 发布时间注释；
7. 按面包屑层级存文件；
8. 写入数据库；
9. 验证。

---

## 四、页面类型判断与处理（核心分支）

### 4.1 页面类型（原文要求，6 种）

来源：Coze 工作流。

| page_type | 含义 | next_action |
|---|---|---|
| `single_content` | 栏目本身就是内容页，固定介绍性正文，无列表和分页 | `extract_content` |
| `list` | 列表页，有多条详情链接，但无真实分页控件 | `extract_detail_links` |
| `list_with_pagination` | 带分页的列表页，既有详情链接又有分页控件 | `trace_pagination_then_extract_detail_links` |
| `detail` | 详情页/正文页，有明确标题和正文 | `extract_content` |
| `picture_list` | 图片列表页：图片≥5、标题与图片一一对应、无分页、少量详情链接 | `extract_picture_links` |
| `unknown` | 证据不足，无法可靠判断 | `manual_review_or_extract_content` |

### 4.2 关键规则（原文要求）

- 新闻栏目特殊规则：若 `ywlx1` 包含“新闻”二字，只采集当前页，不追溯历史分页（Coze 工作流）。
- `picture_list` 优先级最高，满足条件时必须判断为 `picture_list`（Coze 工作流）。
- 页面内部切换结构（tab、筛选、选项卡）不代表新页面类型或分页（Coze 工作流）。

### 4.3 列表/分页处理（原文要求）

- `list`：提取正文主体区域内容链接，输出 `detail_links`，编号格式为 `原index-序号`。
- `list_with_pagination`：先提取分页 URL，再逐页提取详情链接。
- 分页判断：只有链接文本或附近文本表现为分页控件时才认为是分页；不要仅因 URL 含 `page` 就判断为分页。

【发挥】非新闻分页列表可设置安全上限（如最多 N 页），防止无限翻页。该 N 值写入 `config.yaml`，默认不限制，由用户配置。

---

## 五、正文提取阶段（Coze 工作流核心）

### 5.1 输出格式（原文要求）

LLM 输出**结构化 JSON**，不是 HTML。关键字段：

```json
{
  "gsmc": "",
  "index": "原index",
  "ywlx1": "一级标题",
  "ywlx2": "二级标题",
  "ywlx3": "三级标题",
  "ywlx4": "四级标题",
  "riqi": "网页发布时间",
  "source": "来源",
  "author": "作者",
  "views": "浏览量",
  "title": "网页大标题",
  "title_style": {"color": "", "font_size": "", "font_weight": "", "text_align": ""},
  "url": "网页原网址",
  "zdr": "",
  "timestamp": "",
  "download_link": "",
  "content_blocks": [],
  "extract_status": "success"
}
```

### 5.2 content_blocks 类型（原文要求）

仅允许 6 种类型：`heading`、`paragraph`、`image`、`video`、`table`、`form`。

### 5.3 style_hint 限制（原文要求）

仅允许：`normal`、`bold`、`red`、`blue`、`center`、`section_title`、`image_center`、`image_gallery`、`basic_table`。

`style` 对象仅记录：`color`、`font_size`、`font_weight`、`text_align`。

### 5.4 图片规则（原文要求）

- 图片 URL 必须来自 `src`、`data-src`、`original-src`、`lazy-src` 等真实展示地址；
- 禁止自行拼接图片 URL；
- 相对路径必须转为绝对 URL；
- 不保留 logo、图标、二维码、客服图、广告图、装饰小图；
- `caption` 只能用页面真实可见标题/说明，不能用文件名、alt 文件名、悬浮文字。

### 5.5 标题规则（原文要求）

- 必须是真实正文主标题，不能用栏目名、导航名、分类名、面包屑、网站名；
- 优先级：正文区域真实主标题 → h1/详情页标题 → 页面 title 中一致部分 → 输入 title → 空字符串。

### 5.6 数据源分支（原文要求）

来源：Coze 工作流。

PC 端与 Wechat 端分别处理。Wechat 分支额外输出 `source_note`：
- `wechat_accessible`：可提取正文；
- `wechat_unavailable`：需要微信/小程序/登录/扫码，无法提取。

### 5.7 js_reader Fallback（原文要求）

- 默认 `js_reader=false`；
- 仅当页面为空、正文不完整、核心内容缺失、疑似动态渲染时，才启用 `js_reader=true`；
- 不要因为缺少发布时间、来源、作者、浏览量就判定抓取失败。

---

## 六、HTML 清洗阶段（两个清洗提示词）

### 6.1 两种模式（原文要求）

| 模式 | 输入 | 输出 | 来源 |
|---|---|---|---|
| 含数据库字段版 | `html_content` + `page_url` | 9 个键值对字段 + 完整清洗后 HTML | 含数据库字段清洗提示词 |
| 单页净化版 | 原始 HTML | 完整独立 HTML5 文件 | 单个页面清洗提示词 |

### 6.2 共同清洗规则（原文要求）

- 删除导航栏、页脚、侧边栏、广告、弹窗、搜索框、评论区、分页按钮等噪音；
- 删除 `div class="info_N"` 及其嵌套内容；
- 删除 `<script>`、`<style>`、`<link rel="stylesheet">`、`<iframe>`；
- 删除除图片外的所有 `<a>` 超链接；
- 保留 `<time>` 标签；
- 图片保留 `src`/`alt`，添加 `referrerpolicy="no-referrer"`，删除 `width`/`height`；
- 资源路径（图片、视频）转为绝对 URL；
- 不下载图片/视频到本地；
- 标题去重：保留首次出现的标题及其父容器；
- 图片去重：保留后出现的图片，删除前面的重复项；
- 标题居中；标题下正文大于 20 字时该正文也居中；只有大标题显示在最上边。

### 6.3 层级提取规则（原文要求）

- 唯一来源：面包屑导航；
- 识别 class/id 含 `breadcrumb`/`bread`/`path`/`location` 的容器；
- 忽略“首页”“主页”；
- 最多 4 级：`ywlx1`~`ywlx4`；
- 不足 4 级填“无”；
- 禁止用顶部主导航、正文 h1-h4、侧边栏当层级。

### 6.4 输出字段映射（原文要求）

| 中文名 | 英文字段 | 来源 |
|---|---|---|
| 公司名称 | `gsmc` | title/meta/logo |
| 一级栏目 | `ywlx1` | 面包屑第 1 层 |
| 二级栏目 | `ywlx2` | 面包屑第 2 层 |
| 三级栏目 | `ywlx3` | 面包屑第 3 层 |
| 四级栏目 | `ywlx4` | 面包屑第 4 层 |
| 发文日期 | `riqi` | `<time>`/meta/页面时间 |
| 文章 title | `title` | 页面 H1 |
| 网页 url | `url` | `page_url` |
| 清洗后的 html | `html` | LLM 清洗输出 |

### 6.5 异常规则（原文要求）

- 检测到非法内容（`<script>` 含 `eval`/`alert`、`<div class="ad">` 含 JS）：返回“无法处理非法内容”；
- 缺失核心内容：末尾标注 `⚠️ 警告：检测到缺失核心内容（如图片/视频），已跳过对应资源`；
- `<time>` 标签被误删：视为误删，需重新解析。

---

## 七、HTML5 生成规范

### 7.1 固定 CSS 参数（原文要求，存在矛盾已解决）

来源：执行规范为主，清洗提示词示例为参考。

| 参数 | 值 | 决策 |
|---|---|---|
| 全局字体 | `"Microsoft YaHei", sans-serif` | 原文一致 |
| 正文字号 | `16px` | 原文一致 |
| 行高 | `2` | 原文一致 |
| 容器最大宽度 | `900px` | 执行规范 900px 优先于示例 850px |
| 容器内边距 | `20px` | 清洗提示词示例 |
| 标题 | 居中 | 原文一致 |
| 信息区 | 灰色 `#666`，字号 `14px`，底部间距 `30px` | 执行规范 |
| 正文段落 | 首行缩进 `2em`，左对齐 | 原文一致 |
| 段落间距 | `margin: 18px 0` | 示例 |
| 图片 | `max-width: 100%`，居中，间距 `25px auto` | 示例 |
| 图片注释 | `14px` 灰色，底部间距 `20px` | 执行规范 |

### 7.2 页面结构（原文要求）

固定四大模块：
1. 标题区（h1，居中）；
2. 信息区（发布时间、阅读量、来源等，灰色，居中，底部间距 30px）；
3. 正文区（段落首行缩进 2em，图片居中 max-width:100%）；
4. 页脚元数据区（可选）。

### 7.3 首行注释（原文要求）

```html
<!-- url：对应页面完整原始链接 -->
<!-- 发布时间：年-月-日 时:分:秒（无时分秒则保留日期格式） -->
```

发布时间格式不强制，页面上显示什么就写什么。

---

## 八、文件存储规则（原文要求 + 合理发挥）

### 8.1 目录结构

```
<output_dir>\                    ← 配置化
└── {公司名称}\
    ├── {一级栏目}\
    │   ├── {二级栏目}\
    │   │   ├── {三级栏目}\
    │   │   │   ├── {四级栏目}\     ← ywlx4 为“无”时不建
    │   │   │   │   └── {页面标题}.html
    │   │   │   └── {页面标题}.html
    │   │   └── {页面标题}.html
    │   └── {页面标题}.html
    └── {页面标题}.html
```

### 8.2 文件命名（原文要求，存在多场景差异）

| 场景 | 命名方式 | 来源 |
|---|---|---|
| 通用 | 面包屑最低一级栏目/页面标题 | 执行规范 |
| 新闻（话术版） | 序号 + 日期 + 标题 | 话术文件 |
| 无面包屑 | 从导航菜单推断层级；推断不出用文章标题 | 执行规范、话术文件 |
| 重名 | 加数字后缀 `2、3、4...` | 执行规范 |

【发挥】支持命名模板配置，默认执行规范（最低一级标题），新闻场景可切换为“序号+日期+标题”。

### 8.3 文件名清洗（【发挥】）

去除非法字符 `\ / : * ? " < > |`，去除首尾空格，中文保留。

---

## 九、数据库设计（【发挥】但字段对齐原文）

```sql
CREATE TABLE pages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    gsmc        TEXT,
    ywlx1       TEXT,
    ywlx2       TEXT DEFAULT '无',
    ywlx3       TEXT DEFAULT '无',
    ywlx4       TEXT DEFAULT '无',
    riqi        TEXT,
    title       TEXT,
    url         TEXT UNIQUE,
    html        TEXT,
    file_path   TEXT,
    status      TEXT DEFAULT 'pending',
    page_type   TEXT,
    source_note TEXT,          -- wechat_accessible / wechat_unavailable
    error_msg   TEXT,
    retry_count INTEGER DEFAULT 0,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## 十、技术架构（【发挥】）

| 组件 | 选型 | 理由 |
|---|---|---|
| 流程编排 | LangGraph | 支持循环、分支、状态管理、断点续爬 |
| HTTP 抓取 | httpx | 轻量快速 |
| 动态渲染 | Playwright | 处理 JS 渲染页面 |
| 备用抓取 | fetchMarkdown | 话术文件提及 |
| LLM 调用 | OpenAI 兼容封装 | 支持模型切换 |
| 数据库 | SQLite | 轻量单文件 |
| 配置 | YAML | 可读性好 |

---

## 十一、LangGraph 图结构（【发挥】但映射原文流程）

```
[START]
  ↓
[extract_urls] ──→ url_list[]
  ↓
[loop over url_list]
  ├─→ [check_db] ──→ done? skip
  ├─→ [fetch_page] (httpx → Playwright → fetchMarkdown)
  ├─→ [classify_page] (LLM 判断 6 种类型)
  │     ├─ single_content/detail → [clean_content]
  │     ├─ list → [extract_detail_links] → push to queue
  │     ├─ list_with_pagination → [trace_pagination] → [extract_detail_links] → push
  │     ├─ picture_list → [extract_picture_links] → [clean_content]
  │     └─ unknown → log skip
  ├─→ [clean_content] (LLM 清洗)
  ├─→ [generate_html] (套模板 + 首行注释)
  ├─→ [save_file] (按层级落盘)
  ├─→ [save_db] (写 SQLite)
  └─→ [validate] (4 项对比)
  ↓
[summary_report]
  ↓
[END]
```

---

## 十二、抓取策略（【发挥】但基于原文精神）

| 级别 | 工具 | 触发条件 |
|---|---|---|
| 1 | httpx | 默认 |
| 2 | Playwright (js_reader=true) | 内容不完整、疑似动态渲染 |
| 3 | fetchMarkdown | 仍不完整 |
| 4 | 跳过 | 全部失败 |

【发挥】请求间隔 1-2 秒，超时：httpx 15s，Playwright 30s，LLM 60s。

---

## 十三、强制验证（原文要求 + 【发挥】）

来源：话术文件。

每个 HTML 生成后必须与原网页对比：
1. 文字内容是否一致；
2. 段落位置是否正确；
3. 图片/视频是否存在；
4. 图片/视频位置是否正确。

不一致则重新生成。文件数量校验：生成数 = 应处理数 - 跳过数。

---

## 十四、明确不做的事（【发挥】但基于原文精神）

| 不做 | 理由 |
|---|---|
| 图片/视频下载到本地 | 原文要求保留原始 URL |
| 代理池 | 爬不动就跳过 |
| 并发（第一版） | 先串行跑通 |
| 新闻列表翻页 | 原文明确只取当前页 |
| 登录态页面 | 跳过 |
| PDF/文件下载 | 跳过 |
| 天眼查接口 | 原文未提及 |

---

## 十五、关键矛盾点与决策（原文冲突处）

| 矛盾 | 原文依据 | 建议决策 |
|---|---|---|
| 容器宽度 900px vs 850px | 执行规范 900px，清洗示例 850px | 以执行规范 900px 为准 |
| 新闻文件命名：最低一级标题 vs 序号+日期+标题 | 执行规范 vs 话术文件 | 默认执行规范；支持模板配置 |
| 网格产品页：独立 HTML vs 单 HTML 内交互 | 执行规范 vs 话术文件 | 默认独立 HTML；话术场景作为可选模式 |
| 外部超链接：删除 vs 示例保留 | 规则 vs 示例 | 以规则为准，删除除图片外的所有 `<a>` |
| 非新闻分页：不限制 vs Qwen 的 4 页 | 话术文件 wjjczx 要求“全部提取” | 默认不限制，通过配置设上限 |

---

## 十六、Qwen 理解中需要修正的要点

1. **LLM 输出格式**：不是全部键值对，只有清洗阶段是键值对；导航识别、页面类型判断、链接提取等阶段要求 JSON。
2. **页面类型**：必须是 6 种（single_content/list/list_with_pagination/detail/picture_list/unknown），不能简化为新闻/产品/图片/单页。
3. **新闻只取当前页的判断依据**：是 `ywlx1` 包含“新闻”二字，不是泛泛的“新闻列表页”。
4. **Wechat 分支**：原文有独立提示词和 `source_note` 字段，Qwen 遗漏。
5. **`content_blocks` 结构化输出**：原文正文提取阶段要求输出 6 种类型 + `style_hint` 限制，Qwen 未体现。
6. **无日期/无标题**：原文要求输出空字符串，不得编造；Qwen 改用抓取日期/URL 片段，不符合原文。
7. **预处理删除 `<script>`**：与非法内容检测冲突，需保留给 LLM 检测或改由代码端检测。
8. **分页上限 4 页/递归 3 层/天眼查**：属于 Qwen 自主发挥，需明确是否采纳。

---

## 十七、总结

- **原文是规则**：6 种页面类型、`ywlx1` 含“新闻”只取当前页、面包屑是唯一层级来源、首行双注释、键值对/JSON 分阶段输出，这些不能改。
- **发挥是设计**：SQLite、config.yaml、三级抓取降级、日志、汇总报告、命名模板、验证重试等，是为了把原文要求落地到 LangGraph + LangChain 而做的合理补充。
- **下一步**：确认是否采纳 Qwen 自主添加的约束（分页上限、递归层数、天眼查等），然后可以开始按本理解拆分节点和提示词。
