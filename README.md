# Auto Reg Workbench — 汽车法规知识库与《公告》视同判定工作台

面向中国汽车法规认证（Homologation / 工信部《公告》准入）工程师的**本地结构化法规知识库、同一型式（《附3》）视同判定与跨部委冲突核查工作台**。

> 与传统的「PDF 切片 + 向量检索（RAG）」不同，本项目把强制性国标、行业标准与工信部 2026《公告》准入/视同规则编译为**条款级结构化 SQLite + FTS5 知识库与原版二维 HTML 表格**，再通过确定性四层连坐召回驱动大模型推演（未配置 API Key 时亦可离线直出原文与工程判据）。

---

## 核心能力

- **结构化法规知识库（零切片失真）**：保留国标条款树层级、原版二维 HTML 限值表、数学公式与上下标，支持 `GB`、`GB/T`、`JT/T`、`GA`、`HJ`、`MIIT《公告》` 等多法源增量编译入库。
- **《附3》同一型式视同与换件推演**：按行业习惯自动去 `5.` 称呼为「第 XX 项」，新旧版并存时默认锚定最新版，过滤条款顺延与年代号噪音，聚焦实质技术条件变更。
- **跨部委双轨冲突核查**：围绕同一车型自动联动比对**工信部（GB /《公告》）**、**交通部（JT/T 营运达标）**、**公安部（GA 查验与安检）**及**生态环境部（HJ 排放/监控）**的指标差异与过渡期时间差。
- **本地 Web 工作台 + 专家纠错闭环**：零重型框架依赖（纯 Python 标准库 HTTP 服务 + 单页前端），支持按「车型 × 动力 × 业务场景」筛选提问；内置 5 项问答质量自动探针与网页一键纠偏热注入。
- **强类型契约与自动化 CI 护栏**：通过 `engine/domain_types.py`、`tools/repo_lint.py`（L1–L8 静态/契约检查）与 29 项单元测试保障管线与数据库一致性。

---

## 快速开始

### 1. 环境准备
需要 **Python 3.10+**，安装 PDF 解析依赖：
```bash
pip install pymupdf pdfplumber
```

### 2. 配置大模型 API（可选）
复制环境变量模板并填入你的 OpenAI 兼容接口信息（支持 Gemini / DeepSeek / Claude / OpenAI 等聚合或官方端点）：
```bash
cp .env.example .env
```
> 也可以跳过此步，直接启动后在网页右上角 **「API 配置」** 中填写；即使不填 API Key，系统仍支持**本地确定性规则与法典原文直出模式**。

### 3. 启动本地网页工作台
```bash
.venv/bin/python engine/api_server.py
# 默认监听 http://127.0.0.1:8090/（支持 --host / --port 参数）
```
浏览器访问 `http://127.0.0.1:8090/` 即可按车型、动力与业务场景进行法规查询与视同判定。

### 4. 查看知识库状态 & 增量导入新标准 PDF
```bash
# 查看 SQLite 知识库已入库标准族、版本与条款统计
.venv/bin/python engine/db.py status

# 将新下载的标准 PDF 放入 inbox/ 后，依次运行通用增量编译、精修与合流入库：
.venv/bin/python engine/compile_inbox_incremental.py
.venv/bin/python engine/postprocess_ocr_markdown.py
.venv/bin/python engine/ingest_and_audit_regulations.py
```

### 5. 运行 Lint 与单元测试（CI）
```bash
.venv/bin/python scripts/ci_check.py
```

---

## 项目结构

```text
.
├── engine/
│   ├── api_server.py                 # Web API 服务、四层连坐召回路由器与问答引擎
│   ├── qa_issue_tracker.py           # 5 大问答质量自动探针与专家答案热注入账本
│   ├── db.py                         # SQLite + FTS5 知识库建表与状态查询
│   ├── domain_types.py               # 领域本体枚举、数据模型、23 组新旧版映射与校验器
│   ├── compile_inbox_incremental.py  # 通用增量 PDF 法规编译引擎
│   ├── ingest_and_audit_regulations.py # 全库合流入库、四层关联编织与跨部委冲突审计
│   ├── oxr_client.py                 # OXR-1.0 视觉解析客户端（动态分片、断点续传、图片本地化）
│   ├── mineru_client.py              # MinerU 云端解析客户端（兜底与离线工程图库）
│   ├── pdf_quality_pipeline.py       # 矢量二维表重建、条款树状态机、公式还原与 7 维质检
│   ├── postprocess_ocr_markdown.py   # D01–D12 国标 Markdown 格式精修引擎
│   └── probe_p2_table_anomalies.py   # 全库高危表格与公式异常只读巡检探针
├── web/
│   └── index.html                    # 本地单页工作台前端
├── tools/repo_lint.py                # L1–L8 静态、AST 与数据库契约 Linter
├── scripts/ci_check.py               # 一键 CI 校验入口
├── tests/                            # 29 项核心管线、领域规则与契约回归测试
└── reports/                          # 已生成的法规换版与准入深度分析报告
```

> 本地数据目录 `inbox/`（原始 PDF）与 `knowledge_base/`（编译产物与 `homologation.db`）已在 `.gitignore` 中排除，不会提交至代码仓库。

---

## Web API 速查

| 接口 | 说明 |
| :--- | :--- |
| `GET /` | 打开本地 Web 工作台界面 |
| `GET /api/meta` | 返回数据库统计、已入库版本列表、子系统桶与跨部委冲突摘要 |
| `GET /api/search?q=...` | 按关键词执行确定性四层证据包召回 |
| `POST /api/chat` | 执行法规问答 / 视同判定（支持 LLM 推理与离线兜底直出） |
| `GET / POST /api/issues` | 查询、记录或热注入专家纠偏账本 |
| `POST /api/config` | 保存/切换本地 `.env` 大模型 API 配置 |

---

## 相关项目

- **[std-pdf-to-markdown](https://github.com/jlcbk/std-pdf-to-markdown)**：从本项目抽离出的独立、零重型依赖「国标/扫描版 PDF → 出版级 Markdown」转换 CLI 与 WorkBuddy 技能包。
