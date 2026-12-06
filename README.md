# 中国汽车法规认证与 AI 技术分析平台 (Homologation Intelligence Platform)

本项目是一个面向汽车法规认证（Homologation）工程的**全生命周期法规演进追踪、多源政策对标与 AI 冲突/合规推演平台**。

## 1. 核心架构与目录结构

```text
homologation/
├── inbox/                          # 📥 原始文件投递区（直接放入 PDF / Word / Excel / PPT / Markdown）
│   └── GB_7258/                    # 标杆样板投递夹：放入 GB 7258-2017、GB 7258-2026(各版草稿/正式版)、编制说明与解读
├── knowledge_base/                 # 🗂️ 结构化知识库（文件卡片 + SQLite 单文件全文/图谱数据库）
│   ├── homologation.db             # SQLite + FTS5 核心数据库（供 AI 与未来 Web 界面共用）
│   ├── regulations/                # ① 规制与政策域（国标GB、部委准入、省市补贴/路权政策、海外法规、伴生解读）
│   │   └── CN/GB/GB_7258/          # GB 7258 标准族档案（含 family.yaml, editions/, interpretations/, diffs/）
│   ├── products/                   # ② 产品与配置域（车型平台参数、配置表、系统技术方案）
│   ├── evidence/                   # ③ 试验与证据域（强检报告、摸底数据、认证证书抽取卡片）
│   └── operations/                 # ④ 流程与经验域（认证申报SOP、台架排期能力、历史征求意见反馈台账）
├── schemas/                        # 🧩 统一本体与插件式文档抽取模板
│   ├── ontology.yaml               # 四大实体域与三维检索坐标（法域/时效阶段/车辆与系统标签）定义
│   └── profiles/                   # 插件式抽取轮廓（技术标准、伴生解读、区域行政/补贴政策、检验报告与产品SOP）
├── engine/                         # ⚙️ 核心存储与多手段质量补齐编译引擎
│   ├── db.py                       # 数据库初始化、状态查询与检索工具
│   ├── mineru_client.py            # MinerU 云端视觉 AI 解析客户端（含本地缓存）
│   ├── pdf_quality_pipeline.py     # v3.0 多手段质量补齐流水线（物理坐标级表格剥离、矢量二维表重建、公式LaTeX还原、七维质量门禁）
│   └── compile_gb7258.py           # GB 7258 双版本编译器（输出纯净完整还原全文、章节卡片、对照手册与 SQLite 入库）
├── docs/                           # 📘 项目工程经验与方法论沉淀
│   └── PROJECT_ENGINEERING_EXPERIENCE_PLAYBOOK.md # 架构设计、PDF解析踩坑记录与多手段质量补齐工程手册
├── skills/                         # 🤖 AI 核心分析工作流定义
│   ├── draft-review-feedback.md    # 工作流一：新旧标准/多阶段草案差异对比、产品/SOP冲突检测与征求意见生成
│   └── cross-standard-trace.md     # 工作流二：跨标准合规问答、配置变更试验推演与正文+解读穿透溯源
└── reports/                        # 📊 AI 输出的分析报告、新旧版对比表、征求意见反馈表
```

## 2. 快速开始（以首个标杆样板 `GB 7258-2026 vs 2017` 为例）

1. **投递文件**：将手头的 `GB 7258-2017`、`GB 7258-2026`（或各阶段讨论稿/征求意见稿/报批稿）、配套《编制说明》或《解读文件》放入 `inbox/GB_7258/` 目录。
2. **查看数据库状态**：
   ```bash
   python3 engine/db.py status
   ```
3. **触发 AI 编译与分析**：告诉 AI 助手已完成文件投递，即可自动解析入库，并生成章节/条款级新旧对比与征求意见冲突分析报告。
