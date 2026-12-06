#!/usr/bin/env python3
"""
MIIT 2026《道路机动车辆产品准入审查要求 + 同一型号与同一型式判定技术条件》多手段质量补齐编译器 (v3.1)
输入原件: inbox/Gonggao 产品准入审查要求+同一型式判定条件2026正式版.pdf (共 259 页)
核心产物（按业务模块独立拆分为两大主文档）:
  1. 第一大部分（p.1~69）: 01_道路机动车辆产品准入审查要求_2026完整还原版.md
  2. 第二大部分（p.70~259）: 02_同一型号与同一型式判定技术条件_2026完整还原版.md
"""

import json
import re
import sqlite3
from pathlib import Path
import pdfplumber
import pymupdf

ROOT_DIR = Path(__file__).resolve().parent.parent
PDF_PATH = ROOT_DIR / "inbox" / "Gonggao 产品准入审查要求+同一型式判定条件2026正式版.pdf"
OUT_DIR = ROOT_DIR / "knowledge_base" / "regulations" / "CN" / "MIIT" / "Gonggao_Access_SameType" / "editions" / "2026"
DB_PATH = ROOT_DIR / "knowledge_base" / "homologation.db"

# 全书 9 大篇章精确物理页码范围 (1-indexed, inclusive)
# module_group = 1 -> 第一大部分：道路机动车辆产品准入审查要求 (p.1~69)
# module_group = 2 -> 第二大部分：同一型号与同一型式判定技术条件 (p.70~259)
SECTIONS = [
    {
        "part_no": 1,
        "module_group": 1,
        "part_code": "正文",
        "title": "道路机动车辆产品准入审查要求（正文）",
        "start_page": 1,
        "end_page": 69,
        "filename": "part_01_道路机动车辆产品准入审查要求_正文.md",
    },
    {
        "part_no": 2,
        "module_group": 2,
        "part_code": "附1",
        "title": "附1：同一型号和同一型式有关术语和定义",
        "start_page": 70,
        "end_page": 70,
        "filename": "part_02_附1_同一型号和同一型式有关术语和定义.md",
    },
    {
        "part_no": 3,
        "module_group": 2,
        "part_code": "附2",
        "title": "附2：汽车及挂车产品同一型号判定技术条件",
        "start_page": 71,
        "end_page": 79,
        "filename": "part_03_附2_汽车及挂车产品同一型号判定技术条件.md",
    },
    {
        "part_no": 4,
        "module_group": 2,
        "part_code": "附2附录",
        "title": "附2附录：汽车及挂车产品型号编制规则",
        "start_page": 80,
        "end_page": 85,
        "filename": "part_04_附2附录_汽车及挂车产品型号编制规则.md",
    },
    {
        "part_no": 5,
        "module_group": 2,
        "part_code": "附3",
        "title": "附3：汽车及挂车产品同一型式判定技术条件",
        "start_page": 86,
        "end_page": 213,
        "filename": "part_05_附3_汽车及挂车产品同一型式判定技术条件.md",
    },
    {
        "part_no": 6,
        "module_group": 2,
        "part_code": "附4",
        "title": "附4：摩托车产品同一型号判定技术条件",
        "start_page": 214,
        "end_page": 215,
        "filename": "part_06_附4_摩托车产品同一型号判定技术条件.md",
    },
    {
        "part_no": 7,
        "module_group": 2,
        "part_code": "附5",
        "title": "附5：摩托车产品同一型式判定技术条件",
        "start_page": 216,
        "end_page": 245,
        "filename": "part_07_附5_摩托车产品同一型式判定技术条件.md",
    },
    {
        "part_no": 8,
        "module_group": 2,
        "part_code": "附6",
        "title": "附6：三轮汽车产品同一型号判定技术条件",
        "start_page": 246,
        "end_page": 247,
        "filename": "part_08_附6_三轮汽车产品同一型号判定技术条件.md",
    },
    {
        "part_no": 9,
        "module_group": 2,
        "part_code": "附7",
        "title": "附7：三轮汽车产品同一型式判定技术条件",
        "start_page": 248,
        "end_page": 259,
        "filename": "part_09_附7_三轮汽车产品同一型式判定技术条件.md",
    },
]

# 10 张逻辑大表与目标挂载条款映射
TABLE_CLAUSE_TARGET = {
    1: ("正文.2.2.1", "表 1 汽车及挂车类产品适用标准总表（跨 12 页无损合并）"),
    2: ("正文.2.2.2", "表 2 摩托车类产品适用标准总表（跨 3 页无损合并）"),
    3: ("正文.3.2", "表 3 载货汽车载质量利用系数限值要求"),
    4: ("正文.3.2", "表 4 越野货车载质量利用系数限值要求"),
    5: ("正文.4.1", "表 5 车辆基本特征参数表（汽车部分，共 43 项）"),
    6: ("正文.4.2", "表 6 其他参数及图纸清单表（汽车部分，共 876 项，跨 22 页无损合并）"),
    7: ("正文.4.3", "表 7 车辆基本特征参数表（摩托车部分，共 36 项）"),
    8: ("正文.4.4", "表 8 其他参数及图纸清单表（摩托车部分，共 314 项，跨 10 页无损合并）"),
    9: ("附2附录.5.2", "表 9 各类汽车（包括底盘）和挂车的车辆类别代号表"),
    10: ("附3.5.E1.2", "表 10 电动汽车用动力蓄电池尺寸范围约定表（单位：mm）"),
}

