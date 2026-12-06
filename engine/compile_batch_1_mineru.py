#!/usr/bin/env python3
"""
Batch-1 法规编译引擎 (MinerU 云端 OCR + 表格 + 公式解析与结构化条款切分)
负责 inbox/ 下 14 份扫描版或自定义内码乱码 PDF 的云端解析、去水印、章节与条款结构化切分。
严禁修改 homologation.db，所有产出写入各标准版本目录及 knowledge_base/operations/batch_1_manifest.json。
"""

import json
import os
import re
import shutil
from pathlib import Path

from mineru_client import parse_pdfs_with_mineru

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INBOX_DIR = PROJECT_ROOT / "inbox"
CACHE_DIR = PROJECT_ROOT / "knowledge_base" / "_mineru_cache"
REGULATIONS_DIR = PROJECT_ROOT / "knowledge_base" / "regulations"
OPERATIONS_DIR = PROJECT_ROOT / "knowledge_base" / "operations"
TMP_BATCH_DIR = Path("/tmp/mineru_batch1")

BATCH_1_SPECS = [
    {
        "prefix": "GA802-2019",
        "clean_stem": "GA_802-2019",
        "std_code": "GA 802-2019",
        "agency": "GA",
        "std_family": "GA_802",
        "edition": "2019",
        "title_cn": "道路交通管理 机动车类型",
        "rel_out_dir": "CN/GA/GA_802/editions/2019",
    },
    {
        "prefix": "GB 15083-2019",
        "clean_stem": "GB_15083-2019",
        "std_code": "GB 15083-2019",
        "agency": "GB",
        "std_family": "GB_15083",
        "edition": "2019",
        "title_cn": "汽车座椅、座椅固定装置及头枕强度要求和试验方法",
        "rel_out_dir": "CN/GB/GB_15083/editions/2019",
    },
    {
        "prefix": "GB 16735-2019",
        "clean_stem": "GB_16735-2019",
        "std_code": "GB 16735-2019",
        "agency": "GB",
        "std_family": "GB_16735",
        "edition": "2019",
        "title_cn": "道路车辆 车辆识别代号（VIN）",
        "rel_out_dir": "CN/GB/GB_16735/editions/2019",
    },
    {
        "prefix": "GB 16737-2019",
        "clean_stem": "GB_16737-2019",
        "std_code": "GB 16737-2019",
        "agency": "GB",
        "std_family": "GB_16737",
        "edition": "2019",
        "title_cn": "道路车辆 世界制造厂识别代号（WMI）",
        "rel_out_dir": "CN/GB/GB_16737/editions/2019",
    },
    {
        "prefix": "GB 17675-2021",
        "clean_stem": "GB_17675-2021",
        "std_code": "GB 17675-2021",
        "agency": "GB",
        "std_family": "GB_17675",
        "edition": "2021",
        "title_cn": "汽车转向系 基本要求",
        "rel_out_dir": "CN/GB/GB_17675/editions/2021",
    },
    {
        "prefix": "GB 24545-2019",
        "clean_stem": "GB_24545-2019",
        "std_code": "GB 24545-2019",
        "agency": "GB",
        "std_family": "GB_24545",
        "edition": "2019",
        "title_cn": "车辆车速限制系统技术要求及试验方法",
        "rel_out_dir": "CN/GB/GB_24545/editions/2019",
    },
    {
        "prefix": "GB 26512-2021",
        "clean_stem": "GB_26512-2021",
        "std_code": "GB 26512-2021",
        "agency": "GB",
        "std_family": "GB_26512",
        "edition": "2021",
        "title_cn": "商用车驾驶室乘员保护",
        "rel_out_dir": "CN/GB/GB_26512/editions/2021",
    },
    {
        "prefix": "GB 38262-2019",
        "clean_stem": "GB_38262-2019",
        "std_code": "GB 38262-2019",
        "agency": "GB",
        "std_family": "GB_38262",
        "edition": "2019",
        "title_cn": "客车内饰材料的燃烧特性",
        "rel_out_dir": "CN/GB/GB_38262/editions/2019",
    },
    {
        "prefix": "GB 4785-2019",
        "clean_stem": "GB_4785-2019",
        "std_code": "GB 4785-2019",
        "agency": "GB",
        "std_family": "GB_4785",
        "edition": "2019",
        "title_cn": "汽车及挂车外部照明和光信号装置的安装规定",
        "rel_out_dir": "CN/GB/GB_4785/editions/2019",
    },
    {
        "prefix": "GB 5920-2019",
        "clean_stem": "GB_5920-2019",
        "std_code": "GB 5920-2019",
        "agency": "GB",
        "std_family": "GB_5920",
        "edition": "2019",
        "title_cn": "汽车及挂车前位灯、后位灯、示廓灯和制动灯配光性能",
        "rel_out_dir": "CN/GB/GB_5920/editions/2019",
    },
    {
        "prefix": "GB38900-2020",
        "clean_stem": "GB_38900-2020",
        "std_code": "GB 38900-2020",
        "agency": "GB",
        "std_family": "GB_38900",
        "edition": "2020",
        "title_cn": "机动车安全技术检验项目和方法",
        "rel_out_dir": "CN/GB/GB_38900/editions/2020",
    },
    {
        "prefix": "GB∕T 38186-2019",
        "clean_stem": "GBT_38186-2019",
        "std_code": "GB/T 38186-2019",
        "agency": "GBT",
        "std_family": "GBT_38186",
        "edition": "2019",
        "title_cn": "商用车辆自动紧急制动系统（AEBS）性能要求及试验方法",
        "rel_out_dir": "CN/GBT/GBT_38186/editions/2019",
    },
    {
        "prefix": "GB∕T 38444-2019",
        "clean_stem": "GBT_38444-2019",
        "std_code": "GB/T 38444-2019",
        "agency": "GBT",
        "std_family": "GBT_38444",
        "edition": "2019",
        "title_cn": "不停车收费系统 车载电子单元",
        "rel_out_dir": "CN/GBT/GBT_38444/editions/2019",
    },
    {
        "prefix": "JTT1208",
        "clean_stem": "JTT_1208-2018",
        "std_code": "JT/T 1208-2018",
        "agency": "JTT",
        "std_family": "JTT_1208",
        "edition": "2018",
        "title_cn": "国际道路货物运输车辆选型技术要求",
        "rel_out_dir": "CN/JTT/JTT_1208/editions/2018",
    },
]

