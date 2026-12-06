---
name: std-pdf-to-markdown
description: >-
  将技术标准（GB、GB/T、ISO、行业标准、规范手册及扫描版/乱码 PDF）高质量转化为出版级 Markdown。
  内置 OXR-1.0 按体积动态分片与断点续传、云图与表格 base64 全量本地化、12 项国标排版与角标/公式/表注精修规则，
  以及 P2 四类质量自动体检探针与可选 MinerU 离线工程图库融合。当用户需要把 PDF 标准、扫描文档或复杂表格文档转为高质量 Markdown 时触发。
---

# 标准 PDF → 出版级 Markdown 双引擎转化技能

本技能封装了一套经过 161 份中国国家标准实战打磨的 **PDF → Markdown 最高质量流水线**，专为解决扫描件乱码、断链 CMap、复杂二维合并表、数学公式、上下角标、表底脚注及大文件断管问题而设计。

## 环境与依赖

- **Python 3.10+**，依赖仅需 `pymupdf`（以及系统自带 `curl`）：
  ```bash
  pip install -r scripts/requirements.txt
  ```
- **可选环境变量**（不填即可直接运行 OXR 官方免费端点）：
  - `OXR_API_BASE`：自定义 OXR 服务地址（默认 `https://free-oxr.somark.cn/api/v1`，也可指向局域网本地 GPU 服务）
  - `OXR_API_KEY`：自定义 OXR Key（官方免费端默认 `dummy`）
  - `MINERU_API_TOKEN`：仅在启用 `--with-mineru`（离线高清工程图库提取 / 极端兜底）时需要

## 标准执行流程（6 阶段闭环）

收到用户的 PDF 文件或目录后，按以下步骤执行：

### 1. 一键运行转化 CLI

- **单文件转化**：
  ```bash
  python scripts/convert_pdf_to_md.py --input "/path/to/standard.pdf" --output "/path/to/out_dir"
  ```
- **目录批量转化（自动支持断点续传）**：
  ```bash
  python scripts/convert_pdf_to_md.py --input "/path/to/pdf_folder" --output "/path/to/out_dir"
  ```
- **同时启用 MinerU 离线工程图库提取**（适合含大量曲线、光型图、标志牌的标准，需配置 `MINERU_API_TOKEN`）：
  ```bash
  python scripts/convert_pdf_to_md.py --input "/path/to/standard.pdf" --output "/path/to/out_dir" --with-mineru
  ```

CLI 会自动依次完成：
1. **动态分片视觉解析**：按 `≤ 7.5 MB / 片` 且 `≤ 10 页` 动态装箱；遇到单页超过 `7.5 MB` 的彩扫大页自动以 `200 DPI` JPEG 无损压降；单片结果实时落盘断点缓存（`chunks/`）；
2. **插图全量本地化**：下载所有 OXR 临时云图至 `<文档目录>/assets/`，并将 HTML 表格内联 `data:image/...;base64` 图片自动解包落地；
3. **12 项 V2 格式精修（D01～D12）**：
   - 剥离水印、重复页眉与《目次》点线页；
   - 修复三重 `$$` 与双层嵌套 `$$\n\n$$` 块公式奇偶错位；
   - 将 HTML 表格内及普通行内 `$...$` 转为清爽工程文本，清洗 `\surd`→`√`、`\bigcirc`→`○`、`\sim`→`～`、`\mathrm Hz`→`Hz` 等裸 LaTeX；
   - 将表格与标引说明中的变量下标统一还原为原生 `<sub>`（如 `a<sub>1</sub>`、`E<sub>R</sub>`）；
   - 将表内/表外 `a～z` 字母表脚注及数字页底脚注（`^7)`、`[^26]:`）统一还原为标准 `<sup>`；
   - 将表格最底部跨列长注释外提至 `</table>` 下方整行换行展示并自动去重；
   - 严格按 1～4 级（`##`～`#####`）及附录子节（`### F.1`）规整标题，长正文误标 `#` 自动剥离。

### 2. 自动质量体检（P2 四类探针）

转化完成后，CLI 会自动调用 `scripts/probe_quality.py` 输出质检报告（也可单独运行）：
```bash
python scripts/probe_quality.py --input "/path/to/out_dir"
```
重点核查四类异常：
- **A 类（图文表漏图）**：表头含 `图形/图样/标志/符号/示意` 但对应列出现空 `<td></td>`；
- **B 类（异常空表）**：非空白记录表出现大面积（如 >600 格）空单元格（常见于时序图被误识为空表）；
- **C 类（疑似漏表）**：正文声明表题数 ≥ 3 但 HTML `<table>` 不足一半；
- **D 类（公式残余）**：奇数个 `$$` 或表内残留裸 LaTeX。

### 3. 异常处理与人工/视觉点修指引

- 若探针报告 **0 项 A/C/D 告警**：直接交付最终 Markdown 与 `assets/` 目录即可。
- 若命中 **A 类图文表漏图**：使用 `scripts/probe_quality.py --extract-page <pdf> <页码> <输出目录>` 从原 PDF 按 200 DPI 无损切出该页嵌入原图，对照原图核验说明文字并回填至对应 `<td>`（详见 `references/defect_ledger_sop.md` 中的 D08 案例）。
- 若命中 **D 类奇数 `$$`**：定位孤立的 `$$` 行，确认是相邻双公式合并还是缺少闭合 `$$`，补齐配对后重新复测。

## 产出物结构

```text
<output_dir>/
└── <标准文件名>/
    ├── <标准文件名>.md          # 最终出版级 Markdown
    ├── assets/                 # 本地化插图 + 解包的表格内嵌 PNG
    │   └── mineru_diagrams/    # （启用 --with-mineru 时）离线高清工程切图 + index.json
    └── _cache/                 # 分片断点缓存（重跑自动跳过已完成分片）
```

详细缺陷案例与调优经验见 [references/defect_ledger_sop.md](references/defect_ledger_sop.md)。