# Page 82 表9溢出到 Page 83 顶部的单框续表注原文（需缝合进表9末行并从 Page 83 正文中剔除）
PAGE_83_TABLE9_FOOTNOTE_CONT = (
    "用校车外的其他专用客车。\n"
    "8.本表乘用车，指符合 GB/T 3730.1—2022《汽车、挂车及汽车列车的术语和定义 第 1 部分：类型》中第 3.3.1 款定义的车辆，"
    "但不包括第 4.1.1 款定义的轿车、第 4.1.3 款定义的越野乘用车及第 4.1.5 款定义的专用乘用车。\n"
    "9.本表轿车，指符合 GB/T 3730.1—2022《汽车、挂车及汽车列车的术语和定义 第 1 部分：类型》中第 4.1.1 款定义的车辆。\n"
    "10.本表挂车，指符合 GB/T 3730.1—2022《汽车、挂车及汽车列车的术语和定义 第 1 部分：类型》中第 3.4 款定义的车辆，"
    "但不包括第 7.1.3 款定义的载客半挂车及 7.3.3 款定义的载客牵引杆挂车。"
)


def clean_cell(val: str | None) -> str:
    if val is None:
        return ""
    s = val.strip().replace("\uf06c", "• ")
    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    if not lines:
        return ""
    merged = [lines[0]]
    for ln in lines[1:]:
        if re.match(r"^(\d+[\.、）\)]|注\s*[：:]|备注\s*[：:])", ln):
            merged.append("<br/>" + ln)
        else:
            merged[-1] = merged[-1] + ln
    return "".join(merged)


def grid_to_html(rows: list[list[str | None]]) -> str:
    if not rows:
        return ""
    num_rows = len(rows)
    num_cols = max(len(r) for r in rows)
    norm = [list(r) + [None] * (num_cols - len(r)) for r in rows]

    # 对 9 列/6 列适用标准表：若跨页续表首行第 0 列项目大类与上一行所属大类完全相同，则置为 None 以实现跨页大类 rowspan 贯通
    if num_cols in (6, 9):
        active_cat = None
        for r in range(1, num_rows):
            c0 = clean_cell(norm[r][0])
            if c0 and not c0.startswith(("备注", "注")):
                if c0 == active_cat and norm[r][1] is not None:
                    norm[r][0] = None
                else:
                    active_cat = c0

    is_table3_payload = num_cols == 7 and "GB/T15089" in clean_cell(norm[0][0])

    owner = [[(r, c) for c in range(num_cols)] for r in range(num_rows)]
    for r in range(num_rows):
        for c in range(num_cols):
            if norm[r][c] is not None:
                continue
            # 特殊处理表3（载质量利用系数7列表）的前3行复合表头横向合并
            if is_table3_payload and r in (0, 1, 2):
                if c == 1 and norm[r][0] is not None:
                    owner[r][c] = (r, 0)
                    continue
                if r == 1 and c == 5 and norm[1][4] is not None:
                    owner[r][c] = (1, 4)
                    continue
                if r == 2 and c == 6:
                    owner[r][c] = (1, 6)
                    continue

            # 整行通栏备注/表注：仅 c=0 非空且后续全为 None
            if c > 0 and norm[r][0] is not None and all(norm[r][k] is None for k in range(1, num_cols)):
                owner[r][c] = owner[r][0]
            elif r == 0 and c > 0:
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
            rr, rc = owner[r][c]
            if (rr, rc) != (r, c):
                skip[r][c] = True
                rowspan[rr][rc] = max(rowspan[rr][rc], r - rr + 1)
                colspan[rr][rc] = max(colspan[rr][rc], c - rc + 1)

    header_row_limit = 3 if is_table3_payload else 1
    out = ["<table>"]
    for r in range(num_rows):
        out.append("  <tr>")
        tag = "th" if r < header_row_limit else "td"
        for c in range(num_cols):
            if skip[r][c]:
                continue
            rs = f' rowspan="{rowspan[r][c]}"' if rowspan[r][c] > 1 else ""
            cs = f' colspan="{colspan[r][c]}"' if colspan[r][c] > 1 else ""
            txt = clean_cell(norm[r][c])
            out.append(f"    <{tag}{rs}{cs}>{txt}</{tag}>")
        out.append("  </tr>")
    out.append("</table>")
    return "\n".join(out)


def extract_all_tables_and_bboxes(pdf_path: Path) -> tuple[dict[int, str], dict[int, list[tuple[float, float, float, float]]]]:
    page_bboxes: dict[int, list[tuple[float, float, float, float]]] = {}
    logical_grids: list[list[list[str | None]]] = []

    with pdfplumber.open(str(pdf_path)) as pdf:
        for p_idx, page in enumerate(pdf.pages):
            found = page.find_tables()
            if not found:
                continue
            page_bboxes[p_idx] = [t.bbox for t in found]
            extracted = page.extract_tables()

            for t_idx, grid in enumerate(extracted):
                if not grid or len(grid) < 2:
                    continue
                # Page 82 (p_idx == 81) 表9：将溢出到 Page 83 顶部的第 7~10 条表注无缝拼接到表9末行
                if p_idx == 81 and grid[-1][0] and "5.6.1" in grid[-1][0]:
                    grid[-1][0] = grid[-1][0].rstrip() + PAGE_83_TABLE9_FOOTNOTE_CONT

                header_sig = [clean_cell(c) for c in grid[0]]
                is_new_param_table_start = (
                    (p_idx == 36 and t_idx == 1)  # p.37 T1: 4.2 其他参数(汽车)
                    or (p_idx == 57 and t_idx == 1)  # p.58 T1: 4.3 基本特征参数(摩托车)
                    or (p_idx == 58 and t_idx == 1)  # p.59 T1: 4.4 其他参数(摩托车)
                )

                if (
                    logical_grids
                    and not is_new_param_table_start
                    and len(logical_grids[-1][0]) == len(grid[0])
                    and [clean_cell(c) for c in logical_grids[-1][0]] == header_sig
                ):
                    prev_grid = logical_grids[-1]
                    body_rows = grid[1:]
                    if (
                        body_rows
                        and prev_grid[-1][0] is not None
                        and all(x is None for x in prev_grid[-1][1:])
                        and body_rows[0][0] is not None
                        and all(x is None for x in body_rows[0][1:])
                    ):
                        prev_grid[-1][0] = prev_grid[-1][0].rstrip() + body_rows[0][0].lstrip()
                        body_rows = body_rows[1:]
                    prev_grid.extend(body_rows)
                else:
                    logical_grids.append(grid)

    tables_by_id: dict[int, str] = {}
    for idx, g in enumerate(logical_grids, 1):
        tables_by_id[idx] = grid_to_html(g)
    return tables_by_id, page_bboxes


