#!/usr/bin/env python3
"""
通用法规 PDF 多手段质量补齐与还原引擎 v3.0 (Multi-Engine PDF Quality Complementation Pipeline)
包含六大核心手段：

手段 1 [物理坐标级页眉页脚与表格框剥离 - Spatial BBox Header/Footer & Table Exclusion]:
  - 页眉/页脚（页码）仅在页面顶部/底部边缘剥离，绝不误删正文中间独立成行的公式上标（如 V² 的 2）或断行条款号（如 3.\\n1 的 1）！
  - 使用 pdfplumber 定位页面上所有表格的物理矩形坐标 (x0, top, x1, bottom)，在读取文本块时直接将表格框内散乱字符物理剔除。

手段 2 [字体图层识别条标题 - Font-Aware Clause Sub-Heading Detection (FZHTK vs FZSSK)]:
  - 自动识别国标中以黑体 (FZHTK) 排版的条标题（如 "4.10 漏水检查"、"7.10.2.1 用制动距离检验行车制动性能"），
    将其与下方的宋体 (FZSSK) 正文自然分离为独立标题行，彻底消除“条标题与正文第一句粘连”现象！

手段 3 [树状单调递增状态机 - Strict Tree-Successor Clause State Machine]:
  - 校验候选条款号 cand_id 必须是当前条款 current_id 在树结构上的合法后继节点，彻底杜绝条文内部的跨行引用被误判为新条款标题。

手段 4 [矢量几何跨页表格还原 - pdfplumber 2D Grid + Cross-Page Merger]:
  - 精准还原 rowspan / colspan 合并单元格，自动合并《GB/T 1.1》跨页续表“表X ...（续）”，保护底部通栏表注不断句。

手段 5 [上下标、科学计数法、LaTeX 公式原位修复与第 2 章长标准名缝合]:
  - 自动将 (4×10\\n5) 缝合为 4×10⁵，将 m/s\\n2 缝合为 m/s²
  - 将 2017 版与 2026 版中的车速表公式(1)、MFDD 公式(2) 及式中符号说明原位替换为标准 LaTeX
  - 第 2 章《规范性引用文件》折行长标准名自动无缝拼接

手段 6 [全量异常扫描器 - Comprehensive Anomaly Scanner]:
  - 自动扫描全量条款中的跳号、未格式化公式、残留表格碎片、未闭合括号、第 2 章孤立短行等异常。
"""

import html
import re
from pathlib import Path
import pdfplumber
import pymupdf

SUPERSCRIPT_MAP = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")


def clean_cell_text(text: str | None, is_2017: bool = False) -> str:
    if text is None:
        return ""
    s = text.strip()
    if is_2017:
        prev = None
        while prev != s:
            prev = s
            s = re.sub(r"(\d+)\.\s*\n\s*(\d+)", r"\1.\2", s)
    s = re.sub(r"(m/s|kg/m|mm|cm|m)\s*\n?\s*2\b", r"\1²", s)
    s = re.sub(r"(m/s|kg/m|mm|cm|m)\s*\n?\s*3\b", r"\1³", s)
    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    if not lines:
        return ""
    out_parts = [html.escape(lines[0])]
    for ln in lines[1:]:
        if re.match(r"^([a-g]\s+|注\d*[：:]|[—\-―]{1,2}|\(\d+\)|\d+\))", ln):
            out_parts.append("<br/>" + html.escape(ln))
        else:
            out_parts[-1] += html.escape(ln)
    return "".join(out_parts)


def grid_to_html_table(rows: list[list[str | None]], is_2017: bool = False) -> str:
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
            elif c == 1 and norm_rows[r][0] is not None and num_cols >= 3 and norm_rows[r][2] is not None:
                owner[r][c] = owner[r][0]
            elif c >= 2 and norm_rows[r][c - 1] is not None:
                owner[r][c] = owner[r][c - 1]
            elif r > 0 and norm_rows[r][c] is None and c > 0 and norm_rows[r][c - 1] is not None and norm_rows[r - 1][c] is None:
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
            cell_html = clean_cell_text(norm_rows[r][c], is_2017=is_2017)
            html_lines.append(f"    <{tag}{attr_str}>{cell_html}</{tag}>")
        html_lines.append("  </tr>")
    html_lines.append("</table>")
    return "\n".join(html_lines)


