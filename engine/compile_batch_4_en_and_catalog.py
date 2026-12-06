#!/usr/bin/env python3
"""
Batch-4 专用编译引擎：5 份英文译本标准 PDF 与 212 页《汽车标准法规目录(2022)》高保真编译与结构化索引生成
职责：
1. 针对 5 份原生英文版汽车标准（GB 24545-2019 EN, GB 26512-2021 EN, GB 38262-2019 EN, GB 4785-2019 EN, JT/T 1242-2019 EN）：
   - 物理坐标级剥离页眉页脚（如 "October/ 2019", "ACEA Translation ... For Reference Purposes Only", "JT/T 1242-2019" 及独立页码）；
   - 使用 pdfplumber 提取所有二维表格（自动合并跨页续表、还原 rowspan/colspan）并转化为 HTML <table>，同时物理剔除表格框内散乱文本；
   - 原位修复英文版中拆散或图片化的数学公式为标准 LaTeX ($$ ... $$) 与上下标；
   - 按英文条款号（Foreword/Preface, 1 Scope, 2 Normative references, 3 Terms and definitions, 4..., Annex A..., A.1..., Bibliography）
     利用树状单调递增状态机切分条款树，输出 document.md 与 clauses.json；
   - 自动提取全部引用的 GB, GB/T, QC/T, JT/T, ISO, ECE / UN R, IEC, CISPR 标准号，并与已编译的中文版标准进行条款级中英对照锚定 (cn_en_alignment.json)。
2. 针对 212 页《汽车标准法规目录(2022).pdf》：
   - 完整提取前言、目次、第一部分（汽车强制性标准 & 汽车推荐性标准）、第二部分（ISO/IEC/EU/UN R/GTR/FMVSS/SAE/JIS/JASO）、
     第三部分（馆藏英文文本目录）、第四部分（标准号索引），输出高保真 document.md 与 clauses.json；
   - 解析其中列出的全部国家标准（GB / GB/T / GB/Z）和行业标准（QC/T / JT/T / HJ 等）条目，生成权威结构化索引字典
     catalog_index_2022.json（含标准号、标准族代号、年代号、状态、强制/推荐属性、标准名称、代替标准、归口专业领域、细分领域、是否馆藏英文版等）。
3. 汇总输出批次清单 knowledge_base/operations/batch_4_manifest.json（严禁直接写 homologation.db，避免并行锁冲突）。
"""

import html
import json
import re
from pathlib import Path
import pdfplumber
import pymupdf

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INBOX_DIR = PROJECT_ROOT / "inbox"
REGULATIONS_DIR = PROJECT_ROOT / "knowledge_base" / "regulations"
OPERATIONS_DIR = PROJECT_ROOT / "knowledge_base" / "operations"


EN_TARGETS = [
    {
        "filename": "GB24545-2019 Requirements and test methods of speed limitatiation system for motor vehicles-en.pdf",
        "clean_filename": "GB_24545-2019_EN.pdf",
        "standard_code": "GB 24545-2019 (EN)",
        "family_code": "GB 24545",
        "agency": "GB",
        "std_family": "GB_24545",
        "edition": "2019_EN",
        "cn_edition": "2019",
        "title_cn": "车辆车速限制系统技术要求及试验方法",
        "title_en": "Requirements and test methods of speed limitation system for motor vehicles",
        "publish_date": "2019-10-14",
        "effective_date": "2020-07-01",
        "replaces": ["GB/T 24545-2009"],
        "foreword_page_start": 1,  # 0-indexed page 1 (Page 2)
        "body_page_start": 3,      # 0-indexed page 3 (Page 4)
        "rel_output_dir": "CN/GB/GB_24545/editions/2019_EN",
        "rel_cn_dir": "CN/GB/GB_24545/editions/2019",
    },
    {
        "filename": "GB26512-2021 The protection of the occupants of the cab of  commercial vehicle.pdf",
        "clean_filename": "GB_26512-2021_EN.pdf",
        "standard_code": "GB 26512-2021 (EN)",
        "family_code": "GB 26512",
        "agency": "GB",
        "std_family": "GB_26512",
        "edition": "2021_EN",
        "cn_edition": "2021",
        "title_cn": "商用车驾驶室乘员保护",
        "title_en": "The protection of the occupants of the cab of commercial vehicle",
        "publish_date": "2021-02-20",
        "effective_date": "2022-01-01",
        "replaces": ["GB 26512-2011"],
        "foreword_page_start": 2,  # Page 3
        "body_page_start": 3,      # Page 4
        "rel_output_dir": "CN/GB/GB_26512/editions/2021_EN",
        "rel_cn_dir": "CN/GB/GB_26512/editions/2021",
    },
    {
        "filename": "GB38262-2019 Flammability of interior materials for buses.pdf",
        "clean_filename": "GB_38262-2019_EN.pdf",
        "standard_code": "GB 38262-2019 (EN)",
        "family_code": "GB 38262",
        "agency": "GB",
        "std_family": "GB_38262",
        "edition": "2019_EN",
        "cn_edition": "2019",
        "title_cn": "客车内饰材料的燃烧特性",
        "title_en": "Flammability of interior materials for buses",
        "publish_date": "2019-10-14",
        "effective_date": "2020-07-01",
        "replaces": [],
        "foreword_page_start": 2,  # Page 3
        "body_page_start": 3,      # Page 4
        "rel_output_dir": "CN/GB/GB_38262/editions/2019_EN",
        "rel_cn_dir": "CN/GB/GB_38262/editions/2019",
    },
    {
        "filename": "GB4785-2019 Provisions for installation of the external lighting and light-signalling devices for motor vehicles and their trailers.pdf",
        "clean_filename": "GB_4785-2019_EN.pdf",
        "standard_code": "GB 4785-2019 (EN)",
        "family_code": "GB 4785",
        "agency": "GB",
        "std_family": "GB_4785",
        "edition": "2019_EN",
        "cn_edition": "2019",
        "title_cn": "汽车及挂车外部照明和光信号装置的安装规定",
        "title_en": "Provisions for installation of the external lighting and light-signalling devices for motor vehicles and their trailers",
        "publish_date": "2019-12-17",
        "effective_date": "2020-07-01",
        "replaces": ["GB 4785-2007"],
        "foreword_page_start": 1,  # Page 2
        "body_page_start": 3,      # Page 4
        "rel_output_dir": "CN/GB/GB_4785/editions/2019_EN",
        "rel_cn_dir": "CN/GB/GB_4785/editions/2019",
    },
    {
        "filename": "JTT1242-2019 Performance requirements and test procedures for advanced emergency braking system of commercial vehicle.pdf",
        "clean_filename": "JTT_1242-2019_EN.pdf",
        "standard_code": "JT/T 1242-2019 (EN)",
        "family_code": "JT/T 1242",
        "agency": "JTT",
        "std_family": "JTT_1242",
        "edition": "2019_EN",
        "cn_edition": None,
        "title_cn": "营运车辆自动紧急制动系统性能要求和测试规程",
        "title_en": "Performance requirements and test procedures for advanced emergency braking system of commercial vehicle",
        "publish_date": "2019-03-15",
        "effective_date": "2019-04-01",
        "replaces": [],
        "foreword_page_start": 2,  # Page 3 (Preface)
        "body_page_start": 4,      # Page 5 (Page 4 is blank)
        "rel_output_dir": "CN/JTT/JTT_1242/editions/2019_EN",
        "rel_cn_dir": None,
    },
]


# ============================================================================
# 第一部分：通用二维表格 HTML 渲染与英文版 PDF 条款树编译
# ============================================================================

def clean_en_cell_text(text: str | None) -> str:
    if text is None:
        return ""
    s = text.strip()
    s = re.sub(r"(m/s|kg/m|mm|cm|m)\s*\n?\s*2\b", r"\1²", s)
    s = re.sub(r"(m/s|kg/m|mm|cm|m)\s*\n?\s*3\b", r"\1³", s)
    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    if not lines:
        return ""
    out_parts = [html.escape(lines[0])]
    for ln in lines[1:]:
        if re.match(r"^([a-g]\)|Note\b|\(\d+\)|\d+\)|--|[WYSFR]{1,2}\d{1,2}\b)", ln):
            out_parts.append("<br/>" + html.escape(ln))
        else:
            out_parts[-1] += " " + html.escape(ln)
    return "".join(out_parts)