def clean_page_lines(raw_text: str, page_1idx: int) -> list[str]:
    """清理单页文本：剔除顶部纯数字页码、缝合独立成行的条款号（如 5.E0\\n暂无、5.12\\n车辆转向通道圆）、转换 \uf06c 为标准列表符"""
    raw_lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    filtered = []
    for idx, ln in enumerate(raw_lines):
        if idx == 0 and re.match(r"^\d{1,3}$", ln):
            continue
        if ln == "（本页无正文）":
            continue
        # Page 83 顶部属于 Page 82 表9的溢出表注（已在表9末行无缝拼接），在 Page 83 正文中跳过直到 "5.3 主参数代号"
        filtered.append(ln)

    if page_1idx == 83:
        for i, ln in enumerate(filtered):
            if ln.startswith("5.3"):
                filtered = filtered[i:]
                break

    # 缝合独立成行的 5.XX 条款号（如 Page 181 "5.E0\n暂无"、Page 251 "5.12\n车辆转向通道圆"）
    stitched: list[str] = []
    skip_next = False
    for i, ln in enumerate(filtered):
        if skip_next:
            skip_next = False
            continue
        if re.match(r"^5\.[A-Z0-9]{1,2}$", ln) and i + 1 < len(filtered):
            ln = f"{ln} {filtered[i + 1]}"
            skip_next = True
        if ln.startswith("\uf06c"):
            ln = "- " + ln.lstrip("\uf06c").strip()
        else:
            ln = ln.replace("\uf06c", "• ")
        ln = ln.replace("\u3000", " ")
        stitched.append(ln)
    return stitched


def is_gonggao_subheading(line: str, clause_id: str = "") -> bool:
    s = line.strip()
    is_test_item = bool(re.match(r"^附[357]\.5\.", clause_id))
    max_len = 50 if is_test_item else 16
    if not s or len(s) > max_len:
        return False
    if s.startswith("- "):
        return False
    if (s.count("（") != s.count("）")) or (s.count("(") != s.count(")")):
        return False
    s_no_paren = re.sub(r"[（\(][^）\)]*[）\)]", "", s).strip()
    if any(p in s_no_paren for p in ("，", ",", "。", "；", ";", "—", "“", "”")):
        return False
    if s_no_paren.endswith(("：", ":")):
        return False
    if not is_test_item and ("：" in s_no_paren or ":" in s_no_paren or "、" in s_no_paren):
        if s_no_paren != "新技术、新材料、新工艺要求":
            return False
    if re.search(r"(不得|不应|不大于|不小于|不超过|允许|应当|应符合|还应|是指|对于|按照|采用|如果|当对|为了|连接为|满足以下|可视为)", s_no_paren):
        return False
    return True


def repair_gonggao_formulas_and_diagrams(text: str, clause_id: str) -> str:
    text = re.sub(
        r"□□〇〇〇〇□□□◇◇\s*企业自定义代号\s*专用汽车分类代号\s*产品序号\s*主参数代号\s*车辆类别代号\s*企业名称代号",
        "",
        text,
        flags=re.DOTALL,
    )

    if clause_id == "附2附录.5":
        diagram = (
            "\n\n```text\n"
            "┌──────────┐ ┌────────┐ ┌────────┐ ┌────────┐ ┌────────────┐ ┌──────────┐\n"
            "│  □□(□)   │ │   〇   │ │  〇〇  │ │   〇   │ │    □□□     │ │   ◇◇     │\n"
            "└────┬─────┘ └───┬────┘ └───┬────┘ └───┬────┘ └─────┬──────┘ └────┬─────┘\n"
            "     ├─ 企业名称代号（2～3位汉语拼音字母）\n"
            "                 ├─ 车辆类别代号（1位阿拉伯数字，如 1-货车/6-客车/7-轿车/9-半挂车）\n"
            "                            ├─ 主参数代号（2位阿拉伯数字，总质量/车长/排量）\n"
            "                                       ├─ 产品序号（1位阿拉伯数字，投产顺序号）\n"
            "                                                    ├─ 专用汽车分类代号（3位汉语拼音字母，仅专用汽车/专用挂车）\n"
            "                                                                  └─ 企业自定义代号（按需附加）\n"
            "```"
        )
        if "如下图：" in text and "┌──" not in text:
            text = text.replace("如下图：", "如下图：" + diagram)

    text = re.sub(
        r"载质量利用系数\s*=\s*（额定载质量\s*\+\s*驾驶室乘员质量）\s*/\s*整备质量，",
        lambda _: "\n\n$$\n\\text{载质量利用系数} = \\frac{\\text{额定载质量} + \\text{驾驶室乘员质量}}{\\text{整备质量}}\n$$\n\n",
        text,
    )

    text = re.sub(
        r"1\.0\s*≤\s*罐体总容量（m3）\s*/\s*\[额定载质量（kg）\s*/\s*介质密度\s*（kg/m3）\]\s*≤\s*1\.05",
        lambda _: "\n\n$$\n1.0 \\leqslant \\frac{\\text{罐体总容量}\\ (\\mathrm{m^3})}{\\text{额定载质量}\\ (\\mathrm{kg}) / \\text{介质密度}\\ (\\mathrm{kg/m^3})} \\leqslant 1.05\n$$\n\n",
        text,
    )

    text = re.sub(
        r"均须按照以下公式确定其比例：[\s\-]*E\s*=\s*V2\s*[−\-]\s*V1[\s\-]*V1[\s\-]*公式中，V1\s*和\s*V2\s*分别为",
        lambda _: (
            "均须按照以下公式确定其比例：\n\n"
            "$$\n"
            "E = \\frac{V_2 - V_1}{V_1}\n"
            "$$\n\n"
            "公式中，$V_1$ 和 $V_2$ 分别为"
        ),
        text,
        flags=re.DOTALL,
    )
    text = text.replace("|E|≤8%", "$|E| \\leqslant 8\\%$")
    return text


