# 运行本项目还缺什么 —— 环境搭建清单（SETUP CHECKLIST）

> 项目：`D:\fileprogram\agent-页面抓取web（2）\web_crawler`
> 技术栈：后端 FastAPI + LangGraph + LangChain；前端 Vue 3 + Vite + Element Plus
> 结论：代码本身已完整（后端 9 个里程碑全 ✅，前端已 `npm install` 并构建出 `dist/`）。
> 真正缺的是"能把它跑起来"的运行环境。

---

## 〇、现状（本机已有什么）

| 项目 | 状态 | 说明 |
|---|---|---|
| 前端依赖 (node_modules) | ✅ 已装 | 164 个包，含 vue/vite/element-plus，可直接 `npm run dev` |
| Node / npm | ✅ 有 | 托管 Node 22.22.2 + npm 10.9.7 |
| Git | ✅ 有 | 2.54.0 |
| 后端源码 | ✅ 完整 | tools/ services/ templates/ tests/ 全在 |
| **Python 解释器（后端用）** | ✅ 已装 | 系统已装 **Python 3.11.9**（`py` 启动器，C:\Windows\py.exe），与开发环境 cpython-311 同代 |
| **Python venv + 依赖** | ❌ 无 | 后端没有虚拟环境，未装 requirements.txt |
| **Playwright 浏览器** | ❌ 无 | 本机没有任何浏览器二进制（`ms-playwright` 目录不存在），动态抓取必崩 |
| **LLM 配置** | ⚠️ 需核实 | config.yaml 里模型名 `deepseek-v4-flash` + api_key 走环境变量 `${DEEPSEEK_API_KEY}` |
| **输出目录** | ❌ 不存在 | config 指向 `D:\fileprogram\...output_real`，本机无此路径 |

---

## 一、Python 解释器（后端必需）★✅ 已完成

- 已确认：系统已装 **Python 3.11.9**，带 `py` 启动器（`C:\Windows\py.exe`），`py -3.11` 可用，pip 24.0 / venv 模块均正常。
- 直接与开发环境（cpython-311）同代，**无需再安装**，后续用 `py -3.11` 建虚拟环境即可。

## 二、Python 虚拟环境 + 依赖 ★P0

- 后端无 venv，需创建并安装 `backend/requirements.txt`。
- 命令（按你选的解释器）：
  ```powershell
  cd D:\fileprogram\agent-页面抓取web（2）\web_crawler\backend
  # 若选 A（系统 3.11）
  py -3.11 -m venv venv
  # 若选 B（托管 3.13）
  # 若选 B（其他 Python，按需指定完整路径）
  # <path-to-python.exe> -m venv venv

  venv\Scripts\activate
  pip install -r requirements.txt
  ```
- ⚠️ **版本未锁定**：`requirements.txt` 只写了最小版本，没有 lock。现在 `pip` 会拉到最新 langgraph 0.2.x / 0.3.x，而代码是按某个具体版本写的。若新版 API 变动导致报错，再把关键包 pin 到 `langgraph==0.2.74`、`langchain==0.3.x`、`langchain-openai==0.2.x` 重装。

## 三、Playwright 浏览器（关键，必装）★P0

- 项目用 Playwright 做"动态兜底"抓取，大量企业官网是 JS 渲染，没有浏览器二进制会直接失败。
- 现状：本机无任何 Playwright 浏览器。
- 必须在**后端 venv 激活后**执行（用 venv 里的 playwright）：
  ```powershell
  venv\Scripts\activate
  playwright install chromium      # 约 150MB 下载，需联网
  # 若个别站点需要，可补：playwright install firefox / webkit
  ```

## 四、LLM 配置（config.yaml）★P1

现状：`config.yaml` 里已写了一个 DeepSeek key 和 `base_url: https://api.deepseek.com`。需你核实/修正：

- 模型名 `deepseek-v4-flash`：走代理/私有网关映射。若你的 key 走的是 DeepSeek 官方公开 API，需改成 `deepseek-chat` / `deepseek-reasoner`。
- ✅ **API key 已改为环境变量注入**：config.yaml 中 `api_key: ${DEEPSEEK_API_KEY}`，config.yaml 已被 .gitignore 排除，明文 key 不会入库。请在运行前设置环境变量 `DEEPSEEK_API_KEY`。
- 用自己的 key：直接替换 `api_key` 字段即可。

## 五、输出目录（必改/必建）★P0

- `config.yaml` 的 `output.root_dir` 指向 `D:\fileprogram\agent-页面抓取web（2）\web_crawler\backend\tests\output_real`，本机不存在。
- 二选一：
  - 创建该目录（需确认 D: 盘存在）；或
  - 改成实际存在的路径，例如 `D:\fileprogram\agent-页面抓取web（2）\web_crawler\backend\output`（该目录**已存在**）。
- 任务跑起来后，标准化 HTML 就写到这里。

## 六、启动运行（两步并行）★P0

```powershell
# 终端 1 —— 后端（venv 已激活）
cd D:\fileprogram\agent-页面抓取web（2）\web_crawler\backend
python main.py
# → http://localhost:8000

# 终端 2 —— 前端
cd D:\fileprogram\agent-页面抓取web（2）\web_crawler\frontend
npm run dev
# → http://localhost:5173 （Vite 代理 /api 到 8000）
```
打开 `http://localhost:5173` 即可使用。

## 七、验证（可选但建议）★P2

```powershell
# 后端测试（backend 目录下，venv 激活）
python tests/test_m1.py
python tests/test_m2.py
... # 直到 test_m9_integration.py

# 前端测试（frontend 目录下）
node ./node_modules/vitest/vitest.mjs run
```

---

## 优先级汇总

- **P0（不装跑不起来）**：① Python 解释器 —— **已满足（系统 3.11.9）** ② 建 venv + 装 requirements ③ Playwright chromium ④ 输出目录（建或改 config）
- **P1（影响结果正确性）**：⑤ LLM 模型名/key 核实 ⑥ config 输出路径修正
- **P2（可选优化）**：⑦ 依赖版本 pin ⑧ key 改走环境变量 ⑨ 跑测试套件

---

## 待你确认：是否开始执行安装

环境判断已完成，Python 3.11.9 已就位。剩下要做的（均需在"确认后"才动手）：

1. `py -3.11 -m venv venv` + `pip install -r requirements.txt`
2. `playwright install chromium`
3. 处理输出目录（建 `D:\fileprogram\agent-页面抓取web（2）\web_crawler\backend\tests\output_real` 或改 config 指向 `D:\fileprogram\agent-页面抓取web（2）\web_crawler\backend\output`）
4. （建议）核实 `config.yaml` 的模型名 `deepseek-v4-flash` 是否匹配你的 API 网关；api_key 已走环境变量 `${DEEPSEEK_API_KEY}`

按你"先给清单、确认后再动手"的习惯，以上我不会自动执行，等你点头。