WATERMARK_PATTERNS = [
    re.compile(r"库七七\s*(?:www\.kqqw\.com)?\s*(?:提供(?:免费)?下载)?", re.IGNORECASE),
    re.compile(r"www\.kqqw\.com", re.IGNORECASE),
    re.compile(r"学兔兔\s*(?:www\.bzfxw\.com)?", re.IGNORECASE),
    re.compile(r"www\.bzfxw\.com", re.IGNORECASE),
    re.compile(r"标准分享网\s*(?:www\.bzfxw\.com)?", re.IGNORECASE),
]

STD_CITATION_RE = re.compile(
    r"\b((?:GB/T|GB|GA/T|GA|JT/T|JT|QC/T|QC|HJ|XF|JB/T|JB|YD/T|SJ/T|ISO|IEC|ECE\s*R|UN\s*R)\s*\d+(?:\.\d+)*(?:\s*[—\-–]\s*\d{4})?)"
)

UNIT_PREFIX_RE = re.compile(
    r"^(?:mm|cm|dm|m|km|mg|g|kg|t|ms|s|min|h|V|kV|mV|A|mA|W|kW|Hz|kHz|MHz|GHz|Pa|kPa|MPa|N|kN|dB|cd|lm|lx|℃|°|%|km/h|m/s|r/min)(?:\b|[²³⁰¹⁴⁵⁶⁷⁸⁹])",
    re.IGNORECASE,
)

