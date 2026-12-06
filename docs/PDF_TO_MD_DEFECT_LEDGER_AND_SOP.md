# 国标 PDF → Markdown 审查缺陷台账与全库推广 SOP

> **维护目的**：集中记录人工抽查各类国标（`GB 12676`、`GB 13392`、`GB 1589`、`GB 21670` 等）时暴露出的全部真实转换缺陷、已固化的自动化修复代码位置、全库推广状态，以及下一阶段待推广增强项，确保每一次人工审查的经验都永久沉淀到流水线中。
>
> **最后更新**：2026-11-24

---

## 一、人工审查发现的全部缺陷与固化修改方案（11/11 已代码化）

| 编号 | 发现来源标准 | 审查发现的真实问题 | 根因定位 | 固化修复方案 & 代码位置 | 全库推广状态 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **D01** | `GB 12676—2014` | 扫描/断链 CMap PDF 用 Tier 1 / Apple Vision 转换后公式崩坏、表 7 错位、水印残留 | 33 份 PDF 存在 `ToUnicode CMap` 断链；Apple Vision 无法恢复二维表格与复杂分式 | 升级分流阈值（`zh_ratio ≥ 0.12` 且 `garbled_ratio ≤ 0.005`）；主力切换 **`OXR-1.0`**（单并发 + `--http1.1` + `repetition_penalty=1.08`）。<br>代码：`engine/compile_inbox_incremental.py`、`engine/oxr_client.py`、`engine/upgrade_tier2_to_oxr.py` | **已全库推广**（62/62 扫描件 100% OXR-1.0） |
| **D02** | `GB 12676—2014` | HTML 表格与正文中出现大量原始难读 LaTeX（`$ \leqslant {0.15v} + \frac{{100}}{30}\times \frac{{v}^{2}}{130} $`、`$E_{\text{R}}$`、`$x/\%$`） | Markdown 渲染器不渲染 HTML `<table>` 内的 `$...$`，且 OXR 输出带双花括号与多余空格 | 建立独立后处理精修引擎，将表内与简单行内 `$...$` 无损转为清爽工程文本（`≤ 0.15v + (100/30) × (v²/130)`、`x/%`、`m/s²`），仅保留复杂块公式 `$$...$$`。<br>代码：`engine/postprocess_ocr_markdown.py` (`latex_to_clean_engineering_text`) | **已全库推广**（209/209 份，未清洗行内 `$...$` 降为 0） |
| **D03** | `GB 13392—2023` (92.67 MB) | 超大体积彩扫 PDF 提交 OXR 同步接口触发 `curl error (55) Broken pipe` 失败 | 原分片按固定 `chunk_size=10` 页切分，彩扫页均 2.4 MB，10 页切片超 25 MB 撞网关上限 | 升级为**按体积动态装箱分片（`≤ 7.5 MB/片`）** + 超大单页自动 `200 DPI` JPEG 重采样压缩 + **单片级断点续传 (`chunks/chunk_XXXX_YYYY.json`)** + `code 1133` 自动退避重试。<br>代码：`engine/oxr_client.py` (`_plan_dynamic_chunks`, `_save_recompressed_single_page`) | **已固化至 OXR 主引擎**（92.67 MB 实测 13 片零报错） |
| **D04** | `GB 12676` / `GB 13392` / `GB 1589` / `GB 21670` | OXR 正文插图仅保留临时云端 URL（存在 404 裂图风险），且未导出离线工程曲线/示意图库 | OXR 返还远端临时 PNG 链接；MinerU 虽正文会丢条款点/吞数字，但离线高清切图能力极强 | 建立**双引擎融合架构**：① 自动下载全部 OXR 云图至本地 `assets/`（566 张 0 失败）；② 用 `MinerU Cloud v4` 为曲线/标志牌密集标准归档离线高清工程图库 `assets/mineru_diagrams/` + `index.json`；③ OXR 极端失败时自动降级 MinerU 兜底。<br>代码：`engine/localize_and_fuse_assets.py`、`engine/oxr_client.py` (`localize_oxr_images`) | **云图本地化 209/209 完成**；MinerU 图库已完成 5 份标杆标准，其余按需扩面 |
| **D05** | `GB 13392—2023` | OXR 将表格内嵌标志牌小图以 `data:image/png;base64,...` 直接写入 Markdown，单文件膨胀至 `1.05 MB` | OXR 表格内图默认内联 base64，撑爆编辑器与 SQLite 上下文 | 在 `localize_oxr_images()` 中新增内联 `base64` 自动解包落地至 `assets/table_img_<sha1>.png` 并改写 `src`（`GB 13392` 从 `1.05 MB` 瘦身至 `50 KB`）。<br>代码：`engine/oxr_client.py`、`engine/localize_and_fuse_assets.py` | **已全库推广**（209/209 份，0 处 base64 残留） |
| **D06** | `GB 13392—2023` 第 7 页 | 表格表头 `a_1`～`a_4`、标引序号说明 `a_1——` 未显示为真实下标；表头 `厚度a` 丢失上标脚注格式 | 原后处理将下标转为了 ASCII 下划线 `a_1`；OCR/OXR 将表头脚注上标压平为普通字母 `a` | ① 表格与正文标引说明中的工程变量下标统一还原为原生 **`<sub>`**（`a<sub>1</sub>`、`l<sub>1</sub>`、`E<sub>R</sub>`）；② 新增**国标 `GB/T 1.1` 表脚注上下文识别器**，依据表底脚注声明自动将 `厚度a` → `厚度<sup>a</sup>`、`7 000a` → `7 000<sup>a</sup>`。<br>代码：`engine/postprocess_ocr_markdown.py` (`restore_html_table_subscripts_and_footnotes`) | **已全库推广**（209/209 份） |
| **D07** | `GB 13392—2023` 检验项目表 | 表格与表注中残留 `\surd`、`\bigcirc`、`\sim` 及裸 `\pm`、`\mathrmFF` 等 LaTeX 命令 | 符号映射表不完整，且中文字符在 Python 正则中被视作 `\w`，导致 `\surd\b` 无法匹配 `\surd为` | 改用 `(?![a-zA-Z])` 负向前瞻边界，全量补齐 `\surd`→`√`、`\bigcirc`→`○`、`\sim`→`～`、`\textdegree`→`°`、`\mathrm{...}`、`\timesCO` 等符号映射。<br>代码：`engine/postprocess_ocr_markdown.py` (`bare_latex_repls`) | **已全库推广**（209/209 份） |
| **D08** | `GB 13392—2023` 表 B.1 | 密集彩色图文表（第 19 页 `04`～`07`、第 22 页 `15`～`18`）整页空单元格漏图；`09` 毒性气体与 `14` 遇水易燃出现底色串行幻觉 | 单页排布 4 行高饱和度彩图时 OXR 表格内图检测器静默跳过，且邻行文字串行 | ① 已对 `GB 13392` 从原 PDF 200 DPI 无损切图补全全部 11 处缺陷；② 沉淀为**「HTML 表格空单元格自动巡检探针」**，并在第二阶段接入 **VLM 原图视觉精校器**自动兜底复核。 | `GB 13392` 已修复；**全库自动视觉精校待第二阶段推广（见下表 P2）** |
| **D09** | `GB 1589—2016` 表 2/3/4 | 上标风格不统一（`12 000<sup>f</sup>` 与 `17 100^g`、`20 000^h` 混杂）；表外 `^d`/`^g`/`^h` 未转上标 | 表脚注正则此前仅匹配 `[a-f]` 且未覆盖 `</table>` 外部的独立表注行 | 字母脚注识别范围扩展至全字母 **`a～z`**，同时支持数字末尾（`17 100^g`）及表外独立表注行（`^g 长头...` → `<sup>g</sup> 长头...`），并修复重复运行幂等性。<br>代码：`engine/postprocess_ocr_markdown.py` | **已全库推广**（209/209 份，残留 `^a-z` 降为 0） |
| **D10** | `GB 1589—2016` `4.1.1.2` / `4.2.1` | 表格最底部跨整行的长注释在 Markdown 渲染器中缩在最左侧窄列，且 OXR 在表内表外重复输出 | Markdown 渲染器在 `rowspan` + `colspan` 混排时易压缩或剥离 `colspan`，导致长注释被挤入第 1 列 | 新增 **`lift_table_bottom_notes_outside()`** + **`_dedup_echoed_notes()`**：按国标纸质版规范将表底跨列注释自动外提至 `</table>` 下方，以整行宽度引用块 `>` 逐条换行展示，并自动去重。<br>代码：`engine/postprocess_ocr_markdown.py` | **已全库推广**（209/209 份） |
| **D11** | `GB 21670—2025` | ① 原 Tier 1 提取存在大量硬换行；② 重跑 OXR 后残留数字页底脚注 `^7)`、`[^26]: 7）...`；③ 同级条款字号不统一（`6.1.4.1` 过大、`6.1.3.2` 为小字） | ① 原生 PyMuPDF 保留物理行断行；② OXR 用 PDF 页码作脚注 ID（`[^26]:`）；③ 3 级与 4 级标题均被映射为 `####` | ① 关键原生强标按需升级 OXR 双引擎重转；② 正文 `^7)` → `<sup>7)</sup>`，页底 `[^26]: 7）...` → `> <sup>7)</sup> ...`；③ 严格按深度分级（1 级 `##` / 2 级 `###` / 3 级 `####` / **4 级及以上小标题 `#####`**），长正文误标 `#` 自动剥离还原。<br>代码：`engine/postprocess_ocr_markdown.py` (`normalize_heading_hierarchy`) | **规则已全库推广（209/209 份）**；其余 Batch 5 原生硬换行强标待按需批量升级 OXR（见下表 P1） |
| **D12** | `GB 21670—2025` 公式(5)/(20) & 附录 E/F（及全库 17 份标准） | ① 块级公式后出现 `KaTeX parse error: Expected 'EOF', got '#'`，吞掉后续 `附录 F`；② `6.5.1.4` 出现嵌套空块 `$$\n\n$$\nS=...\n$$\n\n$$` 导致公式不渲染 | `oxr_client.py` 行内点线公式正则与外层 `$$` 叠加，生成三重 `$$`（`$$ \tag{20}\n$$`）或双层嵌套 `$$\n\n$$` | ① 在 `oxr_client.py` 严格排除 `$$` 并加三重/双层嵌套 `$$` 兜底修复；② 在 `postprocess_ocr_markdown.py` Step B0 循环归并 `$$\n\n$$` → `$$` 并修复 `$$ \tag{...}` 错配；③ 扩展 `normalize_heading_hierarchy` 覆盖附录子节 `# F.1` → `### F.1`。<br>代码：`engine/oxr_client.py`、`engine/postprocess_ocr_markdown.py` | **已全库推广**（209/209 份，全库 17 份 92 处嵌套 `$$` 全部清零） |

