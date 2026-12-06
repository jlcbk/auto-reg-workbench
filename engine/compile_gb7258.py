#!/usr/bin/env python3
"""
GB 7258-2017 vs GB 7258-2026 双引擎融合编译器 (PyMuPDF 字符保真 + MinerU 视觉表格/公式增强)
核心机制：
1. 使用 PyMuPDF + 章节锚定状态机提取 100% 零丢字的条文、编号、中英文标准号与标点（解决 2017版方正书版 PDF 在纯视觉/版面解析下丢失英文数字图层的缺陷）。
2. 自动缝合上下标断行（如 m/s\\n2 -> m/s², kg/m\\n2 -> kg/m²）。
3. 自动融合 MinerU 在线解析缓存 (_mineru_cache/) 中的 7 张复杂跨页/合并单元格二维 HTML <table>（表1~表7）与 LaTeX 数学公式，替换纯文本流中被拍扁的一维表格。
"""

import json
import re
import sqlite3
from pathlib import Path
import pymupdf

from pdf_quality_pipeline import (
    audit_compiled_quality,
    extract_vector_tables_and_bboxes,
    is_clause_subheading_line,
    is_valid_next_clause_id,
    unwrap_clause_paragraphs,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INBOX_DIR = PROJECT_ROOT / "inbox" / "GB_7258"
MINERU_CACHE_DIR = PROJECT_ROOT / "knowledge_base" / "_mineru_cache"
KB_GB7258_DIR = PROJECT_ROOT / "knowledge_base" / "regulations" / "CN" / "GB" / "GB_7258"
DB_PATH = PROJECT_ROOT / "knowledge_base" / "homologation.db"

CHAPTER_TITLES = {
    "1": "1 范围",
    "2": "2 规范性引用文件",
    "3": "3 术语和定义",
    "4": "4 整车",
    "5": "5 发动机和驱动电机",
    "6": "6 转向系",
    "7": "7 制动系",
    "8": "8 照明、信号装置和其他电气设备",
    "9": "9 行驶系",
    "10": "10 传动系",
    "11": "11 车身",
    "12": "12 安全防护装置",
    "13": "13 消防车、救护车、工程救险车和警车的附加要求",
    "14": "14 残疾人专用汽车的附加要求",
    "15": "15 标准的实施",
}

CHAPTER_SYSTEM_MAP = {
    "1": ["general_id_dimensions"],
    "2": ["general_id_dimensions"],
    "3": ["general_id_dimensions"],
    "4": ["general_id_dimensions", "adas_icv_edr"],
    "5": ["nev_electric_safety"],
    "6": ["steering_system"],
    "7": ["braking_system"],
    "8": ["lighting_signaling", "adas_icv_edr"],
    "9": ["braking_system"],
    "10": ["nev_electric_safety"],
    "11": ["body_restraint_egress", "driver_visibility"],
    "12": ["body_restraint_egress", "nev_electric_safety"],
    "13": ["lighting_signaling"],
    "14": ["body_restraint_egress"],
    "15": ["general_id_dimensions"],
}

# 表1 ~ 表7 标题映射（按表格序号 1~7 动态原位注入到出现“表X”标题行的条款中）
TABLE_TITLES = {
    1: "表 1 各类机动车产品标牌应补充标明的项目",
    2: "表 2 摩托车、拖拉机运输机组外廓尺寸限值（单位：m）",
    3: "表 3 制动距离和制动稳定性要求",
    4: "表 4 制动减速度和制动稳定性要求",
    5: "表 5 台试检验制动力要求",
    6: "表 6 台试检验制动力平衡要求",
    7: "表 7 前照灯远光光束发光强度最小值要求（单位：cd）",
}


def clean_pdf_text(txt: str, is_2017: bool = False) -> str:
    # 1. 在剥离页码之前，优先缝合 2017版方正书版被拆成多行的条款号（如 3.\n1 -> 3.1, 3.\n2.\n1 -> 3.2.1）
    #    防止条款号末尾独立成行的数字 "1"、"2" 被误判为页码删除！
    out = txt
    if is_2017:
        prev = None
        while prev != out:
            prev = out
            out = re.sub(r"(\d+)\.\s*\n\s*(\d+)", r"\1.\2", out)

    # 2. 缝合科学计数法上标（如 4×10\n5 -> 4×10⁵）与单位平方/立方上标（如 m/s\n2 -> m/s²）
    sup_map = {"2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶"}
    out = re.sub(
        r"(\d+\s*×\s*10)\s*\n\s*([2-6])\b",
        lambda m: m.group(1).replace(" ", "") + sup_map[m.group(2)],
        out,
    )
    out = re.sub(r"(m/s|kg/m|mm|cm|m)\s*\n\s*2\b", r"\1²", out)
    out = re.sub(r"(m/s|kg/m|mm|cm|m)2\b", r"\1²", out)

    # 3. 剥离页眉（GB 7258—2017/2026）与位于页面首尾边缘的页码行
    lines = [ln for ln in out.splitlines() if ln.strip()]
    cleaned_lines = []
    total_ln = len(lines)
    for idx, line in enumerate(lines):
        s = line.strip()
        if re.match(r"^GB\s*7258[—\-]20(17|26)$", s):
            continue
        if re.match(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ]+$", s):
            continue
        # 仅当纯数字行位于页面顶部前 3 行或底部最后 3 行时才作为页码剔除，保护正文中间的公式上下标！
        if re.match(r"^\d{1,2}$", s) and (idx <= 2 or idx >= total_ln - 3):
            continue
        cleaned_lines.append(line)
    out = "\n".join(cleaned_lines)
    out = out.replace("\u3000", " ")
    return out


def load_hybrid_tables_and_bboxes(pdf_path: Path, edition_year: str, is_2017: bool) -> tuple[dict[int, str], dict[int, list[tuple[float, float, float, float]]]]:
    """
    提取：
    1. 表 1 ~ 表 7 的完整二维 HTML <table> 字典 {1: html_1, ..., 7: html_7}
    2. 页面上所有表格的物理矩形坐标 page_bboxes，用于在读取页面文本块时直接物理剔除表格内部碎片文字！
    """
    vec_tables, page_bboxes = extract_vector_tables_and_bboxes(pdf_path, is_2017=is_2017)
    md_path = MINERU_CACHE_DIR / f"GB+7258-{edition_year}" / "full.md"
    mineru_tables = []
    if md_path.exists():
        md_text = md_path.read_text(encoding="utf-8")
        mineru_tables = re.findall(r"<table>.*?</table>", md_text, re.DOTALL)

    source_tables = vec_tables if len(vec_tables) == 7 else mineru_tables
    engine_tag = "矢量网格+跨页续表无损还原" if len(vec_tables) == 7 else "MinerU 视觉二维还原"

    tables_by_num: dict[int, str] = {}
    for idx, html_table in enumerate(source_tables, start=1):
        if idx in TABLE_TITLES:
            title = TABLE_TITLES[idx]
            tables_by_num[idx] = f"**{title}（{engine_tag}）**\n\n{html_table}"

    return tables_by_num, page_bboxes


def infer_modality(text: str, chapter: str) -> str:
    if chapter == "3":
        return "definition"
    if "不应" in text or "不得" in text or "严禁" in text or "禁止" in text:
        return "prohibition"
    if "应" in text or "必须" in text:
        return "must_shall"
    if "宜" in text:
        return "should"
    if "可" in text:
        return "may"
    return "informative"


def infer_vehicles(text: str) -> list[str]:
    mapping = [
        ("乘用车", "M1/乘用车"),
        ("旅居车", "旅居车"),
        ("客车", "M2_M3/客车"),
        ("校车", "校车"),
        ("货车", "N/货车"),
        ("危险货物运输", "危险货物运输车"),
        ("专项作业车", "专项作业车"),
        ("半挂牵引车", "半挂牵引车"),
        ("挂车", "O/挂车"),
        ("摩托车", "L/摩托车"),
        ("三轮汽车", "三轮汽车"),
        ("拖拉机运输机组", "拖拉机运输机组"),
    ]
    found = [label for kw, label in mapping if kw in text]
    return found if found else ["ALL/通用机动车"]


def infer_powertrains(text: str) -> list[str]:
    mapping = [
        ("纯电动", "BEV"),
        ("插电式混合动力", "PHEV"),
        ("燃料电池", "FCV"),
        ("电动汽车", "EV"),
        ("混合动力", "HEV"),
        ("气体燃料", "GAS"),
        ("发动机", "ICE"),
    ]
    found = [label for kw, label in mapping if kw in text]
    return found if found else ["ALL"]


def extract_citations(text: str) -> list[dict]:
    citations = []
    ext_pattern = re.compile(r"((?:GB/T|GB|GA|XF|QC/T|JT/T)\s*\d+(?:\.\d+)?(?:[—\-]\d{4})?)")
    seen = set()
    for m in ext_pattern.finditer(text):
        code = re.sub(r"\s+", " ", m.group(1).strip())
        if "7258" in code:
            continue
        if code not in seen:
            seen.add(code)
            citations.append({
                "target_family_code": code.split("—")[0].split("-")[0].strip(),
                "target_clause_id": code,
                "relation_type": "cites_standard",
            })
    int_pattern = re.compile(r"(?:符合|见|按|满足|除)\s*(\d{1,2}(?:\.\d+){1,4})")
    for m in int_pattern.finditer(text):
        cid = m.group(1)
        if cid not in seen:
            seen.add(cid)
            citations.append({
                "target_family_code": "GB 7258",
                "target_clause_id": cid,
                "relation_type": "cites_internal_clause",
            })
    return citations


def parse_edition_clauses(
    pdf_path: Path,
    start_page_1idx: int,
    end_page_1idx: int,
    is_2017: bool,
    tables_by_num: dict[int, str],
    page_bboxes: dict[int, list[tuple[float, float, float, float]]],
) -> dict[str, dict]:
    doc = pymupdf.open(str(pdf_path))
    full_lines = []
    for p in range(start_page_1idx - 1, min(end_page_1idx, len(doc))):
        tb_list = page_bboxes.get(p, [])
        if tb_list:
            # 物理坐标级剔除：直接过滤掉落在表格矩形框 (tb_list) 内部的文本块，彻底杜绝拍扁表格乱码混入正文！
            kept_blocks = []
            for b in doc[p].get_text("blocks"):
                x0, y0, x1, y1, btxt, bno, btype = b
                if btype != 0:
                    continue
                # 若文本块垂直中心落在任一表格 bbox 内部，则剔除
                y_mid = (y0 + y1) / 2.0
                in_tbl = any((tb[1] - 2.0) <= y_mid <= (tb[3] + 2.0) for tb in tb_list)
                if not in_tbl:
                    kept_blocks.append(btxt)
            raw = "\n".join(kept_blocks)
        else:
            raw = doc[p].get_text("text")

        cleaned = clean_pdf_text(raw, is_2017=is_2017)
        full_lines.extend(cleaned.splitlines())

    chapter_re = re.compile(
        r"^(1[0-5]|[1-9])\s+(范围|规范性引用文件|术语和定义|整车|发动机和驱动电机|转向系|制动系|照明、信号装置和其他电气设备|行驶系|传动系|车身|安全防护装置|消防车、救护车、工程救险车和警车的附加要求|残疾人专用汽车的附加要求|标准的实施)\s*$"
    )
    clause_re = re.compile(r"^(\d{1,2}(?:\.\d+){1,5})(?:\s+(.*))?$")

    clauses: dict[str, dict] = {}
    current_chapter = "1"
    current_id = "1"
    current_lines: list[str] = []
    injected_tables: set[int] = set()

    def flush_current():
        nonlocal current_id, current_lines
        if not current_id:
            return
        body = "\n".join(current_lines).strip()
        if not body and current_id in CHAPTER_TITLES:
            body = CHAPTER_TITLES[current_id]

        ch = current_id.split(".")[0]
        has_2d_table = False

        if ch == "2":
            # 第 2 章《规范性引用文件》：自动将折行的长标准名称（如 "使用磨损极限"）无缝拼接到上一条标准末尾
            stitched_ch2: list[str] = []
            for ln in body.splitlines():
                s = ln.strip()
                if not s:
                    continue
                if re.match(r"^(2\s+规范性引用文件|下列文件)", s):
                    stitched_ch2.append(s)
                elif re.match(r"^(GB|GA|XF|QC|JT|ISO|IEC)\b", s):
                    stitched_ch2.append(s)
                elif stitched_ch2:
                    stitched_ch2[-1] += s
                else:
                    stitched_ch2.append(s)
            body = "\n".join(stitched_ch2)
        else:
            # 检测本条款内是否包含表标题 "表1 ~ 表7"（非续表）或明确引用 "符合表X的规定"，原位注入对应的二维 HTML 表格
            for t_num, t_html in tables_by_num.items():
                if t_num in injected_tables:
                    continue
                # 优先匹配独立表标题行 "表X ..."
                tbl_heading_re = re.compile(rf"(?:^|\n)表\s*{t_num}\s+[^\n（(]+(?:[（(]?!续[)）][^\n]*)?(?=\n|$)")
                if tbl_heading_re.search(body):
                    body = tbl_heading_re.sub(f"\n\n{t_html}\n\n", body, count=1)
                    injected_tables.add(t_num)
                    has_2d_table = True
                elif re.search(rf"(?:符合|见|达到)\s*表\s*{t_num}\s*的?(?:规定|要求)", body):
                    body += f"\n\n{t_html}"
                    injected_tables.add(t_num)
                    has_2d_table = True

            body = unwrap_clause_paragraphs(body, is_chapter_3=(ch == "3"))

        parts = current_id.split(".")
        parent_id = ".".join(parts[:-1]) if len(parts) > 1 else None
        chapter_path = [CHAPTER_TITLES.get(ch, ch)]
        if len(parts) >= 2:
            sec_id = f"{parts[0]}.{parts[1]}"
            if sec_id in clauses:
                sec_first_line = clauses[sec_id]["raw_text"].splitlines()[0][:40]
                chapter_path.append(f"{sec_id} {sec_first_line}")

        clauses[current_id] = {
            "clause_id": current_id,
            "chapter": ch,
            "parent_clause_id": parent_id,
            "chapter_path": chapter_path,
            "raw_text": body,
            "has_2d_table": has_2d_table or ("<table>" in body),
            "normative_modality": infer_modality(body, ch),
            "applicable_vehicles": infer_vehicles(body),
            "applicable_powertrains": infer_powertrains(body),
            "system_tags": CHAPTER_SYSTEM_MAP.get(ch, ["general_id_dimensions"]),
            "citations": extract_citations(body),
            "transition_note": None,
        }

    for line in full_lines:
        s = line.strip()
        if not s:
            continue
        m_ch = chapter_re.match(s)
        if m_ch:
            flush_current()
            current_chapter = m_ch.group(1)
            current_id = current_chapter
            current_lines = [s]
            continue

        m_cl = clause_re.match(s)
        if m_cl:
            cand_id = m_cl.group(1)
            rest = (m_cl.group(2) or "").strip()
            cand_ch = cand_id.split(".")[0]
            if cand_ch == current_chapter:
                # 1. 排除物理单位紧跟的情况
                # 2. 排除行首交叉引用（如 "7.10.2.1 或 7.10.2.2，即为合格"、"4.1.3 和 4.1.8"）
                # 3. 严格树状单调递增校验：cand_id 必须是 current_id 在条款树上的合法下一节点！
                if (
                    not re.match(r"^(km/h|m/s|mm|cm|m|kg|t|s|min|h|kPa|MPa|N|kW|V|A|°|%)\b", rest)
                    and not re.match(r"^(或|和|及|与|、|～|~|的|规定|要求)", rest)
                    and is_valid_next_clause_id(current_id, cand_id, clauses)
                ):
                    flush_current()
                    current_id = cand_id
                    current_lines = [rest] if rest else []
                    continue

        current_lines.append(s)

    flush_current()
    return clauses


def parse_2026_transition_rules(clauses_2026: dict[str, dict]) -> dict[str, str]:
    transition_map: dict[str, str] = {}
    stages = [
        ("15.1", "自实施之日起第13个月（2028-07-01）对新生产车实施"),
        ("15.2", "自实施之日起第25个月（2029-07-01）对新生产车实施"),
        ("15.3", "自实施之日起第37个月（2030-07-01）对新生产车实施"),
    ]
    item_re = re.compile(r"[a-z][)）]\s*(\d{1,2}(?:\.\d+){1,4})\s*([^；。]+[；。]?)")
    for sec_id, label in stages:
        if sec_id not in clauses_2026:
            continue
        txt = clauses_2026[sec_id]["raw_text"]
        flat = re.sub(r"\n+", " ", txt)
        for m in item_re.finditer(flat):
            target_cid = m.group(1)
            desc = m.group(2).strip()
            note = f"【过渡期 {sec_id}】{label}（范围：{target_cid} {desc}）"
            if target_cid in transition_map:
                transition_map[target_cid] += "；" + note
            else:
                transition_map[target_cid] = note

    for cid, note in transition_map.items():
        if cid in clauses_2026:
            clauses_2026[cid]["transition_note"] = note
    return transition_map


def parse_2026_foreword_diffs(pdf_2026_path: Path, clauses_2017: dict[str, dict], clauses_2026: dict[str, dict]) -> list[dict]:
    doc = pymupdf.open(str(pdf_2026_path))
    foreword_lines = []
    for p in range(4, 8):
        raw = doc[p].get_text("text")
        cleaned = clean_pdf_text(raw, is_2017=False)
        foreword_lines.extend(cleaned.splitlines())

    foreword_text = "\n".join(foreword_lines)
    start_idx = foreword_text.find("a）")
    end_idx = foreword_text.find("请注意本文件的某些内容可能涉及专利")
    if start_idx != -1 and end_idx != -1:
        foreword_text = foreword_text[start_idx:end_idx]

    item_pattern = re.compile(r"(?:^|\n)([a-z]{1,2})）\s*(.*?)(?=(?:\n[a-z]{1,2}）)|\Z)", re.DOTALL)
    diffs = []
    for m in item_pattern.finditer(foreword_text):
        code = m.group(1)
        raw_desc = re.sub(r"\s*\n\s*", "", m.group(2).strip())

        if raw_desc.startswith("增加了"):
            change_type = "added"
        elif raw_desc.startswith("删除了"):
            change_type = "deleted"
        else:
            change_type = "modified"

        paren_match = re.search(r"（见(.*?)）", raw_desc)
        target_cids = []
        base_cids = []
        if paren_match:
            ref_str = paren_match.group(1)
            if "2017" in ref_str:
                parts = re.split(r"2017\s*年版的", ref_str)
                left = parts[0]
                right = parts[1] if len(parts) > 1 else ""
                target_cids = re.findall(r"\d{1,2}(?:\.\d+){1,4}", left)
                base_cids = re.findall(r"\d{1,2}(?:\.\d+){1,4}", right)
                # 特殊处理像 "见表 2，2017 年版的表 2"
                if "表2" in left or "表 2" in left:
                    target_cids.append("4.2")
                if "表2" in right or "表 2" in right:
                    base_cids.append("4.2")
            else:
                target_cids = re.findall(r"\d{1,2}(?:\.\d+){1,4}", ref_str)

        target_texts = []
        transition_notes = []
        for tcid in target_cids:
            if tcid in clauses_2026:
                target_texts.append(f"[{tcid}] {clauses_2026[tcid]['raw_text']}")
                if clauses_2026[tcid].get("transition_note"):
                    transition_notes.append(clauses_2026[tcid]["transition_note"])

        base_texts = []
        for bcid in base_cids:
            if bcid in clauses_2017:
                base_texts.append(f"[{bcid}] {clauses_2017[bcid]['raw_text']}")

        primary_cid = target_cids[0] if target_cids else (base_cids[0] if base_cids else "")
        ch = primary_cid.split(".")[0] if primary_cid else "0"

        diffs.append({
            "diff_uid": f"GB7258::2017_vs_2026::{code}",
            "item_code": code,
            "chapter": ch,
            "change_type": change_type,
            "diff_summary": raw_desc,
            "target_clause_ids": target_cids,
            "base_clause_ids": base_cids,
            "target_raw_text": "\n\n".join(target_texts),
            "base_raw_text": "\n\n".join(base_texts),
            "transition_note": " | ".join(dict.fromkeys(transition_notes)),
        })

    return diffs


def format_clause_body_for_reading(cid: str, raw_text: str, is_chapter_root: bool = False) -> str:
    """
    将条款正文格式化为最接近人眼阅读习惯的纯净 Markdown：
    - 去除代码块包裹，直接以自然段落呈现
    - 若是小节标题（如 4.1 整车标志），渲染为 ### 4.1 整车标志
    - 普通条文首段加粗条款号：**4.1.1** 机动车在...
    - 列表项 a) / b) / —— 与 注： 自动空行或缩进排版
    """
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return f"**{cid}**"

    if is_chapter_root:
        # 如 "1 范围" 顶层章下直接跟正文（第1、2章）
        first = lines[0]
        if re.match(r"^(1[0-5]|[1-9])\s+", first):
            lines = lines[1:]
        if not lines:
            return ""
        if cid == "2":
            # 第2章规范性引用文件：导语 + 标准列表
            out = []
            for ln in lines:
                if re.match(r"^(GB|GA|XF|QC|JT)", ln):
                    out.append(f"- {ln}")
                else:
                    out.append(ln)
            return "\n\n".join(out)
        return "\n\n".join(lines)

    # 判断是否为纯小节标题（如 4.1 整车标志：仅1行且长度<=25且无句号）
    if len(lines) == 1 and len(lines[0]) <= 25 and not lines[0].endswith(("。", "；", "：", ":")):
        return f"### {cid} {lines[0]}"

    out_blocks: list[str] = []
    in_table_or_math = False
    first_line = lines[0]

    # 第3章术语和定义特殊美化：分离中英文术语头与中文定义正文
    if cid.startswith("3.") and cid != "3":
        m_term = re.match(r"^([\u4e00-\u9fa5（）、/\s]+?[A-Za-z][A-Za-z0-9\s\-‐⁃/(),]+?[a-z\)])\s*([\u4e00-\u9fa5].*)$", first_line)
        if m_term:
            term_head = m_term.group(1).strip()
            defn_body = m_term.group(2).strip()
            out_blocks.append(f"#### {cid} {term_head}\n\n{defn_body}")
            start_idx = 1
        else:
            out_blocks.append(f"**{cid}** {first_line}")
            start_idx = 1
    elif len(lines) >= 2 and is_clause_subheading_line(first_line):
        # 含独立条标题的条款（如 "4.10 漏水检查"、"7.10.2.1 用制动距离检验行车制动性能"）
        heading_hashes = "###" if len(cid.split(".")) <= 2 else "####"
        out_blocks.append(f"{heading_hashes} {cid} {first_line}")
        start_idx = 1
    else:
        out_blocks.append(f"**{cid}** {first_line}")
        start_idx = 1

    for ln in lines[start_idx:]:
        if ln.startswith("<table") or ln.startswith("$$"):
            in_table_or_math = True
            out_blocks.append("\n" + ln)
            if ln.endswith("</table>") or (ln.endswith("$$") and len(ln) > 4):
                in_table_or_math = False
            continue
        if in_table_or_math:
            out_blocks[-1] += "\n" + ln
            if ln.endswith("</table>") or ln.endswith("$$"):
                in_table_or_math = False
            continue

        if re.match(r"^[a-z]{1,2}[)）]", ln):
            out_blocks.append(f"- **{ln[:2]}** {ln[2:].strip()}")
        elif re.match(r"^[—\-―]{1,3}", ln):
            cleaned_item = re.sub(r"^[—\-―]{1,3}\s*", "", ln)
            out_blocks.append(f"- {cleaned_item}")
        elif re.match(r"^注\s*\d*\s*[：:]", ln):
            out_blocks.append(f"\n> {ln}")
        elif ln.startswith("**"):
            out_blocks.append(f"\n{ln}")
        else:
            out_blocks.append(f"\n{ln}")

    return "\n".join(out_blocks)


def extract_front_matter(pdf_path: Path, start_body_page_1idx: int, is_2017: bool) -> tuple[str, str]:
    """提取标准前言与引言全文，并进行自然段落重排"""
    doc = pymupdf.open(str(pdf_path))
    all_lines = []
    for p in range(2, start_body_page_1idx - 1):
        raw = doc[p].get_text("text")
        cleaned = clean_pdf_text(raw, is_2017=is_2017)
        for ln in cleaned.splitlines():
            s = ln.strip()
            if s in ("前  言", "前 言", "前言", "引  言", "引 言", "引言", "目  次", "目 次", "目次"):
                all_lines.append(f"## {s.replace(' ', '')}")
            else:
                all_lines.append(ln)
    joined = "\n".join(all_lines)
    # 截取从 "## 前言" 开始的部分
    idx_pre = joined.find("## 前言")
    if idx_pre != -1:
        joined = joined[idx_pre:]
    parts = joined.split("## 引言", 1)
    foreword = unwrap_clause_paragraphs(parts[0].replace("## 前言", "").strip())
    intro = unwrap_clause_paragraphs(parts[1].strip()) if len(parts) > 1 else ""
    return foreword, intro


def write_clean_fulltext_markdown(
    edition_code: str,
    pdf_path: Path,
    start_body_page_1idx: int,
    is_2017: bool,
    clauses: dict[str, dict],
    out_path: Path,
) -> None:
    """
    生成整本标准的纯净、完整还原版 Markdown 全文文件（无代码块包裹、接近人眼阅读排版）。
    """
    foreword, intro = extract_front_matter(pdf_path, start_body_page_1idx, is_2017=is_2017)
    pub_info = (
        "**2026-08-27 发布 | 2027-07-01 实施**（代替 GB 7258—2017）"
        if edition_code == "2026"
        else "**2017-09-29 发布 | 2018-01-01 实施**（代替 GB 7258—2012）"
    )

    lines = [
        f"# 中华人民共和国国家标准 GB 7258—{edition_code}",
        "## 机动车运行安全技术条件",
        "*Technical specifications for safety of power-driven vehicles operating on roads*",
        "",
        f"> {pub_info}",
        "",
        "---",
        "",
        "## 前言",
        "",
    ]
    for ln in foreword.splitlines():
        s = ln.strip()
        if re.match(r"^([a-z]{1,2}[)）]|[—\-―]{1,3})", s):
            lines.append(f"- {s}")
        else:
            lines.append(s)
            lines.append("")

    if intro:
        lines.extend(["---", "", "## 引言", ""])
        for ln in intro.splitlines():
            s = ln.strip()
            if re.match(r"^[a-z][)）]", s):
                lines.append(f"- {s}")
            else:
                lines.append(s)
                lines.append("")

    by_chapter: dict[str, list[dict]] = {}
    for cid, cdata in clauses.items():
        by_chapter.setdefault(cdata["chapter"], []).append(cdata)

    for ch_num in range(1, 16):
        ch = str(ch_num)
        if ch not in by_chapter:
            continue
        ch_title = CHAPTER_TITLES.get(ch, f"第 {ch} 章")
        lines.extend(["---", "", f"## {ch_title}", ""])
        for c in by_chapter[ch]:
            cid = c["clause_id"]
            is_root = cid == ch
            formatted = format_clause_body_for_reading(cid, c["raw_text"], is_chapter_root=is_root)
            if formatted:
                lines.append(formatted)
                lines.append("")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def write_compiled_markdown(edition_code: str, clauses: dict[str, dict], diffs_by_target: dict[str, list[dict]], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "clauses.json", "w", encoding="utf-8") as f:
        json.dump(clauses, f, ensure_ascii=False, indent=2)

    by_chapter: dict[str, list[dict]] = {}
    for cid, cdata in clauses.items():
        ch = cdata["chapter"]
        by_chapter.setdefault(ch, []).append(cdata)

    for ch, ch_clauses in by_chapter.items():
        ch_title = CHAPTER_TITLES.get(ch, f"第 {ch} 章")
        safe_title = ch_title.replace(" ", "_").replace("、", "_")
        md_path = out_dir / f"chapter_{int(ch):02d}_{safe_title}.md"
        lines = [
            "---",
            f'family_code: "GB 7258"',
            f'edition_code: "{edition_code}"',
            f'chapter: "{ch}"',
            f'chapter_title: "{ch_title}"',
            f"clause_count: {len(ch_clauses)}",
            "---",
            "",
            f"# GB 7258-{edition_code} · {ch_title}",
            "",
        ]
        for c in ch_clauses:
            cid = c["clause_id"]
            lines.append(f"## 条款 `{cid}`")
            meta_badges = [
                f"**规范性质**: `{c['normative_modality']}`",
                f"**适用车型**: `{', '.join(c['applicable_vehicles'])}`",
                f"**动力类型**: `{', '.join(c['applicable_powertrains'])}`",
            ]
            if c.get("has_2d_table"):
                meta_badges.append("**含二维表格**: `是 (矢量网格还原)`")
            if c.get("citations"):
                cite_list = [x["target_clause_id"] for x in c["citations"]]
                meta_badges.append(f"**关联/引用**: `{', '.join(cite_list)}`")
            lines.append("- " + " | ".join(meta_badges))

            if c.get("transition_note"):
                lines.append(f"- ⏳ **实施过渡期**: {c['transition_note']}")

            if cid in diffs_by_target:
                for d in diffs_by_target[cid]:
                    lines.append(f"- 🔄 **2026版官方修订点 ({d['item_code']})** [{d['change_type']}]: {d['diff_summary']}")

            lines.append("")
            lines.append(format_clause_body_for_reading(cid, c["raw_text"], is_chapter_root=(cid == ch)))
            lines.append("")

        with open(md_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))