CROSS_REF_CONT_RE = re.compile(
    r"^(?:[a-z]\)\s*)?(?:规定的|的规定|的要求|要求[。，；]|定义的|的定义|所述的|的相应|中在用机动车)"
)


def find_inbox_file(prefix: str) -> Path:
    for fname in sorted(os.listdir(INBOX_DIR)):
        if fname.startswith(prefix) and fname.endswith(".pdf"):
            return INBOX_DIR / fname
    raise FileNotFoundError(f"在 {INBOX_DIR} 中找不到前缀为 {prefix!r} 的 PDF 文件")


def prepare_clean_copies() -> list[tuple[dict, Path, Path]]:
    TMP_BATCH_DIR.mkdir(parents=True, exist_ok=True)
    prepared = []
    for spec in BATCH_1_SPECS:
        src_path = find_inbox_file(spec["prefix"])
        clean_path = TMP_BATCH_DIR / f"{spec['clean_stem']}.pdf"
        if not clean_path.exists() or clean_path.stat().st_size != src_path.stat().st_size:
            shutil.copyfile(src_path, clean_path)
        prepared.append((spec, src_path, clean_path))
    return prepared


def clean_watermarks_and_ocr_glitches(text: str) -> str:
    # 修正已知的 OCR 粘连与漏字瑕疵
    text = text.replace("## 4.319交易提醒功能", "## 4.3 交易提醒功能")
    text = text.replace("9.25.8规定的车速限制信号标志", "9.2 5.8规定的车速限制信号标志")
    text = text.replace(
        "本标准自标准实施日期起执行。\n\n(资料性附录)\n\n世界制造厂识别代号(WMI)申请表",
        "本标准自标准实施日期起执行。\n\n## 附录A（资料性附录） 世界制造厂识别代号(WMI)申请表",
    )
    out_lines = []
    for line in text.splitlines():
        cleaned = line
        for pat in WATERMARK_PATTERNS:
            cleaned = pat.sub("", cleaned)
        if line.strip() and not cleaned.strip():
            continue
        out_lines.append(cleaned)
    return "\n".join(out_lines)


def is_tree_successor(cur_id: str | None, cand_id: str, seen_ids: set[str]) -> bool:
    """
    校验候选条款号 cand_id 是否为当前条款 cur_id 在标准树结构上的合法递增后继节点，
    杜绝正文中跨行引用的条款号（如段中折行的 `5.2.6 要求...`、`4.17 b)的要求...`）被误切分为新条款。
    """
    if cand_id in seen_ids:
        return False
    if not cur_id or cur_id in ("前言", "引言"):
        return True
    if cur_id.startswith("附录"):
        app_letter = cur_id.replace("附录", "").strip()
        if cand_id.startswith("附录"):
            return True
        return cand_id[0].isalpha() and ord(cand_id[0]) >= ord(app_letter[0]) and "." in cand_id

    if cur_id[0].isalpha() != cand_id[0].isalpha():
        return False

    cur_p = cur_id.split(".")
    cand_p = cand_id.split(".")
    if cur_p[0].isalpha():
        if cur_p[0] != cand_p[0]:
            return ord(cand_p[0]) >= ord(cur_p[0]) + 1 and [int(x) for x in cand_p[1:]] == [1] * (len(cand_p) - 1)
        cur_nums = [int(x) for x in cur_p[1:]]
        cand_nums = [int(x) for x in cand_p[1:]]
    else:
        cur_nums = [int(x) for x in cur_p]
        cand_nums = [int(x) for x in cand_p]

    if len(cand_nums) > len(cur_nums):
        return cand_nums[: len(cur_nums)] == cur_nums and all(1 <= x <= 2 for x in cand_nums[len(cur_nums) :])

    for k in range(len(cand_nums), 0, -1):
        if (
            cand_nums[: k - 1] == cur_nums[: k - 1]
            and 1 <= cand_nums[k - 1] - cur_nums[k - 1] <= 3
            and all(x == 1 for x in cand_nums[k:])
        ):
            return True

    return False