---

## 二、下一阶段待推广实施的 3 项增强工程（随时可一键启动）

| 优先级 | 推广项 | 解决的核心痛点 | 执行方式 |
| :--- | :--- | :--- | :--- |
| **P1** | **Batch 5 核心原生强标按需升级 OXR 重转** | 消除类似 `GB 21670—2025` 原生 PyMuPDF 提取带来的物理硬换行与公式丢失（目前 Batch 5 剩余 56 份原生 PDF，可优先挑核心强标如 `GB 4785`、`GB 38900`、`GB/T 27930.2` 等升级） | 直接调用 `engine/upgrade_tier2_to_oxr.py`（已内置动态分片 + 断点续传 + 全套精修） |
| **P2** | **图文表格「空单元格探针 + Gemini VLM 原图视觉精校器」** | 彻底根治类似 `GB 13392` 表 B.1（04~07 漏图、09/14 底色幻觉）以及极少数无表底说明的纯视觉角标/合并单元格瑕疵 | 自动定位高危表格页 → 渲染 200 DPI 原图 + HTML 表格草稿送 Gemini 多模态做 Visual Diff 终审与精准修补 |
| **P3** | **重点标准 MinerU 离线高清工程图库扩面 & 双引擎限值交叉验算** | 为灯光/制动/碰撞/尺寸/标志牌类核心国标补齐离线 `assets/mineru_diagrams/`，并自动比对 OXR × MinerU 表格关键限值数字，不一致即告警 | 批量调用 `engine/mineru_client.py` + `engine/localize_and_fuse_assets.py` |