def grid_to_html_table_en(rows: list[list[str | None]]) -> str:
    if not rows:
        return ""
    num_rows = len(rows)
    num_cols = max(len(r) for r in rows)
    norm_rows = [list(r) + [None] * (num_cols - len(r)) for r in rows]

    owner = [[(r, c) for c in range(num_cols)] for r in range(num_rows)]
    for r in range(num_rows):
        for c in range(num_cols):
            if norm_rows[r][c] is not None:
                continue
            if c > 0 and norm_rows[r][0] is not None and all(norm_rows[r][k] is None for k in range(1, num_cols)):
                owner[r][c] = owner[r][0]
            elif r == 0 and c > 0:
                owner[r][c] = owner[r][c - 1]
            elif r > 0 and norm_rows[r - 1][c] is not None and (c == 0 or norm_rows[r][c - 1] is not None):
                owner[r][c] = owner[r - 1][c]
            elif c > 0 and norm_rows[r][c - 1] is not None and r < 2:
                owner[r][c] = owner[r][c - 1]
            elif r > 0:
                owner[r][c] = owner[r - 1][c]
            elif c > 0:
                owner[r][c] = owner[r][c - 1]

    rowspan = [[1] * num_cols for _ in range(num_rows)]
    colspan = [[1] * num_cols for _ in range(num_rows)]
    skip = [[False] * num_cols for _ in range(num_rows)]

    for r in range(num_rows):
        for c in range(num_cols):
            root_r, root_c = owner[r][c]
            if (root_r, root_c) != (r, c):
                skip[r][c] = True
                rowspan[root_r][root_c] = max(rowspan[root_r][root_c], r - root_r + 1)
                colspan[root_r][root_c] = max(colspan[root_r][root_c], c - root_c + 1)

    html_lines = ["<table>"]
    for r in range(num_rows):
        html_lines.append("  <tr>")
        tag = "th" if r == 0 else "td"
        for c in range(num_cols):
            if skip[r][c]:
                continue
            rs = rowspan[r][c]
            cs = colspan[r][c]
            attrs = []
            if cs > 1:
                attrs.append(f'colspan="{cs}"')
            if rs > 1:
                attrs.append(f'rowspan="{rs}"')
            attr_str = (" " + " ".join(attrs)) if attrs else ""
            cell_html = clean_en_cell_text(norm_rows[r][c])
            html_lines.append(f"    <{tag}{attr_str}>{cell_html}</{tag}>")
        html_lines.append("  </tr>")
    html_lines.append("</table>")
    return "\n".join(html_lines)


def extract_en_tables_by_page(pdf_path: Path) -> tuple[dict[int, list[tuple[float, float, float, float]]], dict[int, list[tuple[float, str]]]]:
    """
    提取英文 PDF 中每页的表格物理边框 (page_bboxes) 以及按 y0 排序的 HTML 表格 (page_html_tables)。
    若某页顶部 (y0 < 135) 表格为上一页底部表格的跨页无表头续表（如 GB 4785-2019 P27 顶部的 Table 5 续行），
    自动将其合并到上一页最后一个表格中！
    """
    page_bboxes: dict[int, list[tuple[float, float, float, float]]] = {}
    raw_tables: list[dict] = []

    with pdfplumber.open(str(pdf_path)) as pdf:
        for p_idx, pl_page in enumerate(pdf.pages):
            ftbls = pl_page.find_tables()
            if not ftbls:
                continue
            page_bboxes[p_idx] = [ft.bbox for ft in ftbls]
            extracted = pl_page.extract_tables()
            paired = sorted(zip(ftbls, extracted), key=lambda x: x[0].bbox[1])
            for ft, grid in paired:
                if not grid:
                    continue
                bbox = ft.bbox
                # 检查是否为上一页最后一个表格的跨页续表（位于页顶 y0 < 135 且列数相同且仅 1-3 行数据）
                if (
                    raw_tables
                    and raw_tables[-1]["page_idx"] == p_idx - 1
                    and raw_tables[-1]["bbox"][3] > 720.0
                    and bbox[1] < 135.0
                    and len(grid[0]) == len(raw_tables[-1]["grid"][0])
                    and len(grid) <= 3
                ):
                    raw_tables[-1]["grid"].extend(grid)
                else:
                    raw_tables.append(
                        {
                            "page_idx": p_idx,
                            "bbox": bbox,
                            "grid": grid,
                        }
                    )

    page_html_tables: dict[int, list[tuple[float, str]]] = {}
    for item in raw_tables:
        html_tbl = grid_to_html_table_en(item["grid"])
        page_html_tables.setdefault(item["page_idx"], []).append((item["bbox"][1], html_tbl))

    return page_bboxes, page_html_tables


def is_in_any_bbox(x0: float, y0: float, x1: float, y1: float, bboxes: list[tuple[float, float, float, float]]) -> bool:
    cx = (x0 + x1) / 2.0
    cy = (y0 + y1) / 2.0
    for bx0, by0, bx1, by1 in bboxes:
        if (bx0 - 3.0 <= cx <= bx1 + 3.0) and (by0 - 3.0 <= cy <= by1 + 3.0):
            return True
    return False


def is_header_or_footer_line(txt: str, y0: float, y1: float, page_height: float) -> bool:
    s = txt.strip()
    if not s:
        return True
    if "ACEA Translation" in s or "For Reference Purposes Only" in s:
        return True
    if y0 < 122.0 and re.search(
        r"^((January|February|March|April|May|June|July|August|September|October|November|December)\s*/\s*20\d\d|JT/T\s*1242[\-—]2019)$",
        s,
        re.IGNORECASE,
    ):
        return True
    if y0 > page_height - 78.0 and re.match(r"^([IVX]+|\d{1,3})$", s):
        return True
    if y0 < 90.0 and re.match(r"^([IVX]+|\d{1,3})$", s):
        return True
    return False


def normalize_en_clause_id(raw_id: str) -> str:
    m = re.match(r"^([A-Z])(\d+(?:\.\d+)*)$", raw_id)
    if m:
        return f"{m.group(1)}.{m.group(2)}"
    return raw_id


def is_valid_next_en_clause(cur_id: str | None, cand_id: str, existing: set[str], cur_annex: str | None) -> bool:
    if cand_id in existing:
        return False
    if cand_id.startswith("Annex "):
        letter = cand_id.split()[1]
        if cur_annex is None:
            return letter == "A"
        return ord(letter) == ord(cur_annex) + 1
    if re.match(r"^[A-Z]\.", cand_id):
        letter = cand_id.split(".")[0]
        if cur_annex != letter:
            return False
        cand_parts = [int(x) for x in cand_id.split(".")[1:]]
        if cur_id == f"Annex {letter}":
            return cand_parts == [1]
        if not cur_id or not cur_id.startswith(f"{letter}."):
            return False
        cur_parts = [int(x) for x in cur_id.split(".")[1:]]
    else:
        if cur_annex is not None:
            return False
        cand_parts = [int(x) for x in cand_id.split(".")]
        if cur_id is None:
            return cand_parts == [1]
        cur_parts = [int(x) for x in cur_id.split(".")]

    if len(cand_parts) == len(cur_parts) + 1 and cand_parts[:-1] == cur_parts and cand_parts[-1] == 1:
        return True
    max_k = min(len(cur_parts), len(cand_parts))
    for k in range(1, max_k + 1):
        if cand_parts[: k - 1] == cur_parts[: k - 1] and cand_parts[k - 1] == cur_parts[k - 1] + 1:
            if all(x == 1 for x in cand_parts[k:]):
                return True
    return False


def get_parent_clause_id(clause_id: str) -> str | None:
    if clause_id in ("Foreword", "Preface", "Bibliography") or clause_id.startswith("Annex "):
        return None
    if "." not in clause_id:
        return None
    prefix, _ = clause_id.rsplit(".", 1)
    if re.match(r"^[A-Z]$", prefix):
        return f"Annex {prefix}"
    return prefix


def repair_en_formulas_and_units(text: str, family_code: str, clause_id: str) -> tuple[str, int, int]:
    """
    修复英文标准中散乱的上下标、单位以及图片化/拆散公式为标准 LaTeX。
    返回 (修复后文本, 块级公式数, 行内公式数)。
    """
    block_formulas = 0
    inline_formulas = 0

    # 通用上下标与单位修复
    text = re.sub(r"\bm/s\s*\n?\s*2\b", "m/s²", text)
    text = re.sub(r"\bmm\s*\n?\s*2\b", "mm²", text)
    text = re.sub(r"\bcm\s*\n?\s*2\b", "cm²", text)
    text = re.sub(r"\bV\s*stab\b", lambda _: "$V_{\\mathrm{stab}}$", text)
    text = re.sub(r"\bV\s*set\b", lambda _: "$V_{\\mathrm{set}}$", text)
    text = re.sub(r"\bV\s*adj\b", lambda _: "$V_{\\mathrm{adj}}$", text)
    text = re.sub(r"\bV\s*max\b", lambda _: "$V_{\\mathrm{max}}$", text)

    # GB 4785-2019 特定公式修复
    if family_code == "GB 4785":
        if clause_id in ("5.23.7.1", "5.26.7.1"):
            text, n = re.subn(
                r"(?:0\s*\n)?([^\n]*?)\b4\.0\s*(?:0\s*)?Hz\.\s*\n\s*[\-−]\s*0\.1",
                lambda m: f"{m.group(1)}$4.0_{{-1.0}}^{{+0.0}}\\text{{ Hz}}$.",
                text,
            )
            inline_formulas += n
        if clause_id == "D.2.2":
            text, n = re.subn(
                r"following formula:.*?\(1\)(?:\s*\n\s*L\b)?",
                lambda _: "following formula:\n$$\n\\Delta i = \\frac{h_1 - h_2}{L} \\times 100 \\tag{1}\n$$",
                text,
                flags=re.DOTALL,
            )
            block_formulas += n

    # JT/T 1242-2019 特定公式修复（原 PDF 中公式 1、2、3 为内嵌位图）
    if family_code == "JT/T 1242":
        if clause_id == "3.1.12" and "formula (1):" in text:
            text = text.replace(
                "formula (1):",
                "formula (1):\n$$\nv_{\\mathrm{r}}(t) = v_{\\mathrm{SV}}(t) - v_{\\mathrm{TV}}(t) \\tag{1}\n$$",
            )
            block_formulas += 1
        elif clause_id == "3.1.13" and "formula (2):" in text:
            text = text.replace(
                "formula (2):",
                "formula (2):\n$$\nT_{\\mathrm{cr}} = \\frac{x_{\\mathrm{c}}(t)}{v_{\\mathrm{SV}}(t) - v_{\\mathrm{TV}}(t)} \\tag{2}\n$$",
            )
            block_formulas += 1
        elif clause_id == "3.1.14" and "formula (3):" in text:
            text = text.replace(
                "formula (3):",
                "formula (3):\n$$\nT_{\\mathrm{ecr}} = \\frac{-(v_{\\mathrm{TV}} - v_{\\mathrm{SV}}) - \\sqrt{(v_{\\mathrm{TV}} - v_{\\mathrm{SV}})^2 - 2(a_{\\mathrm{TV}} - a_{\\mathrm{SV}})x_{\\mathrm{c}}}}{a_{\\mathrm{TV}} - a_{\\mathrm{SV}}} \\tag{3}\n$$",
            )
            block_formulas += 1

    inline_formulas += len(re.findall(r"\$[^\$]+\$", text.replace("$$", "")))
    return text, block_formulas, inline_formulas