def extract_citations(text: str, self_std_code: str) -> list[str]:
    found = set()
    self_base = re.sub(r"\s+", " ", self_std_code.split("-")[0].split("—")[0]).strip()
    for m in STD_CITATION_RE.finditer(text):
        raw = m.group(1)
        norm = re.sub(r"\s*[—–\-]\s*", "-", raw)
        norm = re.sub(r"\s+", " ", norm).strip()
        norm = re.sub(r"^(GB/T|GB|GA/T|GA|JT/T|JT|QC/T|QC|HJ|XF|JB/T|JB|ISO|IEC|ECE\s*R|UN\s*R)\s*(\d)", r"\1 \2", norm)
        norm = re.sub(r"^(ECE|UN)\s+R\s*(\d)", r"\1 R\2", norm)
        base = norm.split("-")[0].strip()
        if base == self_base:
            continue
        found.add(norm)
    return sorted(found)


def extract_short_title(rest: str, next_lines: list[str]) -> str:
    """
    提取条款的简短标题：
    1. 若当前行条款号后带短标题（无句号结尾且长度适中），直接作为标题；
    2. 若当前行仅有条款号（如 `## 3.1`），则检查下一非空行是否为短标题（如术语定义行 `## 制动灯 stop lamp`）。
    """
    r = rest.strip()
    if r:
        if len(r) <= 42 and not any(p in r for p in ("。", "；", "：", "，")):
            return r
        # 若是长正文句子，截取前 30 字作为摘要式 title 或留空
        return ""
    for nl in next_lines[:2]:
        ns = nl.strip()
        if not ns:
            continue
        ns_clean = re.sub(r"^#+\s*", "", ns).strip()
        if (
            ns_clean
            and len(ns_clean) <= 50
            and not ns_clean.startswith(("!", "<", "$", "表", "图", "注"))
            and not re.match(r"^(\d+(?:\.\d+)*|[A-Z](?:\.\d+)+)\b", ns_clean)
            and not any(p in ns_clean for p in ("。", "；", "："))
        ):
            return ns_clean
        break
    return ""