def unwrap_gonggao_paragraphs(raw_lines: list[str], clause_id: str, tables_by_id: dict[int, str]) -> str:
    """
    将 PDF 折行合并为自然段落，核心增强：
    1. 保持一级列表项（`- `）下的无符号分号子项自动转为二级缩进列表（`  - `），拒绝与上一行粘连！
    2. 在 正文.3.2 中原位注入 表3 与 表4，使表注（注：1）~7））严格紧跟在各自表格下方。
    """
    if not raw_lines:
        return ""

    blocks: list[str] = []
    in_html = False

    new_block_re = re.compile(
        r"^("
        r"-\s+|"
        r"[a-z]\)|[a-z]）|\d+\)|(?<!（)\d+）|（\d+）|①|②|③|"
        r"注\s*\d*\s*[：:]|备注\s*[：:]|"
        r"对于.{2,25}(?:车辆|车型|车|排放|试验)|"
        r"(?:信息安全|数据处理功能).{2,15}条件|"
        r"如符合下述规定|"
        r"按照动态确定|"
        r"M、N\s*类车辆[：:]|O\s*类车辆[：:]|M\s*类车辆[：:]|N\s*类车辆[：:]|"
        r"(?:GB|GB/T|QC/T|JB/T|HJ|ECE|UN)\s*[0-9]{3,5}(?:\.[0-9]+)?(?:[—\-][0-9]{4})?(?:（[^）]+）)?$|"
        r"<table|</table|<tr|<td|<th|\*\*表"
        r")"
    )

    for idx, s in enumerate(raw_lines):
        # 正文.3.2 原位注入表3（载货汽车载质量利用系数限值要求）
        if clause_id == "正文.3.2" and s == "载质量系数限值要求":
            t3_title = TABLE_CLAUSE_TARGET[3][1]
            blocks.append(f"**{t3_title}**\n\n{tables_by_id[3]}")
            continue
        if s in ("载质量系数限值要求", "表", "蓄电池尺寸范围", "单位为毫米"):
            continue

        if s.startswith("<table"):
            in_html = True
            blocks.append(s)
            if s.endswith("</table>"):
                in_html = False
            continue
        if in_html:
            blocks[-1] += "\n" + s
            if s.endswith("</table>"):
                in_html = False
            continue

        if not blocks:
            blocks.append(s)
            continue

        prev = blocks[-1]
        prev_unclosed = (prev.count("（") > prev.count("）")) or (prev.count("(") > prev.count(")")) or (prev.count("[") > prev.count("]"))

        is_test_item = bool(re.match(r"^附[357]\.5\.", clause_id))
        # 若在附3/5/7的 5.x 强检项目中，首行标题过长（>=18字）或括号未闭合而折行到了第2行（且第2行不是标准号或列表），先缝合完整标题
        if (
            is_test_item
            and len(blocks) == 1
            and idx == 1
            and (prev_unclosed or len(prev) >= 18)
            and not re.match(r"^(?:GB|GB/T|QC/T|JB/T|HJ|CNCA|工信部|- |• |\uf06c|注[：:]|相关标准|同一|对于|无视同|暂无)", s)
        ):
            blocks[-1] = prev + s
            continue

        # 若第 0 段是真正的独立条标题，则下一行必须另起新段
        if len(blocks) == 1 and is_gonggao_subheading(prev, clause_id):
            blocks.append(s)
            continue

        # 若上一行是独立标准代号行或小标题，下一行必须另起新段
        if re.match(r"^(?:GB|GB/T|QC/T|JB/T|HJ|CNCA)[/\sA-Za-z0-9\.\-—（）\(\)、，]+$", prev) and len(prev) <= 45:
            blocks.append(s)
            continue
        if prev.endswith(("视同判定条件", "直接视同条件")) and len(prev) <= 25:
            blocks.append(s)
            continue

        # 判断上一行是否为短名词型一级列表小标题（如 "- 燃料/空气计量方式"、"- 炭罐"）
        is_short_bullet_head = (
            prev.startswith("- ")
            and len(prev) <= 20
            and not prev_unclosed
            and not any(p in prev for p in ("，", "。", "；", "：", ":"))
            and not s.startswith("- ")
        )
        if is_short_bullet_head:
            blocks[-1] = f"- **{prev[2:].strip()}**"
            blocks.append("  - " + s)
            continue

        if (not prev_unclosed and new_block_re.match(s)) or prev.endswith("</table>") or prev.startswith("**表"):
            blocks.append(s)
        elif not prev_unclosed and prev.endswith(("。", "；", "：", ":")):
            # 若当前处于一级/二级列表项内部（以 "- " 或 "  - " 开头），且下一行不是新的一级列表或注，则自动作为二级缩进子项 "  - "！
            if prev.startswith(("- ", "  - ")) and not s.startswith("- "):
                blocks.append("  - " + s)
            else:
                blocks.append(s)
                # 正文.3.2 原位注入表4（越野货车载质量利用系数限值要求）
                if clause_id == "正文.3.2" and blocks[-1].startswith("越野货车和越野厢式货车载质量利用系数应符合下列限值要求："):
                    t4_title = TABLE_CLAUSE_TARGET[4][1]
                    blocks.append(f"**{t4_title}**\n\n{tables_by_id[4]}")
        else:
            if re.search(r"[A-Za-z0-9]$", prev) and re.match(r"^[A-Za-z0-9]", s):
                blocks[-1] = prev + " " + s
            else:
                blocks[-1] = prev + s
                if clause_id == "正文.3.2" and blocks[-1].startswith("越野货车和越野厢式货车载质量利用系数应符合下列限值要求：") and blocks[-1].endswith("："):
                    t4_title = TABLE_CLAUSE_TARGET[4][1]
                    blocks.append(f"**{t4_title}**\n\n{tables_by_id[4]}")

    joined = "\n\n".join(blocks)
    return repair_gonggao_formulas_and_diagrams(joined, clause_id)