def save_to_sqlite(clauses_2017: dict[str, dict], clauses_2026: dict[str, dict], diffs: list[dict]) -> None:
    conn = sqlite3.connect(str(DB_PATH))
    with conn:
        conn.execute(
            """
            UPDATE regulation_editions
            SET publish_date = '2026-08-27',
                effective_date_new_type = '2027-07-01',
                source_file_path = 'inbox/GB_7258/GB+7258-2026.pdf',
                compiled_dir_path = 'knowledge_base/regulations/CN/GB/GB_7258/editions/2026'
            WHERE edition_uid = 'GB 7258::2026'
            """
        )
        conn.execute(
            """
            UPDATE regulation_editions
            SET source_file_path = 'inbox/GB_7258/GB+7258-2017.pdf',
                compiled_dir_path = 'knowledge_base/regulations/CN/GB/GB_7258/editions/2017'
            WHERE edition_uid = 'GB 7258::2017'
            """
        )

        conn.execute("DELETE FROM regulation_clauses WHERE edition_uid IN ('GB 7258::2017', 'GB 7258::2026')")
        conn.execute("DELETE FROM clauses_fts WHERE edition_uid IN ('GB 7258::2017', 'GB 7258::2026')")
        conn.execute("DELETE FROM citation_relations WHERE source_clause_uid LIKE 'GB 7258::%'")
        conn.execute("DELETE FROM edition_clause_diffs WHERE family_code = 'GB 7258'")

        for ed_uid, clauses in [("GB 7258::2017", clauses_2017), ("GB 7258::2026", clauses_2026)]:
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
                        c["parent_clause_id"],
                        json.dumps(c["chapter_path"], ensure_ascii=False),
                        c["raw_text"],
                        c["normative_modality"],
                        json.dumps(c["applicable_vehicles"], ensure_ascii=False),
                        json.dumps(c["applicable_powertrains"], ensure_ascii=False),
                        json.dumps(c["system_tags"], ensure_ascii=False),
                        json.dumps([], ensure_ascii=False),
                        c["transition_note"],
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO clauses_fts (clause_uid, edition_uid, clause_id, chapter_path_json, raw_text, system_tags_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        c_uid,
                        ed_uid,
                        cid,
                        json.dumps(c["chapter_path"], ensure_ascii=False),
                        c["raw_text"],
                        json.dumps(c["system_tags"], ensure_ascii=False),
                    ),
                )
                for cite in c["citations"]:
                    conn.execute(
                        """
                        INSERT INTO citation_relations
                        (source_clause_uid, target_family_code, target_clause_id, relation_type, citation_context)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            c_uid,
                            cite["target_family_code"],
                            cite["target_clause_id"],
                            cite["relation_type"],
                            c["raw_text"][:200],
                        ),
                    )

        for d in diffs:
            conn.execute(
                """
                INSERT INTO edition_clause_diffs
                (diff_uid, family_code, base_edition_uid, target_edition_uid, base_clause_id, target_clause_id,
                 change_type, diff_summary, compile_rationale, product_conflict_level, product_conflict_detail, feedback_suggestion)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    d["diff_uid"],
                    "GB 7258",
                    "GB 7258::2017",
                    "GB 7258::2026",
                    ",".join(d["base_clause_ids"]),
                    ",".join(d["target_clause_ids"]),
                    d["change_type"],
                    d["diff_summary"],
                    d["transition_note"],
                    None,
                    None,
                    None,
                ),
            )
    conn.close()