def normalize_markdown_headings_and_clauses(md_text: str, std_code: str, title_cn: str) -> tuple[str, list[dict]]:
    """
    通过阶段状态机（COVER_TOC -> PREAMBLE -> MAIN_BODY -> APPENDIX）
    清理水印、规范化章节与条款标题层级，并切分出结构化条款列表。
    """
    cleaned_md = clean_watermarks_and_ocr_glitches(md_text)
    lines = cleaned_md.splitlines()

    # 支持带空格或直接接中文/括号的条款行，如 `## 3术语和定义`、`4.3.1车辆说明部分...`、`## 3.1`
    heading_clause_re = re.compile(
        r"^(\s*#+\s*)?(\d+(?:\.\d+)*)(?:\s+([^\n]+)|(?=[\u4e00-\u9fff（(A-Za-z])([^\n]+))?$"
    )
    # 附录主标题：要求以 `#` 开头，或整行仅为 `附录X` + 可选括号性质 + 标题（绝不匹配前言中的 `附录A改为第7章...`）
    appendix_re = re.compile(
        r"^(\s*#+\s*)?(附\s*录\s*[A-Z])(?:\s*[（(](规范性(?:附录)?|资料性(?:附录)?)[)）]\s*(.*)|\s+(.*)|$)$"
    )
    appendix_sub_re = re.compile(
        r"^(\s*#+\s*)?([A-Z](?:\.\d+)+)(?:\s+([^\n]+)|(?=[\u4e00-\u9fff（(A-Za-z])([^\n]+))?$"
    )

    normalized_lines: list[str] = []
    clauses: list[dict] = []
    current_clause: dict | None = None
    seen_ids: set[str] = set()
    last_clause_id: str | None = None

    # 状态机: "COVER_TOC" -> "PREAMBLE" -> "MAIN_BODY" -> "APPENDIX"
    stage = "COVER_TOC"
    in_table = False
    in_math = False

    def flush_clause():
        nonlocal current_clause, last_clause_id
        if current_clause is not None:
            raw_body = "\n".join(current_clause["lines"]).strip()
            if raw_body:
                cid = current_clause["clause_id"]
                seen_ids.add(cid)
                last_clause_id = cid
                cites = extract_citations(raw_body, std_code)
                tbl_cnt = len(re.findall(r"<table\b", raw_body, flags=re.IGNORECASE))
                clauses.append({
                    "clause_id": cid,
                    "title": current_clause["title"],
                    "raw_text": raw_body,
                    "normative_Citations": cites,
                    "tables_count": tbl_cnt,
                })
            current_clause = None

    for idx, raw_line in enumerate(lines):
        s = raw_line.strip()

        if "<table" in s.lower():
            in_table = True
        if "</table>" in s.lower():
            in_table = False
        if s.startswith("$$"):
            if not (s.endswith("$$") and len(s) > 4):
                in_math = not in_math

        # 检测目次标题
        if re.match(r"^#+\s*目\s*次\s*$", s):
            stage = "COVER_TOC"
            normalized_lines.append("## 目次")
            continue

        # 检测前言、引言（必须带 # 标题标记，避免匹配目次中的纯文本“前言”）
        if re.match(r"^#+\s*前\s*言\s*$", s):
            flush_clause()
            stage = "PREAMBLE"
            current_clause = {
                "clause_id": "前言",
                "title": "前言",
                "lines": ["## 前言"],
            }
            normalized_lines.append("## 前言")
            continue

        if re.match(r"^#+\s*引\s*言\s*$", s):
            flush_clause()
            stage = "PREAMBLE"
            current_clause = {
                "clause_id": "引言",
                "title": "引言",
                "lines": ["## 引言"],
            }
            normalized_lines.append("## 引言")
            continue

        # 从 COVER_TOC 或 PREAMBLE 进入正文第 1 章《范围》
        if stage in ("COVER_TOC", "PREAMBLE"):
            m_ch1 = re.match(r"^(?:#+\s*)?1\s*范\s*围\s*$", s)
            if m_ch1 and "…" not in s and "..." not in s:
                flush_clause()
                stage = "MAIN_BODY"
                current_clause = {
                    "clause_id": "1",
                    "title": "范围",
                    "lines": ["## 1 范围"],
                }
                normalized_lines.append("## 1 范围")
                continue
            else:
                if current_clause is not None:
                    current_clause["lines"].append(raw_line)
                normalized_lines.append(raw_line)
                continue

        # 以下仅在 MAIN_BODY 或 APPENDIX 阶段且不在表格/公式/目次点线行中时切分条款
        if not in_table and not in_math and "…" not in s and "..." not in s:
            # 1) 检查附录主标题（如 `## 附录 A` 或 `附录A（规范性附录）`）
            m_app = appendix_re.match(s)
            if m_app and len(s) < 65:
                has_hash = bool(m_app.group(1))
                app_id = re.sub(r"\s+", "", m_app.group(2))
                app_type = m_app.group(3) or ""
                app_title = (m_app.group(4) or m_app.group(5) or "").strip()
                # 防止正文句子如“附录A中规定...”被误判：必须带 #，或者带（规范性/资料性），或者整行只有“附录X”
                if has_hash or app_type or not app_title:
                    stage = "APPENDIX"
                    if not app_title:
                        app_title = extract_short_title("", lines[idx + 1 : idx + 4])
                    full_header = f"{app_id}" + (f"（{app_type}）" if app_type else "") + (f" {app_title}" if app_title else "")
                    flush_clause()
                    heading_line = f"## {full_header}".strip()
                    current_clause = {
                        "clause_id": app_id,
                        "title": app_title or full_header,
                        "lines": [heading_line],
                    }
                    normalized_lines.append(heading_line)
                    continue

            # 2) 检查附录子条款 如 A.1, B.2.1
            m_appsub = appendix_sub_re.match(s)
            if m_appsub:
                cid = m_appsub.group(2)
                rest = (m_appsub.group(3) or m_appsub.group(4) or "").strip()
                parts = cid.split(".")
                active_id = current_clause["clause_id"] if current_clause else last_clause_id
                if (
                    all(p.isdigit() and int(p) < 100 for p in parts[1:])
                    and not UNIT_PREFIX_RE.match(rest)
                    and is_tree_successor(active_id, cid, seen_ids)
                ):
                    stage = "APPENDIX"
                    depth = min(len(parts) + 1, 6)
                    hashes = "#" * depth
                    title_part = extract_short_title(rest, lines[idx + 1 : idx + 4])
                    flush_clause()
                    heading_line = f"{hashes} {cid}" + (f" {rest}" if rest else "")
                    current_clause = {
                        "clause_id": cid,
                        "title": title_part,
                        "lines": [heading_line],
                    }
                    normalized_lines.append(heading_line)
                    continue

            # 3) 在 MAIN_BODY 阶段检查数字章节与条款 如 2 规范性引用文件, 4.1.2 ...
            if stage == "MAIN_BODY":
                m_cl = heading_clause_re.match(s)
                if m_cl:
                    has_hash = bool(m_cl.group(1))
                    cid = m_cl.group(2)
                    rest = (m_cl.group(3) or m_cl.group(4) or "").strip()
                    parts = cid.split(".")
                    first_num = int(parts[0])
                    active_id = current_clause["clause_id"] if current_clause else last_clause_id
                    is_valid_cid = (
                        1 <= first_num <= 25
                        and all(p.isdigit() and int(p) < 100 for p in parts)
                        and not UNIT_PREFIX_RE.match(rest)
                        and not (not has_hash and CROSS_REF_CONT_RE.match(rest))
                        and is_tree_successor(active_id, cid, seen_ids)
                        # 单层章号（如 2, 3, 4）必须带文本或带 #，且跟在章号后的必须是短标题而不能是列表句子
                        and (
                            len(parts) >= 2
                            or (
                                rest
                                and len(rest) <= 35
                                and not any(p in rest for p in ("。", "；", "，", "："))
                                and (has_hash or re.match(r"^[\u4e00-\u9fff]", rest))
                            )
                        )
                    )
                    if is_valid_cid:
                        depth = min(len(parts) + 1, 6)
                        hashes = "#" * depth
                        title_part = extract_short_title(rest, lines[idx + 1 : idx + 4])
                        flush_clause()
                        heading_line = f"{hashes} {cid}" + (f" {rest}" if rest else "")
                        current_clause = {
                            "clause_id": cid,
                            "title": title_part,
                            "lines": [heading_line],
                        }
                        normalized_lines.append(heading_line)
                        continue

        if current_clause is not None:
            current_clause["lines"].append(raw_line)
        normalized_lines.append(raw_line)

    flush_clause()
    final_md = "\n".join(normalized_lines).strip() + "\n"
    return final_md, clauses