def is_valid_gonggao_clause_start(part_code: str, cand_num: str, rest_text: str, seen_in_part: set[str], prev_line: str) -> bool:
    if rest_text.startswith(("—", "-", "～", "~")) or re.match(r"^\d{4}", rest_text):
        return False
    if re.match(r"^(款|条|项|章|的|要求|规定|或|和|及|、|，|。|L|kg|mm)", rest_text):
        return False
    # 拦截 "4.GB/T 37706" 这类编号后直接跟标准代号的备注行
    if re.match(r"^\d+\.GB", f"{cand_num}{rest_text}"):
        return False
    first_seg = cand_num.split(".")[0]
    if len(first_seg) >= 3:
        return False
    if not rest_text or rest_text in ("。", "；", "，") or rest_text.startswith("≤"):
        return False
    if prev_line and re.search(r"(?:按|符合|满足|见|第|及|和|或|与)\s*$", prev_line):
        return False
    if cand_num in seen_in_part:
        return False
    return True


def extract_citations(text: str) -> list[dict]:
    citations = []
    ext_pattern = re.compile(r"((?:GB/T|GB|GA|XF|QC/T|JT/T|JB/T|HJ/T|HJ|TSG)\s*[A-Z0-9]+(?:\.[0-9]+)?(?:[—\-]\d{4})?)")
    seen = set()
    for m in ext_pattern.finditer(text):
        code = re.sub(r"\s+", " ", m.group(1).strip())
        if code not in seen:
            seen.add(code)
            fam = code.split("—")[0].split("-")[0].strip()
            fam = re.sub(r"^(GB/T|GB|QC/T|JB/T|HJ/T|HJ|TSG)\s*(\d)", r"\1 \2", fam)
            citations.append({
                "target_family_code": fam,
                "target_clause_id": code,
                "relation_type": "cites_standard",
            })
    return citations


def infer_vehicles(part_code: str, text: str) -> list[str]:
    if part_code in ("附4", "附5"):
        return ["L/摩托车"]
    if part_code in ("附6", "附7"):
        return ["三轮汽车"]
    mapping = [
        ("乘用车", "M1/乘用车"),
        ("M1", "M1/乘用车"),
        ("客车", "M2_M3/客车"),
        ("M2", "M2_M3/客车"),
        ("M3", "M2_M3/客车"),
        ("校车", "校车"),
        ("货车", "N/货车"),
        ("N1", "N/货车"),
        ("N2", "N/货车"),
        ("N3", "N/货车"),
        ("危险货物", "危险货物运输车"),
        ("专用车", "专用车/专项作业车"),
        ("专用汽车", "专用车/专项作业车"),
        ("挂车", "O/挂车"),
        ("O类", "O/挂车"),
        ("摩托车", "L/摩托车"),
        ("三轮汽车", "三轮汽车"),
    ]
    found = []
    for kw, label in mapping:
        if kw in text and label not in found:
            found.append(label)
    return found if found else ["M/N/O 汽车及挂车"]


def infer_powertrains(text: str) -> list[str]:
    mapping = [
        ("纯电动", "BEV"),
        ("混合动力", "HEV/PHEV"),
        ("燃料电池", "FCV"),
        ("氢", "FCV"),
        ("电动汽车", "EV"),
        ("动力蓄电池", "EV"),
        ("驱动电机", "EV"),
        ("换电", "BEV_SWAP"),
        ("燃气", "GAS"),
        ("甲醇", "METHANOL"),
        ("汽油", "ICE_GASOLINE"),
        ("柴油", "ICE_DIESEL"),
    ]
    found = []
    for kw, label in mapping:
        if kw in text and label not in found:
            found.append(label)
    return found if found else ["ALL"]