def write_full_diff_manual(diffs: list[dict], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# GB 7258-2026 vs GB 7258-2017 全量条款级新旧对照手册（含 MinerU 二维表格还原）",
        "",
        "> **双引擎融合生成**：结合 `PyMuPDF` 零丢字字符层与 `MinerU` 视觉二维 HTML 表格/公式模型，对 `GB 7258-2026` 与 `GB 7258-2017` 全文条款、前言 124 项重大技术变更索引及第 15 章实施过渡期要求自动对齐。",
        "",
        f"- **总计官方重大技术变化条目**：`{len(diffs)}` 项",
        f"- **新增要求 (added)**：`{sum(1 for d in diffs if d['change_type'] == 'added')}` 项",
        f"- **更改/加严要求 (modified)**：`{sum(1 for d in diffs if d['change_type'] == 'modified')}` 项",
        f"- **删除要求 (deleted)**：`{sum(1 for d in diffs if d['change_type'] == 'deleted')}` 项",
        "",
        "---",
        "",
    ]
    for d in diffs:
        lines.append(f"## [{d['item_code']}] ({d['change_type'].upper()}) {d['diff_summary']}")
        lines.append(f"- **2026版条款号**: `{', '.join(d['target_clause_ids']) or '无(已删除)'}` | **2017版对应条款号**: `{', '.join(d['base_clause_ids']) or '无(全新增加)'}`")
        if d["transition_note"]:
            lines.append(f"- ⏳ **新生产车实施过渡期**: {d['transition_note']}")
        else:
            lines.append("- ⚡ **实施时间**: **2027-07-01 起立即实施**（未列入第 15 章延期清单）")
        lines.append("")
        if d["target_raw_text"]:
            lines.append("**【GB 7258-2026 新版条文】**")
            if "<table>" in d["target_raw_text"]:
                lines.append(d["target_raw_text"])
            else:
                lines.append("```text")
                lines.append(d["target_raw_text"])
                lines.append("```")
        if d["base_raw_text"]:
            lines.append("**【GB 7258-2017 旧版条文】**")
            if "<table>" in d["base_raw_text"]:
                lines.append(d["base_raw_text"])
            else:
                lines.append("```text")
                lines.append(d["base_raw_text"])
                lines.append("```")
        lines.append("")
        lines.append("---")
        lines.append("")

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main() -> None:
    pdf_2017 = INBOX_DIR / "GB+7258-2017.pdf"
    pdf_2026 = INBOX_DIR / "GB+7258-2026.pdf"

    print("[1/6] 正在启动多手段质量补齐流水线（物理坐标级表格剥离 + 矢量跨页表格还原 + 公式原位修复）...")
    tbls_2017, bboxes_2017 = load_hybrid_tables_and_bboxes(pdf_2017, "2017", is_2017=True)
    tbls_2026, bboxes_2026 = load_hybrid_tables_and_bboxes(pdf_2026, "2026", is_2017=False)
    print(f"      -> 2017版提取二维表格: {len(tbls_2017)} 张 | 2026版提取二维表格: {len(tbls_2026)} 张")

    print("[2/6] 正在融合解析 GB 7258-2017 正文条款 (含树状单调递增校验与表格框物理剥离)...")
    clauses_2017 = parse_edition_clauses(pdf_2017, 10, 59, True, tbls_2017, bboxes_2017)
    print(f"      -> 2017版成功提取原子条款: {len(clauses_2017)} 条")

    print("[3/6] 正在融合解析 GB 7258-2026 正文条款 (含树状单调递增校验与表格框物理剥离)...")
    clauses_2026 = parse_edition_clauses(pdf_2026, 11, 65, False, tbls_2026, bboxes_2026)
    print(f"      -> 2026版成功提取原子条款: {len(clauses_2026)} 条")

    print("[4/6] 正在解析 2026版第15章《标准的实施》过渡期并反向挂载至目标条款...")
    t_map = parse_2026_transition_rules(clauses_2026)
    print(f"      -> 成功绑定含特殊实施过渡期的条款: {len(t_map)} 条")

    print("[5/6] 正在对齐 2026版 vs 2017版 全部官方修订点与新旧原文对照...")
    diffs = parse_2026_foreword_diffs(pdf_2026, clauses_2017, clauses_2026)
    print(f"      -> 成功构建新旧版本对照条目: {len(diffs)} 项")

    diffs_by_target: dict[str, list[dict]] = {}
    for d in diffs:
        for tcid in d["target_clause_ids"]:
            diffs_by_target.setdefault(tcid, []).append(d)

    print("[6/6] 正在写入纯净全文还原版 Markdown、结构化知识库档案与 SQLite 数据库...")
    write_clean_fulltext_markdown(
        "2017", pdf_2017, 10, True, clauses_2017,
        KB_GB7258_DIR / "editions" / "2017" / "GB_7258-2017_完整还原全文.md",
    )
    write_clean_fulltext_markdown(
        "2026", pdf_2026, 11, False, clauses_2026,
        KB_GB7258_DIR / "editions" / "2026" / "GB_7258-2026_完整还原全文.md",
    )
    write_compiled_markdown("2017", clauses_2017, {}, KB_GB7258_DIR / "editions" / "2017")
    write_compiled_markdown("2026", clauses_2026, diffs_by_target, KB_GB7258_DIR / "editions" / "2026")
    write_full_diff_manual(diffs, KB_GB7258_DIR / "diffs" / "2017_vs_2026_full_diff.md")
    with open(KB_GB7258_DIR / "diffs" / "2017_vs_2026_diff.json", "w", encoding="utf-8") as f:
        json.dump(diffs, f, ensure_ascii=False, indent=2)

    save_to_sqlite(clauses_2017, clauses_2026, diffs)

    q17 = audit_compiled_quality("GB 7258-2017", clauses_2017)
    q26 = audit_compiled_quality("GB 7258-2026", clauses_2026)
    print("\n=== 五维质量补齐自动评测报告 (Quality Audit Scorecard) ===")
    print(f"  * {q17}")
    print(f"  * {q26}")
    print("[DONE] 多手段质量补齐编译全部完成！")


if __name__ == "__main__":
    main()