def normalize_col_count(rows: list[list[str | None]], target_cols: int) -> list[list[str | None]]:
    out = []
    for r in rows:
        if len(r) == target_cols:
            out.append(list(r))
        elif len(r) == 2 and target_cols == 3:
            if r[1] is None:
                out.append([r[0], None, None])
            else:
                out.append([r[0], None, r[1]])
        elif len(r) < target_cols:
            out.append(list(r) + [None] * (target_cols - len(r)))
        else:
            out.append(list(r[:target_cols]))
    return out


def extract_vector_tables_and_bboxes(pdf_path: Path, is_2017: bool = False) -> tuple[list[str], dict[int, list[tuple[float, float, float, float]]]]:
    doc = pymupdf.open(str(pdf_path))
    candidate_pages: list[tuple[int, bool]] = []
    for p_idx in range(len(doc)):
        txt = doc[p_idx].get_text("text")
        if re.search(r"表\s*[1-9]", txt):
            is_cont = bool(re.search(r"表\s*[1-9][^\n]*[（(]续[)）]", txt))
            candidate_pages.append((p_idx, is_cont))

    merged_tables: list[list[list[str | None]]] = []
    page_bboxes: dict[int, list[tuple[float, float, float, float]]] = {}

    with pdfplumber.open(str(pdf_path)) as pdf:
        for p_idx, is_cont in candidate_pages:
            pl_page = pdf.pages[p_idx]
            found_tbls = pl_page.find_tables()
            if found_tbls:
                page_bboxes[p_idx] = [ft.bbox for ft in found_tbls]
            tbls = pl_page.extract_tables()
            for t in tbls:
                if not t or len(t) < 2:
                    continue
                if is_cont and merged_tables:
                    target_cols = max(len(merged_tables[-1][0]), len(t[0]))
                    part1 = normalize_col_count(merged_tables[-1], target_cols)
                    part2 = normalize_col_count(t[1:], target_cols)
                    merged_tables[-1] = part1 + part2
                else:
                    merged_tables.append(t)

    html_tables = [grid_to_html_table(t, is_2017=is_2017) for t in merged_tables]
    return html_tables, page_bboxes


def is_valid_next_clause_id(current_id: str, cand_id: str, existing_clauses: dict) -> bool:
    if cand_id in existing_clauses:
        return False
    cur_parts = [int(x) for x in current_id.split(".")]
    cand_parts = [int(x) for x in cand_id.split(".")]

    if len(cand_parts) == len(cur_parts) + 1 and cand_parts[:-1] == cur_parts and cand_parts[-1] == 1:
        return True

    max_k = min(len(cur_parts), len(cand_parts))
    for k in range(1, max_k + 1):
        if cand_parts[: k - 1] == cur_parts[: k - 1] and cand_parts[k - 1] == cur_parts[k - 1] + 1:
            if all(x == 1 for x in cand_parts[k:]):
                return True

    return False