def parse_all_sections(
    pdf_path: Path,
    tables_by_id: dict[int, str],
    page_bboxes: dict[int, list[tuple[float, float, float, float]]],
) -> dict[str, dict]:
    doc = pymupdf.open(str(pdf_path))
    all_clauses: dict[str, dict] = {}

    clause_to_tables: dict[str, list[tuple[int, str]]] = {}
    for t_id, (target_cid, t_title) in TABLE_CLAUSE_TARGET.items():
        # 表3 与 表4 已在 unwrap_gonggao_paragraphs 中针对 正文.3.2 原位注入，避免在末尾重复追加
        if t_id in (3, 4):
            continue
        clause_to_tables.setdefault(target_cid, []).append((t_id, t_title))

    cn_sec_re = re.compile(r"^([一二三四五六七八九十]+)、\s*(.+)$")
    top_num_re = re.compile(r"^([1-5])[\.、]\s*([\u4e00-\u9fa5].*)$")
    # 兼容条款号与中文/左引号之间无空格的情况（如 3.28.9“汽车生产企业名称”）
    sub_clause_re = re.compile(r"^([1-5]\.[A-Z0-9]{1,3}(?:\.\d+){0,3})(?:\s+(.*)|([“\u4e00-\u9fa5].*))?$")

    for sec in SECTIONS:
        part_code = sec["part_code"]
        part_title = sec["title"]
        p_start = sec["start_page"]
        p_end = sec["end_page"]

        part_lines: list[str] = []
        for p_1idx in range(p_start, p_end + 1):
            p_0idx = p_1idx - 1
            tb_list = page_bboxes.get(p_0idx, [])
            if tb_list:
                kept = []
                for b in doc[p_0idx].get_text("blocks"):
                    x0, y0, x1, y1, btxt, bno, btype = b
                    if btype != 0:
                        continue
                    y_mid = (y0 + y1) / 2.0
                    if not any((tb[1] - 2.0) <= y_mid <= (tb[3] + 2.0) for tb in tb_list):
                        kept.append(btxt)
                raw_txt = "\n".join(kept)
            else:
                raw_txt = doc[p_0idx].get_text("text")

            part_lines.extend(clean_page_lines(raw_txt, p_1idx))

        seen_in_part: set[str] = set()
        current_local_id = "导言"
        current_title = part_title
        current_buf: list[str] = []

        def flush_clause():
            nonlocal current_local_id, current_title, current_buf
            if not current_buf and current_local_id == "导言":
                return
            full_cid = f"{part_code}.{current_local_id}"

            has_2d = False
            body_text = unwrap_gonggao_paragraphs(current_buf, full_cid, tables_by_id)
            if full_cid in clause_to_tables:
                for t_id, t_title in clause_to_tables[full_cid]:
                    if t_id in tables_by_id:
                        body_text += f"\n\n**{t_title}**\n\n{tables_by_id[t_id]}"
                        has_2d = True

            all_clauses[full_cid] = {
                "clause_id": full_cid,
                "local_id": current_local_id,
                "part_no": sec["part_no"],
                "module_group": sec["module_group"],
                "part_code": part_code,
                "part_title": part_title,
                "clause_title": current_title,
                "raw_text": body_text,
                "has_2d_table": has_2d or ("<table>" in body_text),
                "applicable_vehicles": infer_vehicles(part_code, body_text),
                "applicable_powertrains": infer_powertrains(body_text),
                "citations": extract_citations(body_text),
            }

        prev_ln = ""
        for ln in part_lines:
            if ln in ("附件2", "道路机动车辆产品准入审查要求", "附1", "附2", "附录", "附3", "附4", "附5", "附6", "附7"):
                prev_ln = ln
                continue
            if ln in (
                "同一型号和同一型式有关术语和定义",
                "汽车及挂车产品同一型号判定技术条件",
                "汽车及挂车产品型号编制规则",
                "汽车及挂车产品同一型式判定技术条件",
                "摩托车产品同一型号判定技术条件",
                "摩托车产品同一型式判定技术条件",
                "三轮汽车产品同一型号判定技术条件",
                "三轮汽车产品同一型式判定技术条件",
            ):
                prev_ln = ln
                continue

            m_cn = cn_sec_re.match(ln)
            if m_cn and part_code == "正文":
                flush_clause()
                current_local_id = m_cn.group(1)
                current_title = ln
                current_buf = [ln]
                seen_in_part.add(current_local_id)
                prev_ln = ln
                continue

            m_top = top_num_re.match(ln)
            if m_top and part_code != "正文":
                cand = m_top.group(1)
                rest = m_top.group(2).strip()
                if cand not in seen_in_part and len(rest) <= 25:
                    flush_clause()
                    current_local_id = cand
                    current_title = f"{cand}. {rest}"
                    current_buf = [current_title]
                    seen_in_part.add(cand)
                    prev_ln = ln
                    continue

            m_sub = sub_clause_re.match(ln)
            if m_sub:
                cand = m_sub.group(1)
                rest = (m_sub.group(2) or m_sub.group(3) or "").strip()
                if part_code == "正文" and cand == "3.16" and "3.16" in seen_in_part and "3.16.1" not in seen_in_part:
                    cand = "3.16.1"

                if is_valid_gonggao_clause_start(part_code, cand, rest, seen_in_part, prev_ln):
                    flush_clause()
                    current_local_id = cand
                    current_title = f"{cand} {rest}".strip()
                    current_buf = [rest] if rest else []
                    seen_in_part.add(cand)
                    prev_ln = ln
                    continue

            current_buf.append(ln)
            prev_ln = ln

        flush_clause()

    return all_clauses


def format_clause_markdown(c: dict) -> str:
    local_id = c["local_id"]
    body = c["raw_text"].strip()
    lines = [ln for ln in body.splitlines() if ln.strip()]

    if local_id in ("一", "二", "三", "四", "五") or re.match(r"^[1-5]$", local_id):
        heading = lines[0] if lines else c["clause_title"]
        rest = "\n\n".join(lines[1:]) if len(lines) > 1 else ""
        return f"### {heading}\n\n{rest}".strip()

    depth = len(local_id.split("."))
    hashes = "###" if depth <= 2 else "####"

    if not lines:
        return f"{hashes} {local_id}"

    first = lines[0]
    if is_gonggao_subheading(first, c["clause_id"]):
        rest = "\n".join(lines[1:]).strip()
        return f"{hashes} {local_id} {first}\n\n{rest}".strip()
    else:
        return f"**{local_id}** {body}"