def process_single_spec(spec: dict, src_path: Path, cache_subdir: Path) -> dict:
    full_md_path = cache_subdir / "full.md"
    if not full_md_path.exists():
        raise FileNotFoundError(f"未找到 MinerU 解析产物: {full_md_path}")

    raw_md = full_md_path.read_text(encoding="utf-8")

    content_list_files = list(cache_subdir.glob("*_content_list.json"))
    content_items = []
    if content_list_files:
        content_items = json.loads(content_list_files[0].read_text(encoding="utf-8"))

    final_md, clauses = normalize_markdown_headings_and_clauses(
        raw_md, spec["std_code"], spec["title_cn"]
    )

    out_dir = REGULATIONS_DIR / spec["rel_out_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)

    src_images = cache_subdir / "images"
    dst_images = out_dir / "images"
    images_count = 0
    if src_images.exists() and src_images.is_dir():
        if dst_images.exists():
            shutil.rmtree(dst_images)
        shutil.copytree(src_images, dst_images)
        images_count = len(list(dst_images.glob("*")))

    doc_md_path = out_dir / "document.md"
    clauses_json_path = out_dir / "clauses.json"

    doc_md_path.write_text(final_md, encoding="utf-8")
    clauses_json_path.write_text(
        json.dumps(clauses, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    tables_count = len(re.findall(r"<table\b", final_md, flags=re.IGNORECASE))
    block_formulas_count = len(re.findall(r"\$\$[\s\S]*?\$\$", final_md))
    inline_formulas_count = len(re.findall(r"(?<!\$)\$(?!\$)[^\$\n]+?\$(?!\$)", final_md))
    total_formulas_count = block_formulas_count + inline_formulas_count
    all_citations = extract_citations(final_md, spec["std_code"])

    return {
        "source_pdf": str(src_path),
        "clean_filename": f"{spec['clean_stem']}.pdf",
        "standard_code": spec["std_code"],
        "agency": spec["agency"],
        "std_family": spec["std_family"],
        "edition": spec["edition"],
        "title_cn": spec["title_cn"],
        "clauses_count": len(clauses),
        "tables_count": tables_count,
        "formulas_count": total_formulas_count,
        "block_formulas_count": block_formulas_count,
        "inline_formulas_count": inline_formulas_count,
        "images_count": images_count,
        "content_list_blocks": len(content_items),
        "normative_citations": all_citations,
        "normative_citations_count": len(all_citations),
        "output_dir": str(out_dir),
        "document_md": str(doc_md_path),
        "clauses_json": str(clauses_json_path),
    }


def main() -> None:
    prepared = prepare_clean_copies()

    to_parse: list[Path] = []
    for spec, _, clean_path in prepared:
        cache_subdir = CACHE_DIR / spec["clean_stem"]
        if not (cache_subdir / "full.md").exists():
            to_parse.append(clean_path)

    if to_parse:
        print(f"[Batch-1] 正在调用 MinerU Cloud API v4 解析 {len(to_parse)} 份 PDF (is_ocr=True)...")
        parse_pdfs_with_mineru(
            to_parse,
            is_ocr=True,
            enable_formula=True,
            enable_table=True,
            poll_interval=5,
        )
    else:
        print("[Batch-1] 所有 14 份 PDF 均已在 _mineru_cache 中存在缓存，直接执行高保真编译...")

    manifest_records = []
    for spec, src_path, _ in prepared:
        cache_subdir = CACHE_DIR / spec["clean_stem"]
        rec = process_single_spec(spec, src_path, cache_subdir)
        manifest_records.append(rec)
        print(
            f"[编译完成] {rec['standard_code']} 《{rec['title_cn']}》: "
            f"条款={rec['clauses_count']}, 表格={rec['tables_count']}, "
            f"公式={rec['formulas_count']}, 引用标准={rec['normative_citations_count']}"
        )

    OPERATIONS_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = OPERATIONS_DIR / "batch_1_manifest.json"
    summary = {
        "batch_id": "batch_1",
        "parser_engine": "MinerU Cloud API v4 (is_ocr=True, enable_formula=True, enable_table=True)",
        "total_documents": len(manifest_records),
        "total_clauses": sum(r["clauses_count"] for r in manifest_records),
        "total_tables": sum(r["tables_count"] for r in manifest_records),
        "total_formulas": sum(r["formulas_count"] for r in manifest_records),
        "documents": manifest_records,
    }
    manifest_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n[汇总清单已写入] {manifest_path}")


if __name__ == "__main__":
    main()