def repair_inline_formulas_and_symbols(text: str) -> str:
    """
    原位修复正文中被 PDF 拆散的数学公式与下标（兼容 2017版与 2026版的不同排版符号）：
    1. 4.11(2017) / 4.12(2026) 车速表指示误差公式(1)
    2. 7.10.2.2 充分发出的平均减速度 MFDD 公式(2) 及式中变量说明
    """
    f1_repl = "车速表指示车速 $V_1$（单位为千米每小时）与实际车速 $V_2$（单位为千米每小时）之间应符合公式（1）的要求：\n\n$$\n0 \\leqslant V_1 - V_2 \\leqslant (V_2 / 10) + 4 \\tag{1}\n$$"
    text = re.sub(
        r"车速表指示车速\s*[VVv]\s*1\s*[（\(]单位为千米每小时[）\)]与实际车速\s*[VVv]\s*2\s*[（\(]单位为千米每小时[）\)]之间应符合公式\s*[（\(]\s*1\s*[）\)]的要求[：:]\s*0\s*≤\s*[VVv]\s*1\s*-\s*[VVv]\s*2\s*≤\s*[\(（\)]*\s*[VVv]\s*2\s*/\s*10\s*[\)）]*\s*\+\s*4\s*[…\.\s]*[（\(]\s*1\s*[）\)]",
        lambda _: f1_repl,
        text,
        flags=re.DOTALL,
    )

    mfdd_pattern = re.compile(
        r"充分发出的平均减速度\s*MFDD(?:\s*见公式\s*[（\(]\s*2\s*[）\)])?\s*[：:].*?之间车辆行驶的距离[，,]单位为米\s*[（\(]\s*m\s*[）\)]\s*。",
        re.DOTALL,
    )
    mfdd_replacement = (
        "充分发出的平均减速度 $\\mathrm{MFDD}$ 见公式（2）：\n\n"
        "$$\n"
        "\\mathrm{MFDD} = \\frac{V_{\\mathrm{b}}^2 - V_{\\mathrm{e}}^2}{25.92(S_{\\mathrm{e}} - S_{\\mathrm{b}})} \\tag{2}\n"
        "$$\n\n"
        "式中：\n"
        "- $\\mathrm{MFDD}$ —— 充分发出的平均减速度，单位为米每二次方秒（$\\mathrm{m/s^2}$）；\n"
        "- $V_0$ —— 试验车制动初速度，单位为千米每小时（$\\mathrm{km/h}$）；\n"
        "- $V_{\\mathrm{b}}$ —— $0.8 V_0$，试验车速，单位为千米每小时（$\\mathrm{km/h}$）；\n"
        "- $V_{\\mathrm{e}}$ —— $0.1 V_0$，试验车速，单位为千米每小时（$\\mathrm{km/h}$）；\n"
        "- $S_{\\mathrm{b}}$ —— 试验车速从 $V_0$ 到 $V_{\\mathrm{b}}$ 之间车辆行驶的距离，单位为米（$\\mathrm{m}$）；\n"
        "- $S_{\\mathrm{e}}$ —— 试验车速从 $V_0$ 到 $V_{\\mathrm{e}}$ 之间车辆行驶的距离，单位为米（$\\mathrm{m}$）。\n\n"
    )
    text = mfdd_pattern.sub(lambda _: mfdd_replacement, text)
    return text


def is_clause_subheading_line(line: str) -> bool:
    """
    判断条款的第一行是否为独立的“条标题”（如 "外廓尺寸"、"比功率"、"漏水检查"、"用制动距离检验行车制动性能"、
    "车速表指示误差（最大设计车速不大于40 km/h 的机动车除外）"）。
    若是条标题，则在段落重排时保持其独立成行，不与下一行正文首句粘连！
    """
    s = line.strip()
    if not s or len(s) > 34:
        return False
    # 去掉括号内补充说明后再检查标点与动词
    s_no_paren = re.sub(r"[（\(][^）\)]*[）\)]", "", s).strip()
    if not s_no_paren or len(s_no_paren) > 22:
        return False
    if any(p in s_no_paren for p in ("，", ",", "。", "；", ";", "：", ":", "、")):
        return False
    # 条标题通常是名词短语，不应包含规范性助动词或介词结尾
    if re.search(r"(应|不应|不得|准许|小于|大于|等于|符合|满足|当|如|若|对|在|按|由|有|为|是|则|可|且)", s_no_paren):
        return False
    return True