def unwrap_en_clause_paragraphs(raw_text: str) -> str:
    """
    将 PDF 物理折行还原为自然的英文 Markdown 段落，同时保持 HTML <table> 与 LaTeX $$ 块内部的单行换行。
    """
    lines = [ln.rstrip() for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return ""
    blocks: list[str] = []
    in_special = False
    new_para_re = re.compile(
        r"^("
        r"[a-z]\)\s*|"
        r"\d+\)\s*|"
        r"--\s*|"
        r"\[\d+\]\s*|"
        r"Note\s*\d*\s*[:：]?|"
        r"Where[:：]|"
        r"Description[:：]|"
        r"Example\s+\d+|"
        r"Table\s+[A-Z0-9\.\-]+|"
        r"Figure\s+[A-Z0-9\.\-]+|"
        r"GB(?:/T|/Z)?\s*\d+|"
        r"ISO\s*\d+|"
        r"IEC\s*\d+|"
        r"CISPR\s*\d+|"
        r"ECE\s*R\d+|"
        r"UN\s*R\d+"
        r")"
    )
    for ln in lines:
        s = ln.strip()
        if s.startswith("<table") or s.startswith("$$"):
            in_special = True
            blocks.append(s)
            if s.endswith("</table>") or (s.endswith("$$") and len(s) > 4):
                in_special = False
            continue
        if in_special:
            blocks[-1] += "\n" + ln
            if s.endswith("</table>") or s.endswith("$$"):
                in_special = False
            continue
        if not blocks:
            blocks.append(s)
            continue
        prev = blocks[-1]
        if (
            prev.endswith("</table>")
            or prev.endswith("$$")
            or new_para_re.match(s)
            or prev.startswith("Table ")
            or prev.startswith("Figure ")
            or prev.startswith("(")
        ):
            blocks.append(s)
        else:
            blocks[-1] = prev + " " + s
    return "\n\n".join(blocks)


def extract_citations_from_text(text: str, self_family_code: str) -> tuple[list[str], list[dict]]:
    """
    提取条款正文中引用的所有 GB, GB/T, GB/Z, QC/T, JT/T, GA, ISO, IEC, CISPR, ECE R / UN R 标准号。
    """
    pattern = re.compile(
        r"\b("
        r"GB(?:/T|/Z)?\s*\d+(?:\.\d+)*(?:[\-—]\d{4})?|"
        r"QC(?:/T)?\s*\d+(?:\.\d+)*(?:[\-—]\d{4})?|"
        r"JT(?:/T)?\s*\d+(?:\.\d+)*(?:[\-—]\d{4})?|"
        r"GA(?:/T)?\s*\d+(?:\.\d+)*(?:[\-—]\d{4})?|"
        r"ISO\s*\d+(?:[\-:]\d+)*|"
        r"IEC\s*\d+(?:[\-:]\d+)*|"
        r"CISPR\s*\d+(?:[\-:]\d+)*|"
        r"(?:ECE\s*R|UN\s*R|UN\s*Regulation\s*No\.\s*)\d+"
        r")"
    )
    norm_list: list[str] = []
    structured: list[dict] = []
    seen: set[str] = set()

    for m in pattern.finditer(text):
        raw_code = re.sub(r"\s+", " ", m.group(1).strip()).replace("—", "-")
        # 标准化前缀空格，如 GB4785 -> GB 4785, ECER48 -> ECE R48
        raw_code = re.sub(r"^(GB/T|GB/Z|GB|QC/T|QC|JT/T|JT|GA/T|GA|ISO|IEC|CISPR)\s*", r"\1 ", raw_code)
        raw_code = re.sub(r"^UN\s*Regulation\s*No\.\s*", "UN R", raw_code)
        raw_code = re.sub(r"^(ECE\s*R|UN\s*R)\s*", lambda x: x.group(1).replace("  ", " "), raw_code)
        fam_code = re.sub(r"[\-:]\d{4}$", "", raw_code).strip()
        if fam_code == self_family_code:
            continue
        if raw_code not in seen:
            seen.add(raw_code)
            norm_list.append(raw_code)
            structured.append(
                {
                    "target_family_code": fam_code,
                    "target_clause_id": raw_code,
                    "relation_type": "cites_standard",
                }
            )
    return sorted(norm_list), structured


def infer_normative_modality(clause_id: str, text: str) -> str:
    if clause_id in ("1", "Foreword", "Preface", "Bibliography"):
        return "informative"
    if clause_id == "3" or clause_id.startswith("3."):
        return "definition"
    low = text.lower()
    if "shall not" in low or "must not" in low or "prohibited" in low or "not allowed" in low:
        return "prohibition"
    if "shall " in low or "must " in low or "indispensable" in low:
        return "must_shall"
    if "should " in low or "recommended" in low:
        return "should"
    if "may " in low or "optional" in low or "allowed" in low:
        return "may"
    return "informative"


def infer_applicable_vehicles(text: str, family_code: str) -> list[str]:
    vehicles = []
    if re.search(r"\bM1\b", text):
        vehicles.append("M1/乘用车")
    if re.search(r"\b(M2|M3|buses|bus)\b", text, re.IGNORECASE):
        vehicles.append("M2_M3/客车")
    if re.search(r"\b(N1|N2|N3|category\s+N|commercial\s+vehicle|trucks?)\b", text, re.IGNORECASE):
        vehicles.append("N/货车及商用车")
    if re.search(r"\b(O1|O2|O3|O4|categories\s+M,\s*N\s+and\s+O|trailers?)\b", text, re.IGNORECASE):
        vehicles.append("O/挂车")
    if not vehicles:
        if family_code == "GB 38262":
            return ["M2_M3/客车"]
        if family_code in ("GB 26512", "JT/T 1242"):
            return ["N/货车及商用车"]
        return ["ALL/通用机动车"]
    return vehicles


def infer_system_tags(family_code: str) -> list[str]:
    mapping = {
        "GB 24545": ["speed_limitation", "active_safety", "powertrain_control"],
        "GB 26512": ["cab_occupant_protection", "passive_safety", "crashworthiness"],
        "GB 38262": ["bus_fire_safety", "interior_materials", "flammability"],
        "GB 4785": ["lighting_signalling", "active_safety", "external_lighting"],
        "JT/T 1242": ["aebs", "adas_active_safety", "braking_system", "commercial_vehicle"],
    }
    return mapping.get(family_code, ["general_safety"])


def extract_clause_title(clause_id: str, lines: list[str]) -> str:
    if not lines:
        return clause_id
    first = lines[0].strip()
    if clause_id in ("Foreword", "Preface", "Bibliography"):
        return clause_id
    if clause_id.startswith("Annex "):
        # 拼接 Annex X 后的 (Normative)/(Informative) 与标题行
        title_parts = []
        for ln in lines[:4]:
            s = ln.strip()
            if s.startswith("<table"):
                break
            title_parts.append(s)
            if len(title_parts) >= 3 and not s.startswith("("):
                break
        return " ".join(title_parts)
    # 去掉开头的条款号
    m = re.match(r"^([A-Z]\.?\d+(?:\.\d+)*|\d+(?:\.\d+)*)\s*(.*)$", first)
    rest = m.group(2).strip() if m else first
    if rest:
        # 若标题较短且不含句号，取作标题
        if len(rest) <= 95 and not rest.endswith("."):
            return rest
        # 如 "5.23.2 Number: As specified in 5.5.2." 提取冒号前短语
        if ":" in rest and rest.index(":") < 35:
            return rest[: rest.index(":")].strip()
        return rest[:80].strip()
    if len(lines) >= 2 and len(lines[1].strip()) <= 90 and not lines[1].strip().endswith("."):
        return lines[1].strip()
    return clause_id


def load_cn_clauses_lookup(rel_cn_dir: str | None) -> dict[str, dict]:
    if not rel_cn_dir:
        return {}
    cn_clauses_path = REGULATIONS_DIR / rel_cn_dir / "clauses.json"
    if not cn_clauses_path.exists():
        return {}
    data = json.loads(cn_clauses_path.read_text(encoding="utf-8"))
    lookup: dict[str, dict] = {}
    if isinstance(data, list):
        for item in data:
            cid = item.get("clause_id", "")
            lookup[cid] = item
    elif isinstance(data, dict):
        for cid, item in data.items():
            lookup[cid] = item
    return lookup


def map_en_clause_id_to_cn(en_cid: str, cn_lookup: dict[str, dict]) -> tuple[str | None, str | None]:
    if not cn_lookup:
        return None, None
    candidates = [en_cid]
    if en_cid in ("Foreword", "Preface"):
        candidates = ["前言"]
    elif en_cid == "Bibliography":
        candidates = ["参考文献"]
    elif en_cid.startswith("Annex "):
        letter = en_cid.split()[1]
        candidates = [f"附录{letter}", f"附录 {letter}", en_cid]
    elif re.match(r"^([A-Z])\.(\d+(?:\.\d+)*)$", en_cid):
        m = re.match(r"^([A-Z])\.(\d+(?:\.\d+)*)$", en_cid)
        candidates = [en_cid, f"{m.group(1)}{m.group(2)}", f"附录{m.group(1)}.{m.group(2)}"]
    for c in candidates:
        if c in cn_lookup:
            return c, cn_lookup[c].get("title", "")
    return None, None


def compile_single_en_standard(target: dict) -> dict:
    pdf_path = INBOX_DIR / target["filename"]
    output_dir = REGULATIONS_DIR / target["rel_output_dir"]
    output_dir.mkdir(parents=True, exist_ok=True)

    page_bboxes, page_html_tables = extract_en_tables_by_page(pdf_path)
    doc = pymupdf.open(str(pdf_path))
    cn_lookup = load_cn_clauses_lookup(target["rel_cn_dir"])

    clauses_map: dict[str, dict] = {}
    clause_order: list[str] = []

    # 1. 提取 Foreword / Preface
    fw_label = "Preface" if target["agency"] == "JTT" else "Foreword"
    fw_lines: list[str] = [fw_label]
    for p_idx in range(target["foreword_page_start"], target["body_page_start"]):
        page = doc[p_idx]
        p_height = page.rect.height
        d = page.get_text("dict")
        raw_lines = []
        for b in d["blocks"]:
            if "lines" not in b:
                continue
            for l in b["lines"]:
                txt = "".join(s["text"] for s in l["spans"]).strip()
                x0, y0, x1, y1 = l["bbox"]
                if is_header_or_footer_line(txt, y0, y1, p_height):
                    continue
                raw_lines.append([y0, x0, x1, y1, txt])
        raw_lines.sort(key=lambda r: (round(r[0] / 4.0), r[1]))
        merged = []
        for r in raw_lines:
            if merged and abs(r[0] - merged[-1][0]) < 4.5 and r[1] > merged[-1][2] - 5.0:
                merged[-1][2] = max(merged[-1][2], r[2])
                merged[-1][4] += " " + r[4]
            else:
                merged.append(r)
        for _, _, _, _, txt in merged:
            if txt.lower() in ("foreword", "preface"):
                continue
            fw_lines.append(txt)

    clauses_map[fw_label] = {
        "clause_id": fw_label,
        "lines": fw_lines,
        "tables_count": 0,
        "page_start": target["foreword_page_start"] + 1,
    }
    clause_order.append(fw_label)

    # 2. 逐页扫描正文与附录条款，同时按 y 坐标将 HTML 表格原位挂载到所属条款
    cur_id: str | None = None
    cur_annex: str | None = None
    existing_ids: set[str] = set()

    for p_idx in range(target["body_page_start"], len(doc)):
        page = doc[p_idx]
        p_height = page.rect.height
        bboxes = page_bboxes.get(p_idx, [])
        d = page.get_text("dict")

        raw_lines = []
        for b in d["blocks"]:
            if "lines" not in b:
                continue
            for l in b["lines"]:
                txt = "".join(s["text"] for s in l["spans"]).strip()
                x0, y0, x1, y1 = l["bbox"]
                if is_header_or_footer_line(txt, y0, y1, p_height):
                    continue
                if bboxes and is_in_any_bbox(x0, y0, x1, y1, bboxes):
                    continue
                is_bold = any("Bold" in s["font"] for s in l["spans"])
                raw_lines.append([y0, x0, x1, y1, is_bold, txt])

        raw_lines.sort(key=lambda r: (round(r[0] / 4.0), r[1]))
        merged = []
        for r in raw_lines:
            if merged and abs(r[0] - merged[-1][0]) < 4.5 and r[1] > merged[-1][2] - 5.0:
                merged[-1][2] = max(merged[-1][2], r[2])
                merged[-1][3] = max(merged[-1][3], r[3])
                merged[-1][4] = merged[-1][4] or r[4]
                merged[-1][5] += " " + r[5]
            else:
                merged.append(r)

        # 将本页的文本行与 HTML 表格统一按 y0 排序合并为事件流
        events: list[tuple[float, str, object]] = []
        for r in merged:
            events.append((r[0], "LINE", r))
        for tbl_y0, tbl_html in page_html_tables.get(p_idx, []):
            events.append((tbl_y0, "TABLE", tbl_html))
        events.sort(key=lambda e: e[0])

        for ev_y, ev_type, payload in events:
            if ev_type == "TABLE":
                target_cid = cur_id or fw_label
                clauses_map[target_cid]["lines"].append(str(payload))
                clauses_map[target_cid]["tables_count"] += 1
                continue

            y0, x0, x1, y1, is_bold, txt = payload  # type: ignore

            # 跳过正文第 1 章上方重复的标准英文全称标题行
            if cur_id is None and p_idx == target["body_page_start"] and not re.match(r"^1(\s|$)", txt):
                continue

            # 检查是否为 Bibliography / References
            if re.match(r"^(Bibliography|Bibliograph|References)$", txt, re.IGNORECASE) and (is_bold or x0 > 180 or x0 < 105):
                cur_id = "Bibliography"
                if cur_id not in clauses_map:
                    clauses_map[cur_id] = {
                        "clause_id": cur_id,
                        "lines": ["Bibliography"],
                        "tables_count": 0,
                        "page_start": p_idx + 1,
                    }
                    clause_order.append(cur_id)
                continue

            # 检查是否为 Annex [A-Z]
            m_annex = re.match(r"^(Annex\s+[A-Z])\b(.*)$", txt)
            if m_annex and x0 > 180.0:
                cand_id = m_annex.group(1)
                if is_valid_next_en_clause(cur_id, cand_id, existing_ids, cur_annex):
                    cur_id = cand_id
                    cur_annex = cand_id.split()[1]
                    existing_ids.add(cand_id)
                    clauses_map[cur_id] = {
                        "clause_id": cur_id,
                        "lines": [txt],
                        "tables_count": 0,
                        "page_start": p_idx + 1,
                    }
                    clause_order.append(cur_id)
                    continue

            # 检查是否为编号条款 (1, 1.1, A.1, A1, B3.5.1 等)
            m_cl = re.match(r"^(\d+(?:\.\d+)*|[A-Z]\.?\d+(?:\.\d+)*)(?:\s+(.*))?$", txt)
            if m_cl and (x0 < 105.0 or (x0 < 140.0 and is_bold)):
                raw_cid = m_cl.group(1)
                cand_id = normalize_en_clause_id(raw_cid)
                rest = (m_cl.group(2) or "").strip()
                if "." not in cand_id and not is_bold:
                    pass
                elif is_valid_next_en_clause(cur_id, cand_id, existing_ids, cur_annex):
                    cur_id = cand_id
                    existing_ids.add(cand_id)
                    norm_line = f"{cand_id} {rest}".strip()
                    clauses_map[cur_id] = {
                        "clause_id": cur_id,
                        "lines": [norm_line],
                        "tables_count": 0,
                        "page_start": p_idx + 1,
                    }
                    clause_order.append(cur_id)
                    continue

            if cur_id is not None:
                clauses_map[cur_id]["lines"].append(txt)

    # 3. 构建章节标题索引，用于生成每个条款的 chapter_path
    title_by_id: dict[str, str] = {}
    for cid in clause_order:
        title_by_id[cid] = extract_clause_title(cid, clauses_map[cid]["lines"])

    # 4. 组装 clauses.json 与 document.md
    clauses_out: list[dict] = []
    all_citations_set: set[str] = set()
    total_tables = 0
    total_block_formulas = 0
    total_inline_formulas = 0
    aligned_pairs: list[dict] = []

    md_parts: list[str] = [
        f"# {target['standard_code']} {target['title_en']}",
        "",
        f"- **Chinese Title**: {target['title_cn']}",
        f"- **Standard Family**: `{target['family_code']}`",
        f"- **Edition**: `{target['edition']}`",
        f"- **Publish Date**: `{target['publish_date']}`",
        f"- **Effective Date**: `{target['effective_date']}`",
        f"- **Replaced Standards**: {', '.join(target['replaces']) if target['replaces'] else 'None'}",
        "",
        "---",
        "",
    ]

    for cid in clause_order:
        info = clauses_map[cid]
        raw_lines = info["lines"]
        title = title_by_id[cid]
        parent_id = get_parent_clause_id(cid)

        # 计算 chapter_path
        path_ids = []
        curr = cid
        while curr:
            path_ids.append(curr)
            curr = get_parent_clause_id(curr)
        path_ids.reverse()
        chapter_path = [
            f"{pid} {title_by_id.get(pid, '')}".strip() if pid != title_by_id.get(pid, "") else pid
            for pid in path_ids
        ]

        # 段落重排与数学公式修复
        raw_joined = "\n".join(raw_lines)
        repaired_text, bf_cnt, if_cnt = repair_en_formulas_and_units(raw_joined, target["family_code"], cid)
        total_block_formulas += bf_cnt
        total_inline_formulas += if_cnt
        total_tables += info["tables_count"]

        norm_cites, struct_cites = extract_citations_from_text(repaired_text, target["family_code"])
        all_citations_set.update(norm_cites)

        # 中英条款对齐
        cn_cid, cn_title = map_en_clause_id_to_cn(cid, cn_lookup)
        if cn_cid:
            aligned_pairs.append(
                {
                    "en_clause_id": cid,
                    "en_title": title,
                    "cn_clause_id": cn_cid,
                    "cn_title": cn_title,
                }
            )

        depth = min(len(path_ids) + 1, 5)
        heading_prefix = "#" * depth
        if cid in ("Foreword", "Preface", "Bibliography") or cid.startswith("Annex "):
            heading_line = f"## {title}"
        elif title and title != cid and repaired_text.startswith(f"{cid} {title}"):
            heading_line = f"{heading_prefix} {cid} {title}"
        else:
            heading_line = f"{heading_prefix} {cid}"

        # 生成 Markdown 条款块
        body_lines = repaired_text.splitlines()
        if body_lines and (body_lines[0].strip() == cid or body_lines[0].strip().startswith(f"{cid} ") or cid in ("Foreword", "Preface", "Bibliography") or cid.startswith("Annex ")):
            body_text = unwrap_en_clause_paragraphs("\n".join(body_lines[1:]))
        else:
            body_text = unwrap_en_clause_paragraphs("\n".join(body_lines))

        clause_md = f"{heading_line}\n\n{body_text}".strip() if body_text else heading_line
        md_parts.append(clause_md)
        md_parts.append("")

        transition_note = None
        if target["family_code"] == "GB 24545" and cid.startswith("9"):
            transition_note = repaired_text
        elif target["family_code"] == "GB 26512" and cid.startswith("6"):
            transition_note = repaired_text
        elif target["family_code"] == "GB 38262" and cid.startswith("6"):
            transition_note = repaired_text
        elif target["family_code"] == "GB 4785" and cid.startswith("7"):
            transition_note = repaired_text

        clauses_out.append(
            {
                "clause_id": cid,
                "parent_clause_id": parent_id,
                "chapter": path_ids[0],
                "chapter_path": chapter_path,
                "title": title,
                "raw_text": clause_md,
                "page_start": info["page_start"],
                "has_2d_table": info["tables_count"] > 0,
                "tables_count": info["tables_count"],
                "formulas_count": bf_cnt + if_cnt,
                "normative_modality": infer_normative_modality(cid, repaired_text),
                "applicable_vehicles": infer_applicable_vehicles(repaired_text, target["family_code"]),
                "applicable_powertrains": ["ALL"],
                "system_tags": infer_system_tags(target["family_code"]),
                "normative_citations": norm_cites,
                "normative_Citations": norm_cites,
                "citations": struct_cites,
                "transition_note": transition_note,
                "aligned_cn_edition": target["cn_edition"],
                "aligned_cn_clause_id": cn_cid,
                "aligned_cn_title": cn_title,
            }
        )

    doc_md_path = output_dir / "document.md"
    clauses_json_path = output_dir / "clauses.json"
    doc_md_path.write_text("\n".join(md_parts), encoding="utf-8")
    clauses_json_path.write_text(json.dumps(clauses_out, ensure_ascii=False, indent=2), encoding="utf-8")

    alignment_path = None
    if target["cn_edition"]:
        alignment_path = output_dir / "cn_en_alignment.json"
        alignment_payload = {
            "family_code": target["family_code"],
            "en_edition": target["edition"],
            "cn_edition": target["cn_edition"],
            "title_zh": target["title_cn"],
            "title_en": target["title_en"],
            "en_clauses_total": len(clauses_out),
            "cn_clauses_total": len(cn_lookup),
            "aligned_clauses_count": len(aligned_pairs),
            "aligned_pairs": aligned_pairs,
        }
        alignment_path.write_text(json.dumps(alignment_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    sorted_citations = sorted(all_citations_set)
    print(
        f"[OK] Compiled {target['standard_code']}: "
        f"clauses={len(clauses_out)}, tables={total_tables}, "
        f"formulas={total_block_formulas + total_inline_formulas}, "
        f"citations={len(sorted_citations)}, cn_aligned={len(aligned_pairs)}"
    )

    return {
        "source_pdf": str(pdf_path),
        "clean_filename": target["clean_filename"],
        "standard_code": target["standard_code"],
        "family_code": target["family_code"],
        "agency": target["agency"],
        "std_family": target["std_family"],
        "edition": target["edition"],
        "language": "en",
        "aligned_cn_edition": target["cn_edition"],
        "title_cn": target["title_cn"],
        "title_en": target["title_en"],
        "publish_date": target["publish_date"],
        "effective_date": target["effective_date"],
        "replaces": target["replaces"],
        "pages_count": len(doc),
        "clauses_count": len(clauses_out),
        "tables_count": total_tables,
        "formulas_count": total_block_formulas + total_inline_formulas,
        "block_formulas_count": total_block_formulas,
        "inline_formulas_count": total_inline_formulas,
        "aligned_cn_clauses_count": len(aligned_pairs),
        "normative_citations": sorted_citations,
        "normative_citations_count": len(sorted_citations),
        "output_dir": str(output_dir),
        "document_md": str(doc_md_path),
        "clauses_json": str(clauses_json_path),
        "cn_en_alignment_json": str(alignment_path) if alignment_path else None,
    }


# ============================================================================
# 第二部分：212 页《汽车标准法规目录(2022).pdf》全量编译与权威索引字典生成
# ============================================================================

def normalize_std_code_display(raw_code: str) -> str:
    s = re.sub(r"\s+", " ", raw_code.strip())
    # 确保代号前缀与数字之间有且仅有一个空格，如 GB4599—2007 -> GB 4599—2007
    s = re.sub(
        r"^(GB/T|GB/Z|GB|QC/T|QCn|QC|JT/T|JT|CJ/T|CJ|HG/T|HG|HJ|JB/T|JB|YB/T|YB|SH/T|SH|QB/T|QB|YD/T|YD|JC/T|JC)\s*",
        r"\1 ",
        s,
    )
    return s


def parse_std_code_metadata(raw_code: str) -> dict:
    s = normalize_std_code_display(raw_code)
    downgraded = s.endswith("*")
    s_clean = s.rstrip("*").strip()

    # 检查是否包含修改单，如 GB 7258—2017（第1 号修改单）
    amendment = None
    m_amend = re.search(r"[（\(](第\s*\d+\s*号\s*修改单)[）\)]", s_clean)
    if m_amend:
        amendment = re.sub(r"\s+", "", m_amend.group(1))
        s_base = s_clean[: m_amend.start()].strip()
    else:
        s_base = s_clean

    # 分离标准族代号与年代号
    m_year = re.match(r"^([A-Za-z/]+\s*[\d\.]+(?:[\-—]\d+)?)[—\-](\d{4})$", s_base)
    if m_year:
        family_code = m_year.group(1).strip()
        year = m_year.group(2)
    else:
        family_code = s_base
        year = None

    prefix = family_code.split()[0] if " " in family_code else family_code
    is_recommended = ("/T" in prefix) or ("/Z" in prefix) or downgraded
    if prefix.startswith("GB"):
        level = "national_standard"
    else:
        level = "industry_standard"

    status = "downgraded_to_industry_standard_original_repealed" if downgraded else "active_2022"
    return {
        "standard_code": s,
        "clean_code": s_clean.replace("—", "-"),
        "family_code": family_code,
        "prefix": prefix,
        "year": year,
        "amendment": amendment,
        "mandatory": not is_recommended,
        "standard_level": level,
        "status": status,
        "downgraded_to_industry_standard": downgraded,
    }


def parse_catalog_three_or_two_col_page(
    page: pymupdf.Page,
    has_third_col: bool = True,
    col2_x_min: float = 170.0,
    col3_x_min: float = 405.0,
) -> list[dict]:
    """
    通用高保真分栏解析器：处理《汽车标准法规目录(2022)》中的：
    - 第一部分（国内标准，3 列：标准号 | 标准名称 | 代替标准）
    - 第二部分（国际标准与国外法规，2 列或 3 列）
    - 第三部分（馆藏英文文本，2 列：标准号 | 标准名称）
    支持垂直居中单元格（如 GB/T 39015.2—2020）与底端对齐单元格（如 GB/T 20564.12—2019）的精准还原。
    """
    d = page.get_text("dict")
    raw_items = []
    for b in d["blocks"]:
        if "lines" not in b:
            continue
        for l in b["lines"]:
            txt = "".join(s["text"] for s in l["spans"]).strip()
            if not txt:
                continue
            x0, y0, x1, y1 = l["bbox"]
            if y0 > 775.0:  # 底部页码
                continue
            font = l["spans"][0]["font"]
            size = round(l["spans"][0]["size"], 1)
            raw_items.append((y0, x0, x1, font, size, txt))

    raw_items.sort(key=lambda x: x[0])
    clusters = []
    for it in raw_items:
        if clusters and abs(it[0] - clusters[-1][0][0]) < 3.5:
            clusters[-1].append(it)
        else:
            clusters.append([it])

    header_tokens = {
        "标准号",
        "标准名称",
        "代替标准",
        "法规/指令号",
        "法规/指令名称",
        "法规/指令修订本",
        "法规代号",
        "法规名称",
        "全球注册日期",
        "法规号",
        "项目名称",
    }

    col_lines: list[tuple[float, int, str, float]] = []
    for cl in clusters:
        cl.sort(key=lambda x: x[1])
        for y0, x0, x1, font, size, txt in cl:
            if txt in header_tokens and y0 < 125.0:
                continue
            if txt in header_tokens:
                continue
            if (size >= 11.5 and "SimHei" in font) or "＊＊＊" in txt:
                col_idx = 0
            elif x0 < col2_x_min:
                col_idx = 1
            elif (not has_third_col) or (x0 < col3_x_min):
                col_idx = 2
            else:
                col_idx = 3

            if col_lines and col_lines[-1][1] == col_idx and abs(y0 - col_lines[-1][0]) < 3.5:
                prev_y, _, prev_txt, prev_sz = col_lines[-1]
                col_lines[-1] = (prev_y, col_idx, prev_txt + " " + txt, max(prev_sz, size))
            else:
                col_lines.append((y0, col_idx, txt, size))

    col2_items = [(y, txt) for y, c, txt, _ in col_lines if c == 2]
    recs: list[dict] = []
    last_bound_y = 0.0

    new_code_re = re.compile(
        r"^(GB|QC|JT|CJ|HG|HJ|JB|YB|SH|QB|YD|JC|ISO|IEC|UN\s*Reg|GTR|FMVSS|49\s*CFR|40\s*CFR|SAE|JIS|JASO|\d{2,4}/\d+|[\(\[]?\s*(?:EU|EC|EEC)|\d+\s*CFR)"
    )

    for y0, c, txt, size in col_lines:
        if c == 0:
            if "＊＊＊" in txt:
                if not recs or recs[-1]["type"] != "DIV":
                    recs.append({"type": "DIV", "top_y": y0, "code_y": y0, "head": "＊＊＊", "size": size})
            else:
                # 合并跨行长标题（如 P111 IEC/TC69 标准）
                if recs and recs[-1]["type"] == "HEAD" and abs(y0 - recs[-1]["code_y"]) < 22.0 and recs[-1]["size"] == size:
                    recs[-1]["head"] += txt
                    recs[-1]["code_y"] = y0
                else:
                    recs.append({"type": "HEAD", "top_y": y0, "code_y": y0, "head": txt, "size": size})
            last_bound_y = y0
        elif c == 1 and (new_code_re.match(txt) or not recs or recs[-1]["type"] != "STD"):
            near_c2 = [cy for cy, _ in col2_items if abs(cy - y0) <= 3.5]
            if near_c2:
                top_y = min(y0, min(near_c2)) - 2.0
                last_bound_y = max(y0, max(near_c2))
            else:
                above_c2 = [
                    (cy, ctxt)
                    for cy, ctxt in col2_items
                    if max(last_bound_y + 4.0, y0 - 10.0) <= cy < y0 and len(ctxt) > 6
                ]
                below_c2 = [cy for cy, _ in col2_items if y0 < cy <= y0 + 12.0]
                if above_c2 and below_c2:
                    top_y = min(cy for cy, _ in above_c2) - 2.0
                    last_bound_y = max(below_c2)
                elif below_c2:
                    top_y = y0 - 2.0
                    last_bound_y = max(below_c2)
                else:
                    above2 = [cy for cy, _ in col2_items if max(last_bound_y + 4.0, y0 - 36.0) <= cy < y0]
                    top_y = (min(above2) - 2.0) if above2 else (y0 - 2.0)
                    last_bound_y = y0
            recs.append(
                {
                    "type": "STD",
                    "top_y": top_y,
                    "code_y": y0,
                    "code": txt,
                    "name": "",
                    "replaces": "",
                }
            )
        elif c == 1 and recs:
            for i in range(len(recs) - 1, -1, -1):
                if recs[i]["type"] == "STD":
                    recs[i]["code"] += txt
                    break

    for y0, c, txt, _ in col_lines:
        if c in (0, 1):
            continue
        for i in range(len(recs) - 1, -1, -1):
            if recs[i]["type"] == "STD" and recs[i]["top_y"] <= y0:
                if c == 2:
                    recs[i]["name"] += txt
                elif c == 3:
                    recs[i]["replaces"] += (" " + txt) if recs[i]["replaces"] else txt
                break

    return recs


def compile_catalog_2022() -> dict:
    pdf_path = INBOX_DIR / "汽车标准法规目录(2022).pdf"
    output_dir = REGULATIONS_DIR / "CN" / "MIIT" / "Auto_Standards_Catalog" / "editions" / "2022"
    output_dir.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(str(pdf_path))

    # 1. 先解析第三部分（Pages 195-198, 0-indexed 194-197）：中国汽车强制性标准及重要的推荐性标准英文文本
    part3_en_records: list[dict] = []
    part3_en_codes_set: set[str] = set()
    for p_idx in range(194, 198):
        recs = parse_catalog_three_or_two_col_page(doc[p_idx], has_third_col=False, col2_x_min=165.0)
        for r in recs:
            if r["type"] == "STD" and r["code"]:
                norm_c = normalize_std_code_display(r["code"])
                clean_c = norm_c.replace("—", "-")
                part3_en_codes_set.add(clean_c)
                part3_en_records.append(
                    {
                        "standard_code": norm_c,
                        "clean_code": clean_c,
                        "title_zh": r["name"].strip(),
                        "book_page": p_idx - 4,
                        "pdf_page": p_idx + 1,
                    }
                )

    # 2. 解析第一部分（Pages 6-80, 0-indexed 5-79）：国家标准、行业标准及相关标准（汽车强制性标准 + 汽车推荐性标准）
    part1_entries: list[dict] = []
    major_section = ""
    cur_category = ""
    cur_subcategory = ""
    after_asterisk = False

    # 按章节/分类组织 Markdown 表格块
    part1_sections: list[dict] = []
    current_sec_rows: list[dict] = []

    def flush_part1_section() -> None:
        nonlocal current_sec_rows
        if current_sec_rows:
            part1_sections.append(
                {
                    "major_section": major_section,
                    "category": cur_category,
                    "subcategory": cur_subcategory,
                    "rows": list(current_sec_rows),
                }
            )
            current_sec_rows = []

    for p_idx in range(5, 80):
        book_page = p_idx - 4
        recs = parse_catalog_three_or_two_col_page(doc[p_idx], has_third_col=True, col2_x_min=180.0, col3_x_min=405.0)
        for r in recs:
            if r["type"] == "HEAD":
                flush_part1_section()
                if r["size"] >= 13.5:
                    major_section = r["head"].strip()
                    cur_category = ""
                    cur_subcategory = ""
                else:
                    h_txt = r["head"].strip()
                    if re.match(r"^[一二三四五六七八九十]+、", h_txt):
                        cur_category = h_txt
                        cur_subcategory = ""
                    else:
                        cur_subcategory = h_txt
                after_asterisk = False
            elif r["type"] == "DIV":
                after_asterisk = True
            elif r["type"] == "STD" and r["code"]:
                meta = parse_std_code_metadata(r["code"])
                replaces_raw = r["replaces"].strip()
                is_downgraded = meta["downgraded_to_industry_standard"] or ("*" in replaces_raw)
                superseded_list = [
                    normalize_std_code_display(x)
                    for x in re.findall(
                        r"(?:GB(?:/T|/Z)?|QC(?:/T|n)?|JT(?:/T)?|JB(?:/T)?)\s*[\d\.]+[—\-]\d{4}\*?",
                        replaces_raw,
                    )
                ]
                domain_label = (
                    f"{cur_category} / {cur_subcategory}" if cur_subcategory else cur_category
                )
                entry = {
                    "standard_code": meta["standard_code"],
                    "clean_code": meta["clean_code"],
                    "family_code": meta["family_code"],
                    "prefix": meta["prefix"],
                    "year": meta["year"],
                    "amendment": meta["amendment"],
                    "status": "downgraded_from_national_standard_to_industry" if is_downgraded else meta["status"],
                    "mandatory": meta["mandatory"],
                    "standard_level": meta["standard_level"],
                    "downgraded_to_industry_standard": is_downgraded,
                    "title_zh": r["name"].strip(),
                    "replaces_text": replaces_raw,
                    "superseded_standards": superseded_list,
                    "major_section": major_section,
                    "category": cur_category,
                    "subcategory": cur_subcategory,
                    "professional_domain": domain_label,
                    "is_sac_tc114_direct": not after_asterisk,
                    "has_english_translation_in_part3": meta["clean_code"] in part3_en_codes_set,
                    "book_page": book_page,
                    "pdf_page": p_idx + 1,
                }
                part1_entries.append(entry)
                current_sec_rows.append(entry)
    flush_part1_section()

    # 3. 解析第二部分（Pages 81-194, 0-indexed 80-193）：国际标准及国外法规
    part2_sections: list[dict] = []
    p2_major = ""
    p2_sub = ""
    p2_rows: list[dict] = []

    def flush_part2_section() -> None:
        nonlocal p2_rows
        if p2_rows:
            part2_sections.append(
                {
                    "major_section": p2_major,
                    "subsection": p2_sub,
                    "rows": list(p2_rows),
                }
            )
            p2_rows = []

    for p_idx in range(80, 194):
        book_page = p_idx - 4
        # Pages 113-118 (EU Old Directives) and P125 (GTR) and P128-132 (US EPA) have 3 columns; others have 2 columns
        has_3_cols = (112 <= p_idx <= 117) or (p_idx == 124) or (127 <= p_idx <= 131)
        c3_min = 345.0 if (127 <= p_idx <= 131) else 415.0
        recs = parse_catalog_three_or_two_col_page(
            doc[p_idx], has_third_col=has_3_cols, col2_x_min=175.0, col3_x_min=c3_min
        )
        for r in recs:
            if r["type"] == "HEAD":
                flush_part2_section()
                if r["size"] >= 13.5:
                    p2_major = r["head"].strip()
                    p2_sub = ""
                else:
                    p2_sub = r["head"].strip()
            elif r["type"] == "STD" and r["code"]:
                p2_rows.append(
                    {
                        "code": r["code"].strip(),
                        "title_zh": r["name"].strip(),
                        "extra": r["replaces"].strip(),
                        "major_section": p2_major,
                        "subsection": p2_sub,
                        "book_page": book_page,
                        "pdf_page": p_idx + 1,
                    }
                )
    flush_part2_section()

    # 4. 解析第四部分（Pages 199-212, 0-indexed 198-211）：标准号页码索引（每页 3 栏：标准号 | 页码）
    part4_index_entries: list[dict] = []
    for p_idx in range(198, len(doc)):
        d = doc[p_idx].get_text("dict")
        # 3 栏 x 区间：[0..195], [195..365], [365..600]
        lanes: list[list[tuple[float, float, str]]] = [[], [], []]
        for b in d["blocks"]:
            if "lines" not in b:
                continue
            for l in b["lines"]:
                txt = "".join(s["text"] for s in l["spans"]).strip()
                if not txt:
                    continue
                x0, y0, _, _ = l["bbox"]
                if y0 > 775.0 or y0 < 108.0:
                    continue
                if txt in ("标准号", "页码"):
                    continue
                lane_idx = 0 if x0 < 195.0 else (1 if x0 < 365.0 else 2)
                lanes[lane_idx].append((y0, x0, txt))

        for lane_idx, lane_items in enumerate(lanes):
            lane_items.sort(key=lambda x: (round(x[0] / 3.0), x[1]))
            code_x_max = [150.0, 320.0, 495.0][lane_idx]
            cur_idx_rec = None
            for y0, x0, txt in lane_items:
                if x0 < code_x_max:
                    if re.match(r"^(GB|QC|JT|CJ|HG|HJ|JB|YB|SH|QB|YD|JC)", txt):
                        cur_idx_rec = {"standard_code": normalize_std_code_display(txt), "book_pages": "", "index_pdf_page": p_idx + 1}
                        part4_index_entries.append(cur_idx_rec)
                    elif cur_idx_rec is not None:
                        cur_idx_rec["standard_code"] += txt
                else:
                    if cur_idx_rec is not None:
                        cur_idx_rec["book_pages"] += (", " + txt if cur_idx_rec["book_pages"] else txt)

    # 5. 生成完整 document.md 与 clauses.json
    clauses_out: list[dict] = []
    md_lines: list[str] = [
        "# 汽车标准法规目录 (2022)",
        "",
        "- **编制单位**: 全国汽车标准化技术委员会秘书处 (SAC/TC 114)",
        "- **统计截止日期**: 2022-01-01（2022年2月出版）",
        "- **总页数**: 212 页",
        f"- **第一部分（国内国家标准、行业标准及相关标准）条目数**: {len(part1_entries)} 条",
        f"- **第二部分（国际标准及国外法规）条目数**: {sum(len(s['rows']) for s in part2_sections)} 条",
        f"- **第三部分（馆藏重要中国汽车标准英文译本）条目数**: {len(part3_en_records)} 条",
        f"- **第四部分（国内标准目录索引）条目数**: {len(part4_index_entries)} 条",
        "",
        "---",
        "",
    ]

    # 前言
    preface_text = (
        "## 前言\n\n"
        "为使行业能够及时了解国内外汽车标准、法规的最新情况，全国汽车标准化技术委员会秘书处编辑了《汽车标准法规目录(2022)》（以下简称《目录》）。\n\n"
        "《目录》包括汽车、摩托车行业的国家标准、行业标准及国内相关标准、国际标准、欧洲联盟技术指令、联合国法规、全球技术法规、美国联邦汽车技术法规、美国汽车工程学会标准、日本工业标准、日本汽车工业协会标准等。\n\n"
        "《目录》中收集的标准和法规系截至 2022 年 1 月 1 日前批准发布的。\n\n"
        "- `*` — 国家标准降为行业标准，在原标准号后面加 `*` 符号，原国家标准已废止。\n"
        "- 《目录》中国内汽车国家标准、行业标准及相关标准代号有 `T` 的，为推荐性标准，否则为强制性标准。\n\n"
        "<table>\n"
        "  <tr><th>标准代号</th><th>代号含义</th></tr>\n"
        "  <tr><td>CJ</td><td>城镇建设行业标准</td></tr>\n"
        "  <tr><td>GB</td><td>国家标准</td></tr>\n"
        "  <tr><td>HG</td><td>化工行业标准</td></tr>\n"
        "  <tr><td>HJ</td><td>环境保护标准</td></tr>\n"
        "  <tr><td>QC</td><td>汽车行业标准</td></tr>\n"
        "  <tr><td>JB</td><td>机械行业标准</td></tr>\n"
        "  <tr><td>JT</td><td>交通行业标准</td></tr>\n"
        "  <tr><td>YB</td><td>黑色冶金行业标准</td></tr>\n"
        "  <tr><td>SH</td><td>石化行业标准</td></tr>\n"
        "  <tr><td>QB</td><td>轻工行业标准</td></tr>\n"
        "  <tr><td>YD</td><td>通信行业标准</td></tr>\n"
        "</table>"
    )
    md_lines.append(preface_text)
    md_lines.append("")
    clauses_out.append(
        {
            "clause_id": "前言",
            "title": "前言与标准代号说明",
            "raw_text": preface_text,
            "normative_citations": [],
            "normative_Citations": [],
            "tables_count": 1,
        }
    )

    # 第一部分
    md_lines.append("## 第一部分 国家标准、行业标准及相关标准")
    md_lines.append("")
    sec_counter = 0
    last_major = ""
    for sec in part1_sections:
        sec_counter += 1
        if sec["major_section"] != last_major:
            last_major = sec["major_section"]
            md_lines.append(f"### {last_major}")
            md_lines.append("")
        sec_title = f"{sec['category']} — {sec['subcategory']}" if sec["subcategory"] else sec["category"]
        cid = f"Part1.{sec_counter}"

        tbl_lines = [
            f"#### {cid} {sec_title}",
            "",
            "<table>",
            "  <tr><th>标准号</th><th>标准名称</th><th>代替标准</th><th>归口属性</th><th>页码</th></tr>",
        ]
        sec_cites = []
        for row in sec["rows"]:
            tc_label = "SAC/TC114直接归口" if row["is_sac_tc114_direct"] else "相关标准"
            tbl_lines.append(
                f"  <tr><td>{html.escape(row['standard_code'])}</td>"
                f"<td>{html.escape(row['title_zh'])}</td>"
                f"<td>{html.escape(row['replaces_text'])}</td>"
                f"<td>{tc_label}</td>"
                f"<td>{row['book_page']}</td></tr>"
            )
            sec_cites.append(row["clean_code"])
        tbl_lines.append("</table>")
        sec_block_md = "\n".join(tbl_lines)
        md_lines.append(sec_block_md)
        md_lines.append("")
        clauses_out.append(
            {
                "clause_id": cid,
                "title": f"{sec['major_section']} - {sec_title}",
                "raw_text": sec_block_md,
                "normative_citations": sec_cites,
                "normative_Citations": sec_cites,
                "tables_count": 1,
            }
        )

    # 第二部分
    md_lines.append("## 第二部分 国际标准及国外法规")
    md_lines.append("")
    p2_counter = 0
    last_p2_major = ""
    for sec in part2_sections:
        p2_counter += 1
        if sec["major_section"] != last_p2_major:
            last_p2_major = sec["major_section"]
            md_lines.append(f"### {last_p2_major}")
            md_lines.append("")
        sub_title = sec["subsection"] if sec["subsection"] else sec["major_section"]
        cid = f"Part2.{p2_counter}"
        tbl_lines = [
            f"#### {cid} {sub_title}",
            "",
            "<table>",
            "  <tr><th>标准/法规代号</th><th>标准/法规名称</th><th>附加信息/修订本</th><th>页码</th></tr>",
        ]
        for row in sec["rows"]:
            tbl_lines.append(
                f"  <tr><td>{html.escape(row['code'])}</td>"
                f"<td>{html.escape(row['title_zh'])}</td>"
                f"<td>{html.escape(row['extra'])}</td>"
                f"<td>{row['book_page']}</td></tr>"
            )
        tbl_lines.append("</table>")
        sec_block_md = "\n".join(tbl_lines)
        md_lines.append(sec_block_md)
        md_lines.append("")
        clauses_out.append(
            {
                "clause_id": cid,
                "title": f"{sec['major_section']} - {sub_title}",
                "raw_text": sec_block_md,
                "normative_citations": [],
                "normative_Citations": [],
                "tables_count": 1,
            }
        )

    # 第三部分
    md_lines.append("## 第三部分 馆藏资料：中国汽车强制性标准及重要的推荐性标准英文文本")
    md_lines.append("")
    p3_tbl = [
        "<table>",
        "  <tr><th>标准号</th><th>标准名称（馆藏英文译本对应中文名称）</th><th>页码</th></tr>",
    ]
    for r in part3_en_records:
        p3_tbl.append(
            f"  <tr><td>{html.escape(r['standard_code'])}</td>"
            f"<td>{html.escape(r['title_zh'])}</td>"
            f"<td>{r['book_page']}</td></tr>"
        )
    p3_tbl.append("</table>")
    p3_md = "\n".join(p3_tbl)
    md_lines.append(p3_md)
    md_lines.append("")
    clauses_out.append(
        {
            "clause_id": "Part3.1",
            "title": "中国汽车强制性标准及重要的推荐性标准英文文本",
            "raw_text": p3_md,
            "normative_citations": [r["clean_code"] for r in part3_en_records],
            "normative_Citations": [r["clean_code"] for r in part3_en_records],
            "tables_count": 1,
        }
    )

    # 第四部分
    md_lines.append("## 第四部分 汽车国家标准、行业标准及相关标准目录索引")
    md_lines.append("")
    p4_tbl = [
        "<table>",
        "  <tr><th>标准号</th><th>所在正文页码</th><th>索引页码(PDF)</th></tr>",
    ]
    for r in part4_index_entries:
        p4_tbl.append(
            f"  <tr><td>{html.escape(r['standard_code'])}</td>"
            f"<td>{html.escape(r['book_pages'])}</td>"
            f"<td>{r['index_pdf_page']}</td></tr>"
        )
    p4_tbl.append("</table>")
    p4_md = "\n".join(p4_tbl)
    md_lines.append(p4_md)
    md_lines.append("")
    clauses_out.append(
        {
            "clause_id": "Part4.1",
            "title": "汽车国家标准、行业标准及相关标准目录索引",
            "raw_text": p4_md,
            "normative_citations": [],
            "normative_Citations": [],
            "tables_count": 1,
        }
    )

    doc_md_path = output_dir / "document.md"
    clauses_json_path = output_dir / "clauses.json"
    doc_md_path.write_text("\n".join(md_lines), encoding="utf-8")
    clauses_json_path.write_text(json.dumps(clauses_out, ensure_ascii=False, indent=2), encoding="utf-8")

    # 6. 生成权威索引字典 catalog_index_2022.json
    by_prefix: dict[str, int] = {}
    by_category: dict[str, int] = {}
    by_family_code: dict[str, list[dict]] = {}
    for item in part1_entries:
        pfx = item["prefix"]
        by_prefix[pfx] = by_prefix.get(pfx, 0) + 1
        cat_key = f"{item['major_section']} :: {item['professional_domain']}"
        by_category[cat_key] = by_category.get(cat_key, 0) + 1
        by_family_code.setdefault(item["family_code"], []).append(
            {
                "standard_code": item["standard_code"],
                "clean_code": item["clean_code"],
                "year": item["year"],
                "amendment": item["amendment"],
                "title_zh": item["title_zh"],
                "mandatory": item["mandatory"],
                "status": item["status"],
                "major_section": item["major_section"],
                "category": item["category"],
                "subcategory": item["subcategory"],
                "professional_domain": item["professional_domain"],
                "superseded_standards": item["superseded_standards"],
                "has_english_translation_in_part3": item["has_english_translation_in_part3"],
                "book_page": item["book_page"],
            }
        )

    mandatory_count = sum(1 for x in part1_entries if x["mandatory"])
    recommended_count = len(part1_entries) - mandatory_count
    gb_count = sum(1 for x in part1_entries if x["prefix"] == "GB")
    gbt_count = sum(1 for x in part1_entries if x["prefix"] in ("GB/T", "GB/Z"))
    qct_count = sum(1 for x in part1_entries if x["prefix"].startswith("QC"))
    other_ind_count = len(part1_entries) - gb_count - gbt_count - qct_count

    catalog_index_payload = {
        "catalog_title": "汽车标准法规目录(2022)",
        "compiled_by": "全国汽车标准化技术委员会秘书处 (SAC/TC 114)",
        "cutoff_date": "2022-01-01",
        "publish_month": "2022-02",
        "source_pdf": str(pdf_path),
        "statistics": {
            "total_pdf_pages": len(doc),
            "part1_domestic_standards_total": len(part1_entries),
            "part1_mandatory_section_entries": sum(1 for x in part1_entries if x["major_section"] == "汽车强制性标准"),
            "part1_recommended_section_entries": sum(1 for x in part1_entries if x["major_section"] == "汽车推荐性标准"),
            "mandatory_standards_count": mandatory_count,
            "recommended_standards_count": recommended_count,
            "gb_mandatory_count": gb_count,
            "gbt_gbz_recommended_count": gbt_count,
            "qct_automotive_industry_count": qct_count,
            "other_related_industry_count": other_ind_count,
            "unique_family_codes_count": len(by_family_code),
            "downgraded_standards_count": sum(1 for x in part1_entries if x["downgraded_to_industry_standard"]),
            "part2_international_regulations_total": sum(len(s["rows"]) for s in part2_sections),
            "part3_english_translated_standards_total": len(part3_en_records),
            "part4_index_entries_total": len(part4_index_entries),
            "counts_by_prefix": dict(sorted(by_prefix.items(), key=lambda x: (-x[1], x[0]))),
            "counts_by_domain": by_category,
        },
        "standards": part1_entries,
        "by_family_code": by_family_code,
        "part3_english_editions_catalog": part3_en_records,
    }

    catalog_index_path = output_dir / "catalog_index_2022.json"
    catalog_index_path.write_text(json.dumps(catalog_index_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # 同步写入一份到 knowledge_base/operations/catalog_index_2022.json 供全局校验直接调用
    OPERATIONS_DIR.mkdir(parents=True, exist_ok=True)
    ops_catalog_index_path = OPERATIONS_DIR / "catalog_index_2022.json"
    ops_catalog_index_path.write_text(json.dumps(catalog_index_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[OK] Compiled 汽车标准法规目录(2022): "
        f"Part1_standards={len(part1_entries)} (GB={gb_count}, GB/T={gbt_count}, QC/T={qct_count}, Other={other_ind_count}), "
        f"Part2_intl={sum(len(s['rows']) for s in part2_sections)}, "
        f"Part3_EN={len(part3_en_records)}, Part4_index={len(part4_index_entries)}"
    )

    return {
        "source_pdf": str(pdf_path),
        "clean_filename": "Auto_Standards_Catalog_2022.pdf",
        "standard_code": "汽车标准法规目录(2022)",
        "family_code": "Auto_Standards_Catalog",
        "agency": "MIIT",
        "std_family": "Auto_Standards_Catalog",
        "edition": "2022",
        "language": "zh",
        "title_cn": "汽车标准法规目录(2022)",
        "title_en": "Catalogue of Automotive Standards and Regulations (2022)",
        "publish_date": "2022-02-01",
        "effective_date": "2022-01-01",
        "pages_count": len(doc),
        "clauses_count": len(clauses_out),
        "tables_count": len(clauses_out),
        "formulas_count": 0,
        "block_formulas_count": 0,
        "inline_formulas_count": 0,
        "normative_citations_count": len(by_family_code),
        "catalog_statistics": catalog_index_payload["statistics"],
        "output_dir": str(output_dir),
        "document_md": str(doc_md_path),
        "clauses_json": str(clauses_json_path),
        "catalog_index_json": str(catalog_index_path),
        "operations_catalog_index_json": str(ops_catalog_index_path),
    }


def main() -> None:
    OPERATIONS_DIR.mkdir(parents=True, exist_ok=True)
    compiled_docs: list[dict] = []

    for target in EN_TARGETS:
        res = compile_single_en_standard(target)
        compiled_docs.append(res)

    cat_res = compile_catalog_2022()
    compiled_docs.append(cat_res)

    manifest = {
        "batch_id": "batch_4",
        "description": "5 份英文译本标准 PDF (GB 24545-2019 EN, GB 26512-2021 EN, GB 38262-2019 EN, GB 4785-2019 EN, JT/T 1242-2019 EN) 与 212 页《汽车标准法规目录(2022)》高保真 Markdown 编译与中英对照/目录索引结构化",
        "parser_engine": "PyMuPDF Spatial BBox + pdfplumber 2D Grid Table Merger + Tree-Successor Clause State Machine + Catalog Column-Cluster Parser",
        "total_documents": len(compiled_docs),
        "en_standards_count": len(EN_TARGETS),
        "en_total_clauses": sum(d["clauses_count"] for d in compiled_docs[: len(EN_TARGETS)]),
        "en_total_tables": sum(d["tables_count"] for d in compiled_docs[: len(EN_TARGETS)]),
        "en_total_formulas": sum(d["formulas_count"] for d in compiled_docs[: len(EN_TARGETS)]),
        "en_total_aligned_cn_clauses": sum(d.get("aligned_cn_clauses_count", 0) for d in compiled_docs[: len(EN_TARGETS)]),
        "total_clauses": sum(d["clauses_count"] for d in compiled_docs),
        "total_tables": sum(d["tables_count"] for d in compiled_docs),
        "total_formulas": sum(d["formulas_count"] for d in compiled_docs),
        "catalog_2022_summary": cat_res["catalog_statistics"],
        "documents": compiled_docs,
    }

    manifest_path = OPERATIONS_DIR / "batch_4_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[SUCCESS] Batch-4 Manifest written to: {manifest_path}")


if __name__ == "__main__":
    main()