def write_outputs(clauses: dict[str, dict]) -> tuple[Path, Path]:
    """
    输出两大核心独立完整还原版 Markdown 文件 + 9 份分册卡片：
    1. 01_道路机动车辆产品准入审查要求_2026完整还原版.md (对应 PDF 第 1~69 页)
    2. 02_同一型号与同一型式判定技术条件_2026完整还原版.md (对应 PDF 第 70~259 页：附1~附7)
    """
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "clauses.json", "w", encoding="utf-8") as f:
        json.dump(clauses, f, ensure_ascii=False, indent=2)

    by_part: dict[int, list[dict]] = {}
    for c in clauses.values():
        by_part.setdefault(c["part_no"], []).append(c)

    doc1_lines = [
        "# 第一部分：道路机动车辆产品准入审查要求（2026正式版）",
        "",
        "> **发布机关**：中华人民共和国工业和信息化部（MIIT） | **对应原件页码**：第 1 ～ 69 页  ",
        "> **核心内容**：一、名词术语（`1.1~1.10`） · 二、技术要求与适用标准总表（`2.1~2.2.2`，表1～表2） · 三、31项专项技术要求（`3.1~3.31`，表3～表4） · 四、产品主要技术参数及图纸清单（`4.1~4.4`，表5～表8：汽车876项+摩托车314项） · 五、车辆产品同一型号和同一型式引出",
        "",
        "---",
        "",
    ]

    doc2_lines = [
        "# 第二部分：道路机动车辆同一型号与同一型式判定技术条件（2026正式版）",
        "",
        "> **发布机关**：中华人民共和国工业和信息化部（MIIT） | **对应原件页码**：第 70 ～ 259 页（共 190 页）  ",
        "> **核心内容**：附1《同一型号和同一型式有关术语和定义》 · 附2《汽车及挂车产品同一型号判定技术条件》及附录《型号编制规则》 · **附3《汽车及挂车产品同一型式判定技术条件》（5.1~5.J3 共380项强检视同法典）** · 附4/5《摩托车同一型号与同一型式判定》 · 附6/7《三轮汽车同一型号与同一型式判定》",
        "",
        "---",
        "",
    ]

    for sec in SECTIONS:
        pno = sec["part_no"]
        mgroup = sec["module_group"]
        p_clauses = by_part.get(pno, [])
        target_doc_lines = doc1_lines if mgroup == 1 else doc2_lines

        target_doc_lines.extend([f"## {sec['title']}", ""])

        part_md_lines = [
            "---",
            'family_code: "MIIT-GONGGAO-ACCESS"',
            'edition_code: "2026"',
            f'part_code: "{sec["part_code"]}"',
            f'part_title: "{sec["title"]}"',
            f"clause_count: {len(p_clauses)}",
            "---",
            "",
            f"# {sec['title']}",
            "",
        ]

        for c in p_clauses:
            rendered = format_clause_markdown(c)
            target_doc_lines.append(rendered)
            target_doc_lines.append("")

            part_md_lines.append(f"## 条款 `{c['clause_id']}`")
            badges = [
                f"**适用车型**: `{', '.join(c['applicable_vehicles'])}`",
                f"**动力类型**: `{', '.join(c['applicable_powertrains'])}`",
            ]
            if c["has_2d_table"]:
                badges.append("**含跨页二维大表**: `是`")
            if c["citations"]:
                cites = ", ".join(x["target_clause_id"] for x in c["citations"][:12])
                if len(c["citations"]) > 12:
                    cites += f" 等 {len(c['citations'])} 项标准"
                badges.append(f"**关联标准**: `{cites}`")
            part_md_lines.append("- " + " | ".join(badges))
            part_md_lines.append("")
            part_md_lines.append(rendered)
            part_md_lines.append("")

        (OUT_DIR / sec["filename"]).write_text("\n".join(part_md_lines), encoding="utf-8")

    doc1_path = OUT_DIR / "01_道路机动车辆产品准入审查要求_2026完整还原版.md"
    doc2_path = OUT_DIR / "02_同一型号与同一型式判定技术条件_2026完整还原版.md"
    doc1_path.write_text("\n".join(doc1_lines), encoding="utf-8")
    doc2_path.write_text("\n".join(doc2_lines), encoding="utf-8")

    # 同步保留合订全文以便全局检索
    combined_path = OUT_DIR / "Gonggao_2026_产品准入审查要求与同一型式判定条件_完整还原全文.md"
    combined_path.write_text("\n".join(doc1_lines + ["", "---", ""] + doc2_lines), encoding="utf-8")
    return doc1_path, doc2_path