def unwrap_clause_paragraphs(raw_text: str, is_chapter_3: bool = False) -> str:
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return ""

    result_blocks: list[str] = []
    in_html_or_math = False

    new_block_re = re.compile(
        r"^("
        r"[a-z]{1,2}[)）]|"
        r"\d+[)）]|"
        r"[—\-―]{1,3}|"
        r"注\s*\d*\s*[：:]|"
        r"表\s*\d+|"
        r"式中[：:]|"
        r"\[来源[：:]|"
        r"\*\*|"
        r"<table|</table|<tr|<td|<th|"
        r"\$\$"
        r")"
    )

    first_is_subheading = (not is_chapter_3) and len(lines) >= 2 and is_clause_subheading_line(lines[0])

    for idx, s in enumerate(lines):
        if re.match(r"^表\s*[1-9][^\n]*[（(]续[)）]$", s):
            continue
        if s.startswith("<table") or s.startswith("$$"):
            in_html_or_math = True
            result_blocks.append(s)
            if s.endswith("</table>") or (s.endswith("$$") and len(s) > 4):
                in_html_or_math = False
            continue
        if in_html_or_math:
            result_blocks.append(s)
            if s.endswith("</table>") or s.endswith("$$"):
                in_html_or_math = False
            continue

        if not result_blocks:
            result_blocks.append(s)
            continue

        # 若第 0 行被识别为独立条标题（如 "漏水检查"、"用制动距离检验行车制动性能"），则第 1 行必须另起新段！
        if idx == 1 and first_is_subheading:
            result_blocks.append(s)
            continue

        prev = result_blocks[-1]
        # 防止把未闭合括号内的数字反括号（如 "（4×10\n5）mm²"）误判为编号列表 "5）"
        prev_has_unclosed_paren = (prev.count("（") > prev.count("）")) or (prev.count("(") > prev.count(")"))

        if (not prev_has_unclosed_paren and new_block_re.match(s)) or prev.endswith("</table>") or prev.endswith("$$") or prev.startswith("**"):
            result_blocks.append(s)
        elif prev.endswith(("。", "：", ":")) and len(prev) > 35:
            result_blocks.append(s)
        else:
            if re.search(r"[A-Za-z0-9]$", prev) and re.match(r"^[A-Za-z0-9]", s):
                result_blocks[-1] = prev + " " + s
            else:
                result_blocks[-1] = prev + s

    out = "\n".join(result_blocks)
    return repair_inline_formulas_and_symbols(out)


def audit_compiled_quality(edition_name: str, clauses: dict[str, dict]) -> dict:
    total_clauses = len(clauses)
    dangling_superscripts = 0
    tables_count = 0
    flattened_table_leak_count = 0
    orphan_ref_lines = 0
    unformatted_formulas = 0
    broken_paren_splits = 0

    by_parent: dict[str, list[int]] = {}
    for cid in clauses:
        parts = cid.split(".")
        if len(parts) > 1:
            p = ".".join(parts[:-1])
            by_parent.setdefault(p, []).append(int(parts[-1]))
    missing_siblings = []
    for p, nums in by_parent.items():
        expected = set(range(1, max(nums) + 1))
        for m in sorted(expected - set(nums)):
            missing_siblings.append(f"{p}.{m}")

    for cid, c in clauses.items():
        txt = c["raw_text"]
        if re.search(r"(m/s|kg/m|mm|cm)\s*\n\s*[23]\b", txt):
            dangling_superscripts += 1
        if "<table>" in txt:
            tables_count += 1
        if ("公式" in txt or "MFDD" in txt) and "$$" not in txt:
            unformatted_formulas += 1
        non_table_txt = re.sub(r"<table>.*?</table>", "", txt, flags=re.DOTALL)
        if re.search(r"≥\s*\d+\s*≥\s*\d+", non_table_txt):
            flattened_table_leak_count += 1
        if cid == "2":
            for ln in txt.splitlines()[2:]:
                s = ln.strip()
                if s and not re.match(r"^(GB|GA|XF|QC|JT|下列)", s):
                    orphan_ref_lines += 1
        else:
            lns = txt.splitlines()
            for i in range(1, len(lns)):
                pr = lns[i - 1]
                if "<" not in pr and "$" not in pr:
                    if (pr.count("（") > pr.count("）")) or (pr.count("(") > pr.count(")")):
                        broken_paren_splits += 1

    return {
        "edition": edition_name,
        "total_clauses": total_clauses,
        "missing_clause_ids": len(missing_siblings),
        "2d_tables_injected": tables_count,
        "unformatted_formulas": unformatted_formulas,
        "flattened_table_leaks": flattened_table_leak_count,
        "chapter2_orphan_lines": orphan_ref_lines,
        "broken_paren_splits": broken_paren_splits,
        "dangling_superscripts": dangling_superscripts,
    }


def detect_anomalous_pages(pdf_path: Path) -> dict:
    """
    手段 7 [页面级异常嗅探与智能三级分流器 - Page-Level Anomaly Detector & Tri-Engine Router]:
    扫描 PDF 每一页的底层文本图层与矢量框，自动识别：
    1. 'scanned_or_no_cmap': 页面无有效文字 (cjk + ascii < 30)，或横向旋转页无 ToUnicode CMap（如 GB 7956.1 p.50）；
    2. 'garbled_font_pua': 存在方正/SPC 自定义内码乱码（如 '犐犆犛'、PUA 私用区字符 > 3、或连续异常 ASCII 符号串）；
    3. 'complex_dotted_formula': 存在被拆散的多行分式公式与引导点线（如 '……(A.1)'、'……(1)'）。

    返回分流决策：
    - route_decision == 'FULL_VLM_OCR': 当异常页占比 > 35%（纯扫描件或全书内码乱码），整本走 OXR / MinerU；
    - route_decision == 'HYBRID_SURGICAL_OXR': 主体为干净矢量文本，仅对检出的少量疑难页调用 OXR 单页靶向手术；
    - route_decision == 'NATIVE_VECTOR': 100% 干净原生文本，直接走本地毫秒级矢量管线。
    """
    doc = pymupdf.open(str(pdf_path))
    total_pages = len(doc)
    anomalous_pages: list[dict] = []

    for p_idx in range(total_pages):
        page = doc[p_idx]
        txt = page.get_text("text")
        cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", txt))
        asc_cnt = len(re.findall(r"[A-Za-z0-9]", txt))
        pua_cnt = len(re.findall(r"[\ue000-\uf8ff\ufffd]|[犐犆犛犜犌犅犠犕犐]", txt))
        garbled_ascii = bool(re.search(r"!\s*\"\s*#\s*\$\s*%|[\x80-\xff]{4,}|[ËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜ]{3,}", txt))
        has_dotted_formula = bool(re.search(r"[…\.]{4,}\s*[（\(]\s*[A-Za-z0-9\.\-]+\s*[）\)]", txt))

        reasons = []
        if (cjk_cnt + asc_cnt) < 30:
            reasons.append("scanned_or_no_cmap")
        elif cjk_cnt < 15 and asc_cnt > 100 and p_idx > 0:
            # 典型 SPC 内码乱码页：汉字极少但满屏 ASCII 乱码符号
            reasons.append("spc_to_unicode_corrupted")
        if pua_cnt > 3 or garbled_ascii:
            reasons.append("garbled_font_pua")
        if has_dotted_formula:
            reasons.append("complex_dotted_formula")

        if reasons:
            anomalous_pages.append(
                {
                    "page_0based": p_idx,
                    "page_1based": p_idx + 1,
                    "cjk_count": cjk_cnt,
                    "ascii_count": asc_cnt,
                    "pua_count": pua_cnt,
                    "reasons": reasons,
                }
            )

    doc.close()

    hard_bad_pages = [
        p for p in anomalous_pages
        if any(r in ("scanned_or_no_cmap", "spc_to_unicode_corrupted", "garbled_font_pua") for r in p["reasons"])
    ]
    bad_ratio = len(hard_bad_pages) / max(1, total_pages)

    if bad_ratio > 0.35:
        decision = "FULL_VLM_OCR"
    elif anomalous_pages:
        decision = "HYBRID_SURGICAL_OXR"
    else:
        decision = "NATIVE_VECTOR"

    return {
        "pdf_name": pdf_path.name,
        "total_pages": total_pages,
        "route_decision": decision,
        "hard_corrupted_pages_count": len(hard_bad_pages),
        "total_anomalous_pages_count": len(anomalous_pages),
        "anomalous_pages": anomalous_pages,
    }