def save_to_sqlite(clauses: dict[str, dict]) -> int:
    conn = sqlite3.connect(str(DB_PATH))
    fam_code = "MIIT-GONGGAO-ACCESS"
    ed_uid = f"{fam_code}::2026"
    total_citations = 0

    with conn:
        conn.execute(
            """
            INSERT INTO regulation_families
            (family_code, title_zh, title_en, subtype, jurisdiction_region, authorities_json, mandatory, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(family_code) DO UPDATE SET
                title_zh=excluded.title_zh,
                authorities_json=excluded.authorities_json
            """,
            (
                fam_code,
                "道路机动车辆产品准入审查要求（含同一型号与同一型式判定技术条件）",
                "MIIT Road Power-Driven Vehicle Product Access Review & Same-Type Adjudication Requirements",
                "ministry_regulation",
                "CN",
                json.dumps(["MIIT (工业和信息化部)"], ensure_ascii=False),
                1,
                "分为两大独立子模块：01_道路机动车辆产品准入审查要求 (p.1-69) 与 02_同一型号与同一型式判定技术条件 (p.70-259)",
            ),
        )
        conn.execute(
            """
            INSERT INTO regulation_editions
            (edition_uid, family_code, edition_code, full_code, lifecycle_stage, publish_date, effective_date_new_type, source_file_path, compiled_dir_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(edition_uid) DO UPDATE SET
                source_file_path=excluded.source_file_path,
                compiled_dir_path=excluded.compiled_dir_path
            """,
            (
                ed_uid,
                fam_code,
                "2026",
                "MIIT-GONGGAO-ACCESS-2026",
                "effective",
                "2026-01-28",
                "2026-01-28",
                "inbox/Gonggao 产品准入审查要求+同一型式判定条件2026正式版.pdf",
                "knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026",
            ),
        )

        conn.execute("DELETE FROM regulation_clauses WHERE edition_uid = ?", (ed_uid,))
        conn.execute("DELETE FROM clauses_fts WHERE edition_uid = ?", (ed_uid,))
        conn.execute("DELETE FROM citation_relations WHERE source_clause_uid LIKE 'MIIT-GONGGAO-ACCESS::%'")

        for cid, c in clauses.items():
            c_uid = f"{ed_uid}::{cid}"
            conn.execute(
                """
                INSERT INTO regulation_clauses
                (clause_uid, edition_uid, clause_id, parent_clause_id, chapter_path_json, raw_text,
                 normative_modality, applicable_vehicles_json, applicable_powertrains_json, system_tags_json,
                 key_metrics_json, transition_note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    c_uid,
                    ed_uid,
                    cid,
                    c["part_code"],
                    json.dumps([c["part_title"], c["clause_title"]], ensure_ascii=False),
                    c["raw_text"],
                    "mandatory_adjudication",
                    json.dumps(c["applicable_vehicles"], ensure_ascii=False),
                    json.dumps(c["applicable_powertrains"], ensure_ascii=False),
                    json.dumps([c["part_code"]], ensure_ascii=False),
                    "{}",
                    None,
                ),
            )
            conn.execute(
                """
                INSERT INTO clauses_fts (clause_uid, edition_uid, clause_id, chapter_path_json, raw_text, system_tags_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (c_uid, ed_uid, cid, f"{c['part_title']} > {c['clause_title']}", c["raw_text"], c["part_code"]),
            )
            for cite in c["citations"]:
                conn.execute(
                    """
                    INSERT INTO citation_relations
                    (source_clause_uid, target_family_code, target_clause_id, relation_type, citation_context)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (c_uid, cite["target_family_code"], cite["target_clause_id"], cite["relation_type"], None),
                )
                total_citations += 1
    return total_citations


def audit_gonggao_quality(clauses: dict[str, dict], doc1_path: Path, doc2_path: Path) -> dict:
    txt1 = doc1_path.read_text(encoding="utf-8")
    txt2 = doc2_path.read_text(encoding="utf-8")
    full_txt = txt1 + "\n" + txt2
    pua_rem = full_txt.count("\uf06c")
    tables_doc1 = txt1.count("<table>")
    tables_doc2 = txt2.count("<table>")
    scrambled_diagram = 1 if "□□〇〇〇〇□□□◇◇" in full_txt else 0
    unformatted_e_formula = 1 if re.search(r"E\s*=\s*V2\s*[−\-]\s*V1\s+V1", full_txt) else 0
    sub_bullets_restored = txt2.count("\n  - ")
    doc1_clauses = sum(1 for c in clauses.values() if c["module_group"] == 1)
    doc2_clauses = sum(1 for c in clauses.values() if c["module_group"] == 2)
    return {
        "total_clauses": len(clauses),
        "module_01_access_clauses": doc1_clauses,
        "module_02_sametype_clauses": doc2_clauses,
        "module_01_tables": f"{tables_doc1}/8",
        "module_02_tables": f"{tables_doc2}/2",
        "indented_sub_bullets_restored": sub_bullets_restored,
        "remaining_pua_bullets": pua_rem,
        "scrambled_diagrams": scrambled_diagram,
        "unformatted_formulas": unformatted_e_formula,
    }


def main() -> None:
    print("[1/5] 正在扫描 259 页 PDF 物理表格坐标并跨页缝合 10 张核心二维大表...")
    tables_by_id, page_bboxes = extract_all_tables_and_bboxes(PDF_PATH)
    print(f"      -> 物理含表页数: {len(page_bboxes)} 页 | 跨页合并后逻辑二维大表: {len(tables_by_id)} 张")

    print("[2/5] 正在按两大独立模块 & 9 大篇章解析全部条款 (含二级缩进子列表还原与表格原位注入)...")
    clauses = parse_all_sections(PDF_PATH, tables_by_id, page_bboxes)
    print(f"      -> 成功提取结构化条款单元: {len(clauses)} 条")

    print("[3/5] 正在生成两大独立还原主文档 (01_准入审查要求 + 02_同一型号与同一型式判定条件)...")
    doc1_path, doc2_path = write_outputs(clauses)
    print(f"      -> 模块一输出: {doc1_path.name}")
    print(f"      -> 模块二输出: {doc2_path.name}")

    print("[4/5] 正在更新 SQLite + FTS5 知识库...")
    cite_count = save_to_sqlite(clauses)
    print(f"      -> 成功建立引用图谱边: {cite_count} 条")

    print("[5/5] 正在执行 PDF->Markdown 转换精度门禁审计...")
    scorecard = audit_gonggao_quality(clauses, doc1_path, doc2_path)
    print(f"  * {scorecard}")
    print("[DONE] 两大独立模块高质量还原编译全部完成！")


if __name__ == "__main__":
    main()
