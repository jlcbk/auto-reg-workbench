#!/usr/bin/env python3
"""
汽车法规编译引擎 - Batch 3 专用编译器 (compile_batch_3_emission_fuel_hj_jtt.py)
负责 11 份排放环保、燃料消耗量、营运车辆与公安查验原生文本标准 PDF 的高保真 Markdown 编译与条款结构化：
  1. GA 801-2019 机动车查验工作规程.pdf -> CN/GA/GA_801/editions/2019/
  2. GB 17691-2018修改单.pdf -> CN/GB/GB_17691/editions/2018_amendment/
  3. GB 17691-2018修改单_编制说明.pdf -> CN/GB/GB_17691/editions/2018_amendment/drafting_notes.md
  4. GB 18285-2018 汽油车污染物排放限值及测量方法（双怠速法及简易工况法）.pdf -> CN/GB/GB_18285/editions/2018/
  5. GB30510-2024重型商用车辆燃料消耗量限值.pdf -> CN/GB/GB_30510/editions/2024/
  6. HJ 1239.1-2021 重型车排放远程监控技术规范 第1部分 车载终端.pdf -> CN/HJ/HJ_1239_1/editions/2021/
  7. HJ 1239.2-2021重型车排放远程监控技术规范第2部分企业平台.pdf -> CN/HJ/HJ_1239_2/editions/2021/
  8. HJ 1239.3-2021 重型车排放远程监控技术规范 第3部分 通讯协议及数据格式.pdf -> CN/HJ/HJ_1239_3/editions/2021/
  9. HJ1350-2024 机动车环保信息公开技术规范（去水印）.pdf -> CN/HJ/HJ_1350/editions/2024/
 10. JTT 1524-2024营运车辆全景环视系统技术要求和试验方法.pdf -> CN/JTT/JTT_1524/editions/2024/
 11. JTT719-2025营运货车燃料消耗量限值及测量方法.pdf -> CN/JTT/JTT_719/editions/2025/

核心技术手段（继承并增强 engine/pdf_quality_pipeline.py）：
1. 物理坐标级页眉页脚与表格框剥离 (Spatial BBox Header/Footer & Table Exclusion)
2. 几何+结构双重过滤与跨页续表合并二维 HTML <table> 还原 (pdfplumber 2D Grid + Cross-Page Merger + Empty Column Pruning)
3. 方正书版断行/空格自动缝合 (Founder Typesetting Dot-Newline & Dot-Space Normalization)
4. 章节、条款树、附录 (附录A~H) 与子附件 (附件AA~FA) 全覆盖状态机
5. 化学式、物理单位上下标与核心数学公式 LaTeX 原位修复
6. 严禁直接写 homologation.db，统一输出各标准 document.md / clauses.json 及 knowledge_base/operations/batch_3_manifest.json
"""

import html
import json
import re
from pathlib import Path
import pdfplumber
import pymupdf

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INBOX_DIR = PROJECT_ROOT / "inbox"
KB_REG_DIR = PROJECT_ROOT / "knowledge_base" / "regulations" / "CN"
MANIFEST_PATH = PROJECT_ROOT / "knowledge_base" / "operations" / "batch_3_manifest.json"


BATCH_3_SPECS = [
    {
        "doc_index": 1,
        "pdf_filename": "GA 801-2019 机动车查验工作规程.pdf",
        "clean_filename": "GA_801-2019.pdf",
        "standard_code": "GA 801-2019",
        "agency": "GA",
        "std_family": "GA_801",
        "family_code": "GA 801",
        "edition": "2019",
        "title_cn": "机动车查验工作规程",
        "title_en": "Code of practice for motor vehicle inspection",
        "publish_date": "2019-06-15",
        "effective_date": "2019-09-01",
        "supersedes": ["GA 801-2014"],
        "authorities": ["MPS"],
        "foreword_pages": (3, 4),
        "body_start_page": 5,
        "is_founder_split": False,
        "is_founder_spaced": False,
        "doc_type": "standard",
        "chapters": {
            "1": "范围",
            "2": "规范性引用文件",
            "3": "术语和定义",
            "4": "查验项目",
            "5": "查验要求",
            "6": "特殊情形的处理",
            "7": "检验监督要求",
        },
        "system_tags": ["police_registration_inspection", "general_id_dimensions"],
    },
    {
        "doc_index": 2,
        "pdf_filename": "GB 17691-2018修改单.pdf",
        "clean_filename": "GB_17691-2018_amendment.pdf",
        "standard_code": "GB 17691-2018（修改单）",
        "agency": "GB",
        "std_family": "GB_17691",
        "family_code": "GB 17691",
        "edition": "2018_amendment",
        "title_cn": "重型柴油车污染物排放限值及测量方法（中国第六阶段）修改单（征求意见稿）",
        "title_en": "Limits and measurement methods for emissions from diesel fuelled heavy-duty vehicles (CHINA VI) — Amendment",
        "publish_date": "2025-03",
        "effective_date": None,
        "supersedes": [],
        "authorities": ["MEE", "SAMR_SAC"],
        "foreword_pages": None,
        "body_start_page": 1,
        "is_founder_split": False,
        "is_founder_spaced": False,
        "doc_type": "amendment",
        "chapters": {},
        "system_tags": ["emission_obd_remote_env", "hydrogen_ice_powertrain"],
    },
    {
        "doc_index": 3,
        "pdf_filename": "GB 17691-2018修改单_编制说明.pdf",
        "clean_filename": "GB_17691-2018_amendment_drafting_notes.pdf",
        "standard_code": "GB 17691-2018（修改单编制说明）",
        "agency": "GB",
        "std_family": "GB_17691",
        "family_code": "GB 17691",
        "edition": "2018_amendment",
        "title_cn": "《重型柴油车污染物排放限值及测量方法（中国第六阶段）》（GB 17691-2018）修改单（征求意见稿）编制说明",
        "title_en": "Drafting Notes for Amendment to GB 17691-2018",
        "publish_date": "2025-03",
        "effective_date": None,
        "supersedes": [],
        "authorities": ["MEE"],
        "foreword_pages": None,
        "body_start_page": 3,
        "is_founder_split": False,
        "is_founder_spaced": False,
        "doc_type": "drafting_notes",
        "chapters": {
            "1": "项目背景",
            "2": "行业概况",
            "3": "标准修订的必要性分析",
            "4": "国外相关标准研究",
            "5": "标准修订的基本原则和技术路线",
            "6": "修改单主要技术内容",
        },
        "system_tags": ["emission_obd_remote_env", "hydrogen_ice_powertrain"],
    },
    {
        "doc_index": 4,
        "pdf_filename": "GB 18285-2018 汽油车污染物排放限值及测量方法（双怠速法及简易工况法）.pdf",
        "clean_filename": "GB_18285-2018.pdf",
        "standard_code": "GB 18285-2018",
        "agency": "GB",
        "std_family": "GB_18285",
        "family_code": "GB 18285",
        "edition": "2018",
        "title_cn": "汽油车污染物排放限值及测量方法（双怠速法及简易工况法）",
        "title_en": "Limits and measurement methods for emissions from gasoline vehicles under two-speed idle conditions and short driving mode conditions",
        "publish_date": "2018-09-27",
        "effective_date": "2019-05-01",
        "supersedes": ["GB 18285-2005", "HJ/T 240-2005"],
        "authorities": ["MEE", "SAMR_SAC"],
        "foreword_pages": (3, 3),
        "body_start_page": 4,
        "is_founder_split": False,
        "is_founder_spaced": False,
        "doc_type": "standard",
        "chapters": {
            "1": "适用范围",
            "2": "规范性引用文件",
            "3": "术语和定义",
            "4": "检验项目",
            "5": "检验流程和要求",
            "6": "外观检验",
            "7": "车载诊断系统（OBD）检查",
            "8": "排气污染物检测",
            "9": "数据记录、保存和报送要求",
            "10": "在用汽车的排放监控",
            "11": "标准实施",
        },
        "system_tags": ["emission_obd_remote_env", "in_use_end_of_line_inspection"],
    },
    {
        "doc_index": 5,
        "pdf_filename": "GB30510-2024重型商用车辆燃料消耗量限值.pdf",
        "clean_filename": "GB_30510-2024.pdf",
        "standard_code": "GB 30510-2024",
        "agency": "GB",
        "std_family": "GB_30510",
        "family_code": "GB 30510",
        "edition": "2024",
        "title_cn": "重型商用车辆燃料消耗量限值",
        "title_en": "Fuel consumption limits for heavy-duty commercial vehicles",
        "publish_date": "2024-09-29",
        "effective_date": "2025-07-01",
        "effective_date_in_production": "2027-07-01",
        "supersedes": ["GB 30510-2018"],
        "authorities": ["SAMR_SAC", "MIIT", "MOT"],
        "foreword_pages": (5, 5),
        "body_start_page": 7,
        "is_founder_split": True,
        "is_founder_spaced": False,
        "doc_type": "standard",
        "chapters": {
            "1": "范围",
            "2": "规范性引用文件",
            "3": "术语和定义",
            "4": "总体要求",
            "5": "燃料消耗量限值",
            "6": "生产一致性",
            "7": "同一型式判定",
            "8": "标准的实施",
        },
        "system_tags": ["fuel_consumption_co2", "commercial_vehicle_homologation"],
    },
    {
        "doc_index": 6,
        "pdf_filename": "HJ 1239.1-2021 重型车排放远程监控技术规范 第1部分 车载终端.pdf",
        "clean_filename": "HJ_1239.1-2021.pdf",
        "standard_code": "HJ 1239.1-2021",
        "agency": "HJ",
        "std_family": "HJ_1239_1",
        "family_code": "HJ 1239.1",
        "edition": "2021",
        "title_cn": "重型车排放远程监控技术规范 第1部分 车载终端",
        "title_en": "Technical specification for emission remote supervision system of heavy-duty vehicles PART 1 On-board terminal",
        "publish_date": "2021-12-27",
        "effective_date": "2022-07-01",
        "supersedes": [],
        "authorities": ["MEE"],
        "foreword_pages": (3, 3),
        "body_start_page": 4,
        "is_founder_split": False,
        "is_founder_spaced": False,
        "doc_type": "standard",
        "chapters": {
            "1": "适用范围",
            "2": "规范性引用文件",
            "3": "术语和定义",
            "4": "一般要求",
            "5": "功能要求",
            "6": "性能要求",
            "7": "测试方法",
            "8": "实施要求",
        },
        "system_tags": ["emission_obd_remote_env", "telematics_onboard_terminal"],
    },
    {
        "doc_index": 7,
        "pdf_filename": "HJ 1239.2-2021重型车排放远程监控技术规范第2部分企业平台.pdf",
        "clean_filename": "HJ_1239.2-2021.pdf",
        "standard_code": "HJ 1239.2-2021",
        "agency": "HJ",
        "std_family": "HJ_1239_2",
        "family_code": "HJ 1239.2",
        "edition": "2021",
        "title_cn": "重型车排放远程监控技术规范 第2部分 企业平台",
        "title_en": "Technical specification for emission remote supervision system of heavy-duty vehicles PART 2 Enterprise platform",
        "publish_date": "2021-12-27",
        "effective_date": "2022-07-01",
        "supersedes": [],
        "authorities": ["MEE"],
        "foreword_pages": (3, 3),
        "body_start_page": 4,
        "is_founder_split": False,
        "is_founder_spaced": False,
        "doc_type": "standard",
        "chapters": {
            "1": "适用范围",
            "2": "规范性引用文件",
            "3": "术语和定义",
            "4": "一般要求",
            "5": "企业平台注册",
            "6": "数据流向",
            "7": "企业平台",
        },
        "system_tags": ["emission_obd_remote_env", "telematics_enterprise_platform"],
    },
    {
        "doc_index": 8,
        "pdf_filename": "HJ 1239.3-2021 重型车排放远程监控技术规范 第3部分 通讯协议及数据格式.pdf",
        "clean_filename": "HJ_1239.3-2021.pdf",
        "standard_code": "HJ 1239.3-2021",
        "agency": "HJ",
        "std_family": "HJ_1239_3",
        "family_code": "HJ 1239.3",
        "edition": "2021",
        "title_cn": "重型车排放远程监控技术规范 第3部分 通讯协议及数据格式",
        "title_en": "Technical specification for emission remote supervision system of heavy-duty vehicles PART 3 Communication protocol and data format",
        "publish_date": "2021-12-27",
        "effective_date": "2022-07-01",
        "supersedes": [],
        "authorities": ["MEE"],
        "foreword_pages": (3, 3),
        "body_start_page": 4,
        "is_founder_split": False,
        "is_founder_spaced": False,
        "doc_type": "standard",
        "chapters": {
            "1": "适用范围",
            "2": "规范性引用文件",
            "3": "术语和定义",
            "4": "车载终端通讯协议与数据格式",
            "5": "企业平台通讯协议与数据结构",
        },
        "system_tags": ["emission_obd_remote_env", "telematics_protocol_data_format"],
    },
    {
        "doc_index": 9,
        "pdf_filename": "HJ1350-2024 机动车环保信息公开技术规范（去水印）.pdf",
        "clean_filename": "HJ_1350-2024.pdf",
        "standard_code": "HJ 1350-2024",
        "agency": "HJ",
        "std_family": "HJ_1350",
        "family_code": "HJ 1350",
        "edition": "2024",
        "title_cn": "机动车环保信息公开技术规范",
        "title_en": "Technical specification for vehicle environmental information disclosure",
        "publish_date": "2024-01-17",
        "effective_date": "2025-01-01",
        "supersedes": [],
        "authorities": ["MEE"],
        "foreword_pages": (3, 3),
        "body_start_page": 4,
        "is_founder_split": False,
        "is_founder_spaced": False,
        "doc_type": "standard",
        "chapters": {
            "1": "适用范围",
            "2": "规范性引用文件",
            "3": "术语和定义",
            "4": "一般要求",
            "5": "信息公开流程及要求",
            "6": "信息公开检验信息",
            "7": "污染控制技术信息",
            "8": "环保信息随车清单",
            "9": "其他要求",
            "10": "标准实施",
        },
        "system_tags": ["emission_obd_remote_env", "environmental_info_disclosure"],
    },
    {
        "doc_index": 10,
        "pdf_filename": "JTT 1524-2024营运车辆全景环视系统技术要求和试验方法.pdf",
        "clean_filename": "JTT_1524-2024.pdf",
        "standard_code": "JT/T 1524-2024",
        "agency": "JTT",
        "std_family": "JTT_1524",
        "family_code": "JT/T 1524",
        "edition": "2024",
        "title_cn": "营运车辆全景环视系统技术要求和试验方法",
        "title_en": "Technical requirements and test methods for around view monitoring system of commercial vehicle",
        "publish_date": "2024-09-25",
        "effective_date": "2025-04-01",
        "supersedes": [],
        "authorities": ["MOT"],
        "foreword_pages": (3, 3),
        "body_start_page": 4,
        "is_founder_split": False,
        "is_founder_spaced": True,
        "doc_type": "standard",
        "chapters": {
            "1": "范围",
            "2": "规范性引用文件",
            "3": "术语和定义、缩略语",
            "4": "功能要求",
            "5": "性能要求",
            "6": "安装要求",
            "7": "试验方法",
        },
        "system_tags": ["driver_visibility", "adas_icv_edr", "commercial_vehicle_homologation"],
    },
    {
        "doc_index": 11,
        "pdf_filename": "JTT719-2025营运货车燃料消耗量限值及测量方法.pdf",
        "clean_filename": "JTT_719-2025.pdf",
        "standard_code": "JT/T 719-2025",
        "agency": "JTT",
        "std_family": "JTT_719",
        "family_code": "JT/T 719",
        "edition": "2025",
        "title_cn": "营运货车燃料消耗量限值及测量方法",
        "title_en": "Limits and measurement methods of fuel consumption for commercial vehicle for cargos transportation",
        "publish_date": "2025-03-27",
        "effective_date": "2025-10-01",
        "supersedes": ["JT/T 719-2016"],
        "authorities": ["MOT"],
        "foreword_pages": (3, 3),
        "body_start_page": 4,
        "is_founder_split": False,
        "is_founder_spaced": True,
        "doc_type": "standard",
        "chapters": {
            "1": "范围",
            "2": "规范性引用文件",
            "3": "术语和定义",
            "4": "燃料消耗量限值",
            "5": "测量方法",
        },
        "system_tags": ["fuel_consumption_co2", "commercial_vehicle_homologation"],
    },
]


def normalize_chem_and_units(text: str) -> str:
    """修复化学分子式下标、科学计数法上标及物理单位上下标"""
    s = text
    # 修复方正书版 10\n3 / 1011 / 1012
    sup_map = {"2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "11": "¹¹", "12": "¹²"}
    s = re.sub(
        r"(\d+(?:\.\d+)?\s*×\s*10)\s*\n?\s*(11|12|[2-6])\b",
        lambda m: m.group(1).replace(" ", "") + sup_map[m.group(2)],
        s,
    )
    s = re.sub(r"\b10\s*\n?\s*3\s*/\s*W\b", "10³ / W", s)
    # 物理面积/体积/加速度单位上下标
    s = re.sub(r"(m/s|kg/m|mm|cm|m)\s*\n?\s*2\b", r"\1²", s)
    s = re.sub(r"(#/cm|mg/m|g/m|kg/m|cm|mm|m)\s*\n?\s*3\b", r"\1³", s)
    # 常见排放法规化学分子式下标美化（不影响代码/协议字段）
    chem_replacements = [
        (r"\bCO\s*\n?\s*2\b", "CO₂"),
        (r"\bNO\s*\n?\s*2\b", "NO₂"),
        (r"\bNO\s*\n?\s*x\b", "NOₓ"),
        (r"\bCH\s*\n?\s*4\b", "CH₄"),
        (r"\bH\s*\n?\s*2O\b", "H₂O"),
        (r"\bSO\s*\n?\s*2\b", "SO₂"),
        (r"\bNH\s*\n?\s*3\b", "NH₃"),
        (r"\bH\s*\n?\s*2S\b", "H₂S"),
        (r"\bN\s*\n?\s*2O\b", "N₂O"),
        (r"\bC\s*3H\s*8\b", "C₃H₈"),
        (r"\bC\s*6H\s*14\b", "C₆H₁₄"),
    ]
    for pat, repl in chem_replacements:
        s = re.sub(pat, repl, s)
    return s


def normalize_founder_typography(text: str, is_split: bool = False, is_spaced: bool = False) -> str:
    s = text.replace("\u3000", " ").replace("\u2005", " ").replace("\xa0", " ")
    # 缝合 HJ1350 等标准中被拆成三行的 "附\n录\nA" 或 "附\n件\nBA" 及 "前\n言"
    s = re.sub(r"(?m)^[ \t]*附\s*\n?\s*([录件])\s*\n?\s*([A-Z]{1,2})\b", r"附\1\2", s)
    s = re.sub(r"(?m)^[ \t]*前\s*\n?\s*言[ \t]*$", "前言", s)

    if is_split:
        prev = None
        while prev != s:
            prev = s
            s = re.sub(r"(\d+)\.\s*\n\s*(\d+)", r"\1.\2", s)
        s = re.sub(r"GB\s*/\s*T\s*(?=\d)", "GB/T ", s)
        s = re.sub(r"\b(GB|HJ|JT|GA)(?=\d)", r"\1 ", s)

    if is_spaced:
        prev = None
        while prev != s:
            prev = s
            s = re.sub(r"(\d+)\.\s+(\d+)", r"\1.\2", s)
        s = re.sub(r"\b([A-Z]{1,2})\.\s+(\d+)", r"\1.\2", s)
        s = re.sub(r"表\s*([A-Z]?\.\d+|\d+)", r"表\1", s)
        s = re.sub(r"\b(GB|JT|QC|HJ|GA)\s*/\s*T\b", r"\1/T", s)
        s = re.sub(r"\b(GB/T|JT/T|QC/T|HJ/T|GB|JT|HJ|GA)(?=\d)", r"\1 ", s)
        s = re.sub(r"L/\s*100\s*km", "L/100 km", s)
        s = re.sub(r"L/\s*\(t·100\s*km\)", "L/(t·100 km)", s)
        s = re.sub(r"km/\s*h", "km/h", s)
        s = re.sub(r"r/\s*min", "r/min", s)

    return normalize_chem_and_units(s)


def clean_cell_text(text: str | None, is_split: bool = False, is_spaced: bool = False) -> str:
    if text is None:
        return ""
    s = text.strip()
    if not s:
        return ""
    s = normalize_founder_typography(s, is_split=is_split, is_spaced=is_spaced)

    # 修复 GB 30510-2024 表格单元格内角标倒置 (如 "a\n10.6" -> "10.6ᵃ")
    s = re.sub(r"^([a-d])\s*\n\s*(\d+(?:\.\d+)?)$", r"\2^\1^", s)
    s = re.sub(r"^(\d+(?:\.\d+)?)\s*\n\s*([a-d])$", r"\1^\2^", s)
    # 修复 JT/T 719-2025 表格第一列斜体变量 T 基线偏移 (如 "T\n3500< ≤4500" 或 "T\nc\n18000< ≤25000" -> "18000 < T ≤ 25000ᶜ")
    s = re.sub(r"^T\s*\n\s*([a-d])\s*\n\s*(\d[\d\s]*?)\s*<\s*≤\s*(\d[\d\s]*)$", r"\2 < T ≤ \3^\1^", s)
    s = re.sub(r"^T\s*\n\s*(\d[\d\s]*?)\s*<\s*≤\s*(\d[\d\s]*.*)$", r"\1 < T ≤ \2", s)
    s = re.sub(r"^T\s*\n\s*≤\s*(\d[\d\s]*.*)$", r"T ≤ \1", s)
    # 修复 Word/PDF 表格单元格中下标错位到括号后的化学式 (如 "水（H O）\n2" -> "水（H₂O）", "氨（NH ）\n3" -> "氨（NH₃）")
    s = re.sub(r"H\s*O\s*([）\)])\s*\n?\s*2", r"H₂O\1", s)
    s = re.sub(r"H\s*S\s*(计[）\)])\s*\n?\s*2", r"H₂S\1", s)
    s = re.sub(r"NH\s*([）\)])\s*\n?\s*3", r"NH₃\1", s)
    s = re.sub(r"(CO|O|N|H)\s*([）\)])\s*\n?\s*2", r"\1₂\2", s)
    s = re.sub(r"NO\s*([^\n]{1,10}?)\s*\n?\s*x\b", r"NOₓ\1", s)
    s = re.sub(r"CO\s*([^\n]{1,14}?)[,，]?\s*\n?\s*2\b", r"CO₂\1", s)

    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    if not lines:
        return ""

    def fmt_sup(txt_escaped: str) -> str:
        return re.sub(r"\^([a-d])\^", r"<sup>\1</sup>", txt_escaped)

    out_parts = [fmt_sup(html.escape(lines[0]))]
    for ln in lines[1:]:
        esc = fmt_sup(html.escape(ln))
        if re.match(r"^([a-g]\s+|注\d*[：:]|[—\-―]{1,2}|\(\d+\)|（\d+）|\d+[)）:]|\d+：)", ln):
            out_parts.append("<br/>" + esc)
        else:
            if re.search(r"[A-Za-z0-9]$", out_parts[-1]) and re.match(r"^[A-Za-z0-9]", esc):
                out_parts[-1] += " " + esc
            else:
                out_parts[-1] += esc
    return "".join(out_parts)


def prune_empty_columns(rows: list[list[str | None]]) -> list[list[str | None]]:
    """剔除 pdfplumber 因无线表对齐产生的全空虚拟列，保留真实列结构"""
    if not rows:
        return []
    num_cols = max(len(r) for r in rows)
    norm = [list(r) + [None] * (num_cols - len(r)) for r in rows]
    keep_cols = []
    for c in range(num_cols):
        if any(norm[r][c] is not None and str(norm[r][c]).strip() != "" for r in range(len(norm))):
            keep_cols.append(c)
    if not keep_cols:
        return []
    if len(keep_cols) == num_cols:
        return norm
    return [[norm[r][c] for c in keep_cols] for r in range(len(norm))]


def grid_to_html_table(rows: list[list[str | None]], is_split: bool = False, is_spaced: bool = False) -> str:
    pruned = prune_empty_columns(rows)
    if not pruned or len(pruned) < 2:
        return ""
    num_rows = len(pruned)
    num_cols = max(len(r) for r in pruned)
    if num_cols < 2:
        return ""
    norm_rows = [list(r) + [None] * (num_cols - len(r)) for r in pruned]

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
            elif c >= 2 and norm_rows[r][c - 1] is not None and (r == 0 or norm_rows[r - 1][c] is None):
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
            cell_html = clean_cell_text(norm_rows[r][c], is_split=is_split, is_spaced=is_spaced)
            html_lines.append(f"    <{tag}{attr_str}>{cell_html}</{tag}>")
        html_lines.append("  </tr>")
    html_lines.append("</table>")
    return "\n".join(html_lines)


def is_header_or_footer_block(btxt: str, y0: float, y1: float, page_h: float) -> bool:
    s = btxt.strip()
    if not s:
        return True
    # 顶部页眉区 (y1 <= 88 pt) 或底部页脚区 (y0 >= page_h - 88 pt)
    in_top_margin = y1 <= 88.0
    in_bot_margin = y0 >= (page_h - 88.0)
    if not (in_top_margin or in_bot_margin):
        return False

    flat = re.sub(r"\s+", " ", s)
    # 标准号页眉/页脚（如 GA 801—2019, GB30510—2024, HJ 1239.1—2021, JT/ T 1524—2024）
    if re.match(r"^(GA|GB|HJ|JT)\s*/?\s*T?\s*\d+(?:\.\d+)?[—\-]\d{4}(?:\s+[iIvVxXⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ\d]{1,3})?$", flat):
        return True
    # 独立罗马数字或阿拉伯页码（含 JT/T 竖排拆行页码如 "5\n1"）
    if re.match(r"^[iIvVxXⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ\d\s]{1,5}$", s):
        return True
    return False


def extract_page_tables(pl_page) -> list[tuple[tuple[float, float, float, float], list[list[str | None]]]]:
    """提取单页所有合法二维表格及其物理 bbox，剔除流程图是/否伪框、单列框和嵌套子框"""
    candidates = []
    for ft in pl_page.find_tables():
        x0, y0, x1, y1 = ft.bbox
        if (x1 - x0) < 120.0 or (y1 - y0) < 20.0:
            continue
        raw_t = ft.extract()
        if not raw_t:
            continue
        pruned_t = prune_empty_columns(raw_t)
        rows = len(pruned_t)
        cols = max((len(r) for r in pruned_t), default=0)
        non_empty = sum(1 for r in pruned_t for c in r if c is not None and str(c).strip() != "")
        if rows >= 2 and cols >= 2 and non_empty >= 3:
            candidates.append(((x0, y0, x1, y1), pruned_t))

    # 剔除完全被外层大表格包含的嵌套小框
    kept = []
    for i, (bb_a, t_a) in enumerate(candidates):
        is_nested = False
        for j, (bb_b, _) in enumerate(candidates):
            if i == j:
                continue
            if (
                bb_b[0] - 2.0 <= bb_a[0]
                and bb_b[1] - 2.0 <= bb_a[1]
                and bb_a[2] <= bb_b[2] + 2.0
                and bb_a[3] <= bb_b[3] + 2.0
                and (bb_b[2] - bb_b[0]) * (bb_b[3] - bb_b[1]) > (bb_a[2] - bb_a[0]) * (bb_a[3] - bb_a[1])
            ):
                is_nested = True
                break
        if not is_nested:
            kept.append((bb_a, t_a))

    kept.sort(key=lambda item: (item[0][1], item[0][0]))
    return kept


def repair_document_formulas(text: str, std_family: str) -> str:
    """对 GB 30510-2024、JT/T 719-2025、JT/T 1524-2024 等重点标准中的数学公式进行原位 LaTeX 还原"""
    out = text
    if std_family == "GB_30510":
        out = re.sub(
            r"R\s*CO[₂2]\s*=\s*K\s*CO[₂2]\s*×\s*FCL\s*/\s*100\s*[…\.]{2,}\s*\(\s*1\s*\)",
            lambda _: "$$\nR_{\\mathrm{CO_2}} = K_{\\mathrm{CO_2}} \\times \\mathrm{FCL} / 100 \\tag{1}\n$$",
            out,
        )
    elif std_family == "JTT_1524":
        out = re.sub(
            r"(?:Δd\s*=\s*)?\(Δx\)\s*2\s*\+\s*\(Δy\)\s*2\s*[…\.]{2,}\s*\(\s*1\s*\)(?:\s*Δd\s*=)?",
            lambda _: "\n\n$$\n\\Delta d = \\sqrt{(\\Delta x)^2 + (\\Delta y)^2} \\tag{1}\n$$\n\n",
            out,
        )
    elif std_family == "JTT_719":
        # 公式 (1) ~ (9) 原位修复（兼容 y0 块排序导致的分子/等号/分母重排）
        out = re.sub(
            r"n\s*∑\s*i\s*=\s*1\s*\(vui\s*×\s*kui\s*×\s*Qui\)\s*Qu\s*=\s*[…\.]{2,}\s*\(\s*1\s*\)\s*n\s*∑\s*i\s*=\s*1\s*\(vui\s*×\s*kui\)",
            lambda _: "$$\nQ_u = \\frac{\\sum_{i=1}^{n} (v_{ui} \\times k_{ui} \\times Q_{ui})}{\\sum_{i=1}^{n} (v_{ui} \\times k_{ui})} \\tag{1}\n$$",
            out,
            flags=re.DOTALL,
        )
        out = re.sub(
            r"Qa\s*=\s*Qas\s*[…\.]{2,}\s*\(\s*2\s*\)",
            lambda _: "$$\nQ_a = Q_{as} \\tag{2}\n$$",
            out,
        )
        out = re.sub(
            r"p\s*∑\s*j\s*=\s*1\s*\(Qaj\s*/\s*Saj\)\s*Qas\s*=\s*100\s*×\s*p\s*[…\.]{2,}\s*\(\s*3\s*\)",
            lambda _: "$$\nQ_{as} = 100 \\times \\frac{\\sum_{j=1}^{p} (Q_{aj} / S_{aj})}{p} \\tag{3}\n$$",
            out,
            flags=re.DOTALL,
        )
        out = re.sub(
            r"Ql\s*=\s*Qld\s*[…\.]{2,}\s*\(\s*4\s*\)",
            lambda _: "$$\nQ_l = Q_{ld} \\tag{4}\n$$",
            out,
        )
        out = re.sub(
            r"p\s*∑\s*k\s*=\s*1\s*\(Qdk\s*/\s*Tdk\)\s*Qld\s*=\s*3\.6\s*×\s*p\s*[…\.]{2,}\s*\(\s*5\s*\)",
            lambda _: "$$\nQ_{ld} = 3.6 \\times \\frac{\\sum_{k=1}^{p} (Q_{dk} / T_{dk})}{p} \\tag{5}\n$$",
            out,
            flags=re.DOTALL,
        )
        out = re.sub(
            r"n\s*i\s*=\s*1\s*Vui\s*×\s*kui.*?3\.6\s*×\s*\(Sa\s*/\s*Ta\)\s*×\s*ka\s*∑?\s*[…\.]{2,}\s*\(\s*6\s*\)",
            lambda _: "$$\nQ = \\frac{Q_u \\times \\left(\\sum_{i=1}^{n} V_{ui} \\times k_{ui}\\right) \\times k_u + Q_a \\times 3.6 \\times (S_a / T_a) \\times k_a + 100 \\times Q_l \\times k_l}{\\left(\\sum_{i=1}^{n} V_{ui} \\times k_{ui}\\right) \\times k_u + 3.6 \\times (S_a / T_a) \\times k_a} \\tag{6}\n$$",
            out,
            flags=re.DOTALL,
        )
        out = re.sub(
            r"p\s*∑\s*j\s*=\s*1\s*Saj\s*Sa\s*=\s*p\s*[…\.]{2,}\s*\(\s*7\s*\)\s*p\s*∑\s*j\s*=\s*1\s*Taj\s*Ta\s*=\s*p\s*[…\.]{2,}\s*\(\s*8\s*\)",
            lambda _: "$$\nS_a = \\frac{\\sum_{j=1}^{p} S_{aj}}{p} \\tag{7}\n$$\n\n$$\nT_a = \\frac{\\sum_{j=1}^{p} T_{aj}}{p} \\tag{8}\n$$",
            out,
            flags=re.DOTALL,
        )
        out = re.sub(
            r"Q[′']\s*=\s*Q\s*×\s*10[³3]\s*/\s*W\s*[…\.]{2,}\s*\(\s*9\s*\)",
            lambda _: "$$\nQ' = Q \\times 10^3 / W \\tag{9}\n$$",
            out,
        )

    # 通用带编号单行公式美化：匹配 "XXXX ……（A.1）" 或 "XXXX ...... (B.2)"
    out = re.sub(
        r"(?m)^([^\n<>|$]{3,80}?)\s*[…\.]{4,}\s*[（\(]\s*([A-Z]{0,2}\.?\d+)\s*[）\)]\s*$",
        r"$$\n\1 \\tag{\2}\n$$",
        out,
    )
    return out


def extract_page_stream(
    pdf_path: Path,
    start_page_1idx: int,
    end_page_1idx: int | None = None,
    is_split: bool = False,
    is_spaced: bool = False,
) -> list[dict]:
    """
    按物理页码和垂直坐标 y0 顺序提取页面文本行与二维表格对象流：
    返回元素列表：
      - {"type": "line", "text": str, "page": int}
      - {"type": "table", "rows": list[list[str|None]], "page": int}
    并自动合并跨页续表！
    """
    doc = pymupdf.open(str(pdf_path))
    max_p = min(end_page_1idx, len(doc)) if end_page_1idx else len(doc)
    stream: list[dict] = []

    with pdfplumber.open(str(pdf_path)) as pl_pdf:
        for p_idx in range(start_page_1idx - 1, max_p):
            page_no = p_idx + 1
            m_page = doc[p_idx]
            page_h = m_page.rect.height
            pl_page = pl_pdf.pages[p_idx]

            tbl_items = extract_page_tables(pl_page)
            tbl_bboxes = [bb for bb, _ in tbl_items]

            events = []
            for bb, t_rows in tbl_items:
                events.append((bb[1], 1, "table", t_rows))

            for b in m_page.get_text("blocks"):
                x0, y0, x1, y1, btxt, bno, btype = b
                if btype != 0 or not btxt.strip():
                    continue
                if is_header_or_footer_block(btxt, y0, y1, page_h):
                    continue
                # 检查文本块是否落在任一二维表格 bbox 内部
                y_mid = (y0 + y1) / 2.0
                x_mid = (x0 + x1) / 2.0
                in_tbl = any(
                    (tb[1] - 3.0) <= y_mid <= (tb[3] + 3.0) and (tb[0] - 8.0) <= x_mid <= (tb[2] + 8.0)
                    for tb in tbl_bboxes
                )
                if in_tbl:
                    continue

                norm_btxt = normalize_founder_typography(btxt, is_split=is_split, is_spaced=is_spaced)
                events.append((y0, 0, "text", norm_btxt))

            events.sort(key=lambda e: (e[0], e[1]))

            # 先将相邻的独立条款号行与紧随其后的标题行缝合（如 HJ 1350 的 "1\n适用范围"、"3.1\n机动车环保信息公开"）
            page_raw_items = []
            for _, _, etype, payload in events:
                if etype == "table":
                    page_raw_items.append({"type": "table", "rows": payload, "page": page_no})
                else:
                    for ln in payload.splitlines():
                        s = ln.strip()
                        if s:
                            page_raw_items.append({"type": "line", "text": s, "page": page_no})

            idx = 0
            while idx < len(page_raw_items):
                item = page_raw_items[idx]
                if item["type"] == "line":
                    s = item["text"]
                    # 若当前行仅有一个条款号/章号/附录号（如 "1", "3.1", "A.1", "附录A"），且下一行是文本行
                    if (
                        idx + 1 < len(page_raw_items)
                        and page_raw_items[idx + 1]["type"] == "line"
                        and re.match(
                            r"^([1-9]\d?(?:\.\d+){1,5}|[A-Z]{1,2}(?:\.\d+){1,5}|附[录件][A-Z]{1,2}|[1-9]|10|11)$",
                            s,
                        )
                    ):
                        nxt = page_raw_items[idx + 1]["text"]
                        # 若是顶层纯数字 1~11，仅当下一行是短标题（如 "适用范围"、"项目背景"）且非列表/公式时缝合
                        if re.match(r"^([1-9]|10|11)$", s):
                            if len(nxt) <= 22 and not re.match(r"^(\d|[a-z][)）]|[—\-―])", nxt):
                                stream.append({"type": "line", "text": f"{s} {nxt}", "page": page_no})
                                idx += 2
                                continue
                        else:
                            stream.append({"type": "line", "text": f"{s} {nxt}", "page": page_no})
                            idx += 2
                            continue
                stream.append(item)
                idx += 1

    # 合并跨页续表：若两个 table 之间仅有空行或 "表...（续）" / "（续）"，或表头完全相同且中间无新章节/条款，则合并
    merged_stream: list[dict] = []
    i = 0
    while i < len(stream):
        curr = stream[i]
        if curr["type"] == "line" and re.match(r"^表?\s*[A-Z0-9\.]*[^\n]*[（(]续[)）]$", curr["text"]):
            i += 1
            continue
        if (
            curr["type"] == "table"
            and merged_stream
            and merged_stream[-1]["type"] == "table"
        ):
            prev_rows = merged_stream[-1]["rows"]
            curr_rows = curr["rows"]
            if prev_rows and curr_rows and len(prev_rows[0]) == len(curr_rows[0]):
                if curr_rows[0] == prev_rows[0]:
                    merged_stream[-1]["rows"] = prev_rows + curr_rows[1:]
                else:
                    merged_stream[-1]["rows"] = prev_rows + curr_rows
                i += 1
                continue
        merged_stream.append(curr)
        i += 1

    return merged_stream


def is_valid_next_clause_id(current_id: str, cand_id: str, existing_clauses: set[str]) -> bool:
    if cand_id in existing_clauses:
        return False
    # 支持标准数字条款 (如 4.1 -> 4.1.1 -> 4.1.2 -> 4.2) 和附录条款 (如 A.1 -> A.1.1 -> AA.1)
    m_cur = re.match(r"^([A-Z]{1,2}|\d+)\.(.+)$", current_id)
    m_cand = re.match(r"^([A-Z]{1,2}|\d+)\.(.+)$", cand_id)
    if current_id.isdigit() or re.match(r"^附[录件][A-Z]{1,2}$", current_id):
        root_prefix = current_id.replace("附录", "").replace("附件", "")
        if m_cand and m_cand.group(1) == root_prefix:
            try:
                sub_parts = [int(x) for x in m_cand.group(2).split(".")]
                return all(x == 1 for x in sub_parts)
            except ValueError:
                return False
        return False

    if not m_cur or not m_cand:
        return False
    if m_cur.group(1) != m_cand.group(1):
        return False
    try:
        cur_parts = [int(x) for x in m_cur.group(2).split(".")]
        cand_parts = [int(x) for x in m_cand.group(2).split(".")]
    except ValueError:
        return False

    if len(cand_parts) == len(cur_parts) + 1 and cand_parts[:-1] == cur_parts and cand_parts[-1] == 1:
        return True

    max_k = min(len(cur_parts), len(cand_parts))
    for k in range(1, max_k + 1):
        if cand_parts[: k - 1] == cur_parts[: k - 1] and cand_parts[k - 1] == cur_parts[k - 1] + 1:
            if all(x == 1 for x in cand_parts[k:]):
                return True
    return False


def extract_citations_and_standards(text: str, self_family_code: str) -> tuple[list[str], list[dict]]:
    ext_pattern = re.compile(
        r"(?<![A-Za-z0-9])((?:GB/T|GB|GA/T|GA|HJ/T|HJ|JT/T|JT|QC/T|XF|ISO|IEC|SAE\s*J|GM/T)\s*\d+(?:\.\d+)?(?:[—\-]\d{4})?)"
    )
    cited_stds = []
    citations = []
    seen = set()
    self_num = re.sub(r"[^0-9.]", "", self_family_code)
    for m in ext_pattern.finditer(text):
        code = re.sub(r"\s+", " ", m.group(1).strip())
        code = re.sub(r"^(GB/T|GB|GA/T|GA|HJ/T|HJ|JT/T|JT|QC/T|XF|ISO|IEC|GM/T)\s*(\d)", r"\1 \2", code)
        if self_num and self_num in code and self_family_code.split()[0] in code:
            continue
        if code not in seen:
            seen.add(code)
            cited_stds.append(code)
            citations.append({
                "target_family_code": re.split(r"[—\-]", code)[0].strip(),
                "target_clause_id": code,
                "relation_type": "cites_standard",
            })
    return cited_stds, citations


def infer_modality(text: str, chapter: str) -> str:
    if chapter == "3":
        return "definition"
    if any(k in text for k in ("不应", "不得", "严禁", "禁止", "不准许")):
        return "prohibition"
    if any(k in text for k in ("应", "必须")):
        return "must_shall"
    if "宜" in text:
        return "should"
    if "可" in text:
        return "may"
    return "informative"


def infer_vehicles(text: str) -> list[str]:
    mapping = [
        ("乘用车", "M1/乘用车"),
        ("M1", "M1/乘用车"),
        ("城市客车", "城市客车"),
        ("普通客车", "M2_M3/客车"),
        ("客车", "M2_M3/客车"),
        ("校车", "校车"),
        ("自卸汽车", "自卸汽车"),
        ("混凝土搅拌运输车", "混凝土搅拌运输车"),
        ("半挂牵引车", "半挂牵引车"),
        ("牵引货车", "牵引货车"),
        ("营运货车", "N/营运货车"),
        ("货车", "N/货车"),
        ("危险货物", "危险货物运输车"),
        ("专项作业车", "专项作业车"),
        ("挂车", "O/挂车"),
        ("摩托车", "L/摩托车"),
        ("三轮汽车", "三轮汽车"),
        ("重型", "重型车"),
        ("轻型", "轻型车"),
    ]
    found = []
    for kw, label in mapping:
        if kw in text and label not in found:
            found.append(label)
    return found if found else ["ALL/适用车辆"]


def infer_powertrains(text: str) -> list[str]:
    mapping = [
        ("氢燃料", "H2_ICE"),
        ("纯电动", "BEV"),
        ("插电式混合动力", "PHEV"),
        ("混合动力", "HEV"),
        ("燃料电池", "FCV"),
        ("双燃料", "DUAL_FUEL"),
        ("两用燃料", "BI_FUEL"),
        ("天然气", "NG"),
        ("液化石油气", "LPG"),
        ("气体燃料", "GAS"),
        ("甲醇", "METHANOL"),
        ("柴油", "DIESEL"),
        ("压燃式", "DIESEL"),
        ("汽油", "GASOLINE"),
        ("点燃式", "SPARK_IGNITION"),
    ]
    found = []
    for kw, label in mapping:
        if kw in text and label not in found:
            found.append(label)
    return found if found else ["ALL"]


def unwrap_items_to_markdown(items: list[dict], std_family: str, is_split: bool, is_spaced: bool, is_ch2: bool = False) -> tuple[str, int]:
    """将条款内部的文本行与表格对象交织渲染为纯净 Markdown + HTML <table>"""
    blocks: list[str] = []
    tables_count = 0

    new_para_re = re.compile(
        r"^("
        r"[a-z]{1,2}[)）]|"
        r"\d+[)）]|"
        r"[（\(]\d+[）\)]|"
        r"[（\(][A-Za-z][）\)]|"
        r"[—\-―]{1,3}|"
        r"注\s*\d*\s*[：:]|"
        r"表\s*[A-Z0-9\.]+\s*|"
        r"图\s*[A-Z0-9\.]+\s*|"
        r"式中[：:]|"
        r"[A-Za-z0-9α-ωΑ-ΩΔ\s′'、]{1,15}[—\-―]{2,3}|"
        r"[a-d]\s+对于|"
        r"[a-d]\s+包括|"
        r"[a-d]\s+最大|"
        r"[a-d]\s+仅对应"
        r")"
    )

    for it in items:
        if it["type"] == "table":
            html_tbl = grid_to_html_table(it["rows"], is_split=is_split, is_spaced=is_spaced)
            if html_tbl:
                blocks.append("\n" + html_tbl + "\n")
                tables_count += 1
            continue

        s = it["text"].strip()
        if not s:
            continue

        if is_ch2:
            if not blocks:
                blocks.append(s)
            elif re.match(r"^(下列|本标准引用|凡是)", s):
                blocks.append(s)
            elif re.match(r"^(GB|GA|HJ|JT|QC|XF|ISO|IEC|SAE|GM|机动车登记规定)\b", s):
                blocks.append(f"- {s}")
            else:
                blocks[-1] += " " + s if re.match(r"^[A-Za-z0-9]", s) else s
            continue

        if not blocks:
            blocks.append(s)
            continue

        prev = blocks[-1]
        if prev.endswith("</table>\n"):
            blocks.append(s)
            continue

        prev_unclosed = (prev.count("（") > prev.count("）")) or (prev.count("(") > prev.count(")"))
        if (not prev_unclosed and new_para_re.match(s)) or prev.endswith(("。", "：", ":")):
            blocks.append(s)
        else:
            if re.search(r"[A-Za-z0-9]$", prev) and re.match(r"^[A-Za-z0-9]", s):
                blocks[-1] = prev + " " + s
            else:
                blocks[-1] = prev + s

    joined = "\n\n".join(b.strip() for b in blocks if b.strip())
    joined = repair_document_formulas(joined, std_family=std_family)
    return joined, tables_count


def extract_title_and_body(cid: str, items: list[dict], chapters_map: dict[str, str]) -> tuple[str, list[dict]]:
    if not items:
        return chapters_map.get(cid, ""), []
    if items[0]["type"] != "line":
        return chapters_map.get(cid, ""), items

    first_ln = items[0]["text"].strip()
    if cid in chapters_map:
        ch_title = chapters_map[cid]
        # 剥离首行的 "1 范围"
        if re.match(rf"^{re.escape(cid)}\s+{re.escape(ch_title[:4])}", first_ln):
            return ch_title, items[1:]
        return ch_title, items

    # 附录或子附件
    if cid.startswith(("附录", "附件")):
        title_parts = [first_ln]
        rest_idx = 1
        while rest_idx < min(3, len(items)) and items[rest_idx]["type"] == "line":
            ln = items[rest_idx]["text"].strip()
            if re.match(r"^[（\(](规范性|资料性)[附录]*[）\)]", ln) or len(ln) <= 28:
                title_parts.append(ln)
                rest_idx += 1
            else:
                break
        return " ".join(title_parts), items[rest_idx:]

    # 普通条款：检查首行是否为短标题（如 "4.1 注册登记" 或术语定义）
    if len(first_ln) <= 32 and not any(p in first_ln for p in ("。", "；", "：", ":")):
        if len(items) == 1 or not re.search(r"(应|不应|不得|符合|满足|按|当|若)", first_ln):
            return first_ln, items[1:]

    return "", items


def parse_standard_document(spec: dict) -> tuple[list[dict], str]:
    pdf_path = INBOX_DIR / spec["pdf_filename"]
    is_split = spec["is_founder_split"]
    is_spaced = spec["is_founder_spaced"]
    chapters_map = spec["chapters"]
    std_family = spec["std_family"]
    family_code = spec["family_code"]

    clauses_list: list[dict] = []

    # 1. 提取前言（如有）
    if spec["foreword_pages"]:
        fp_start, fp_end = spec["foreword_pages"]
        fw_stream = extract_page_stream(pdf_path, fp_start, fp_end, is_split=is_split, is_spaced=is_spaced)
        fw_items = [
            it for it in fw_stream
            if not (it["type"] == "line" and re.match(r"^前\s*言$", it["text"].strip()))
        ]
        fw_text, fw_tbls = unwrap_items_to_markdown(fw_items, std_family, is_split, is_spaced)
        cited_stds, citations = extract_citations_and_standards(fw_text, family_code)
        clauses_list.append({
            "clause_id": "前言",
            "title": "前言",
            "chapter": "前言",
            "parent_clause_id": None,
            "chapter_path": ["前言"],
            "page_start": fp_start,
            "tables_count": fw_tbls,
            "has_2d_table": fw_tbls > 0,
            "cited_standards": cited_stds,
            "citations": citations,
            "normative_modality": "informative",
            "applicable_vehicles": infer_vehicles(fw_text),
            "applicable_powertrains": infer_powertrains(fw_text),
            "system_tags": spec["system_tags"],
            "raw_text": f"## 前言\n\n{fw_text}",
        })

    # 2. 提取正文与附录对象流
    body_stream = extract_page_stream(
        pdf_path,
        spec["body_start_page"],
        None,
        is_split=is_split,
        is_spaced=is_spaced,
    )

    current_chapter = "1"
    current_id = "1"
    current_page = spec["body_start_page"]
    current_items: list[dict] = []
    existing_ids: set[str] = set()

    clause_re = re.compile(r"^([1-9]\d?(?:\.\d+){1,5}|[A-Z]{1,2}(?:\.\d+){1,5})(?:\s+(.*))?$")
    appendix_re = re.compile(r"^(附[录件][A-Z]{1,2})(?:\s*(.*))?$")

    def flush_clause():
        nonlocal current_id, current_items, current_page
        if not current_id or not current_items:
            return
        existing_ids.add(current_id)
        title, body_items = extract_title_and_body(current_id, current_items, chapters_map)
        is_ch2 = current_id == "2"
        body_md, tbl_cnt = unwrap_items_to_markdown(
            body_items, std_family, is_split, is_spaced, is_ch2=is_ch2
        )

        depth = len(current_id.split("."))
        hashes = "##" if depth == 1 else ("###" if depth == 2 else "####")
        heading_line = f"{hashes} {current_id} {title}".strip() if title else f"**{current_id}**"
        if title:
            full_raw = f"{heading_line}\n\n{body_md}".strip() if body_md else heading_line
        else:
            full_raw = f"**{current_id}** {body_md}".strip()

        parts = current_id.split(".")
        parent_id = ".".join(parts[:-1]) if len(parts) > 1 else None
        ch_root = parts[0]
        ch_label = f"{ch_root} {chapters_map[ch_root]}" if ch_root in chapters_map else ch_root
        chapter_path = [ch_label]
        if title and current_id != ch_root:
            chapter_path.append(f"{current_id} {title}")

        cited_stds, citations = extract_citations_and_standards(full_raw, family_code)
        clauses_list.append({
            "clause_id": current_id,
            "title": title,
            "chapter": ch_root,
            "parent_clause_id": parent_id,
            "chapter_path": chapter_path,
            "page_start": current_page,
            "tables_count": tbl_cnt,
            "has_2d_table": tbl_cnt > 0,
            "cited_standards": cited_stds,
            "citations": citations,
            "normative_modality": infer_modality(full_raw, ch_root),
            "applicable_vehicles": infer_vehicles(full_raw),
            "applicable_powertrains": infer_powertrains(full_raw),
            "system_tags": spec["system_tags"],
            "raw_text": full_raw,
        })

    for item in body_stream:
        if item["type"] == "table":
            current_items.append(item)
            continue

        s = item["text"].strip()
        p_no = item["page"]

        # 忽略正文第 1 页顶部的重复标准名称标题行
        if current_id == "1" and not current_items and s.replace(" ", "") in spec["title_cn"].replace(" ", ""):
            continue

        # 检测顶层章标题 (如 "1 范围", "2 规范性引用文件", ..., "7 同一型式判定1)")
        matched_ch = None
        for ch_k, ch_v in chapters_map.items():
            if re.match(rf"^{re.escape(ch_k)}\s+{re.escape(ch_v[:3])}[\u4e00-\u9fa5（()）、0-9\s]*$", s):
                matched_ch = ch_k
                break
        if matched_ch and matched_ch not in existing_ids:
            if current_items:
                flush_clause()
            current_chapter = matched_ch
            current_id = matched_ch
            current_page = p_no
            current_items = [item]
            continue

        # 检测附录或子附件标题 (如 "附录A", "附件BA")
        m_app = appendix_re.match(s)
        if m_app:
            app_id = m_app.group(1)
            if app_id not in existing_ids and "。" not in s and "，" not in s and len(s) <= 42:
                flush_clause()
                current_chapter = app_id
                current_id = app_id
                current_page = p_no
                current_items = [item]
                continue

        # 检测参考文献
        if re.match(r"^参\s*考\s*文\s*献$", s) and "参考文献" not in existing_ids:
            flush_clause()
            current_chapter = "参考文献"
            current_id = "参考文献"
            current_page = p_no
            current_items = [item]
            continue

        # 检测子条款号 (如 4.1, 4.1.1, A.1, BA.1)
        m_cl = clause_re.match(s)
        if m_cl:
            cand_id = m_cl.group(1)
            rest = (m_cl.group(2) or "").strip()
            if (
                not re.match(r"^(km/h|m/s|mm|cm|m|kg|t|s|min|h|kPa|MPa|N|kW|V|A|°|%|L/|g/|mg/|μmol)\b", rest)
                and not re.match(r"^(?:(?:或|和|及|与|、|～|~)\s*[0-9A-Z]|的|规定|要求|倍)", rest)
                and is_valid_next_clause_id(current_id, cand_id, existing_ids)
            ):
                flush_clause()
                current_id = cand_id
                current_page = p_no
                current_items = [{"type": "line", "text": rest, "page": p_no}] if rest else []
                continue

        current_items.append(item)

    flush_clause()

    # 构建完整 document.md
    header_lines = [
        f"# {spec['standard_code']} 《{spec['title_cn']}》",
        "",
        f"- **英文名称**：{spec['title_en']}",
        f"- **标准代号**：`{spec['standard_code']}`",
        f"- **发布日期**：{spec['publish_date'] or '—'} | **实施日期**：{spec['effective_date'] or '—'}",
    ]
    if spec.get("supersedes"):
        header_lines.append(f"- **代替标准**：{', '.join(spec['supersedes'])}")
    header_lines.extend(["", "---", ""])

    body_sections = [c["raw_text"] for c in clauses_list]
    doc_md = "\n".join(header_lines) + "\n\n".join(body_sections) + "\n"
    return clauses_list, doc_md


def parse_amendment_document(spec: dict) -> tuple[list[dict], str]:
    """解析《GB 17691-2018 修改单（征求意见稿）》的 17 大修改项及对应目标条款"""
    pdf_path = INBOX_DIR / spec["pdf_filename"]
    stream = extract_page_stream(pdf_path, 1, None, is_split=False, is_spaced=False)

    sec_re = re.compile(r"^([一二三四五六七八九十]+)、\s*(.*)$")
    target_re = re.compile(
        r"^(?:“([^”]+)”(?:条|中)?(?:“[^”]+”|第“[^”]+”款|第二段后|第一段|第二段)?(?:修改为|增加)|增加(?:规范性引用文件)?“([^”]+)”)"
    )

    clauses_list: list[dict] = []
    current_sec = "总则"
    current_cid = "修改单说明"
    current_title = "修改单总说明"
    current_page = 1
    current_items: list[dict] = []
    seen_cids: dict[str, int] = {}

    def flush_amend_item():
        nonlocal current_cid, current_title, current_items, current_page
        if not current_items:
            return
        cid = current_cid
        if cid in seen_cids:
            seen_cids[cid] += 1
            cid = f"{cid}_{seen_cids[cid]}"
        else:
            seen_cids[cid] = 1

        body_md, tbl_cnt = unwrap_items_to_markdown(current_items, spec["std_family"], False, False)
        full_raw = f"### [{cid}] {current_title}\n\n{body_md}".strip()
        cited_stds, citations = extract_citations_and_standards(full_raw, spec["family_code"])
        clauses_list.append({
            "clause_id": cid,
            "title": current_title,
            "chapter": current_sec,
            "parent_clause_id": None,
            "chapter_path": [current_sec, f"{cid} {current_title}"],
            "page_start": current_page,
            "tables_count": tbl_cnt,
            "has_2d_table": tbl_cnt > 0,
            "cited_standards": cited_stds,
            "citations": citations,
            "normative_modality": infer_modality(full_raw, "4"),
            "applicable_vehicles": infer_vehicles(full_raw),
            "applicable_powertrains": infer_powertrains(full_raw),
            "system_tags": spec["system_tags"],
            "raw_text": full_raw,
        })

    for item in stream:
        if item["type"] == "table":
            current_items.append(item)
            continue
        s = item["text"].strip()
        p_no = item["page"]

        m_sec = sec_re.match(s)
        if m_sec:
            flush_amend_item()
            current_sec = s
            current_cid = f"第{m_sec.group(1)}项"
            current_title = s
            current_page = p_no
            current_items = []
            continue

        m_tgt = target_re.match(s)
        if m_tgt:
            flush_amend_item()
            raw_tgt = (m_tgt.group(1) or m_tgt.group(2) or "").strip()
            if "规范性引用文件" in s:
                current_cid = "2"
            else:
                # 提取干净的条款号（如 "（3.69）排放控制系统" -> "3.69", "1 适用范围" -> "1"）
                m_clean = re.search(r"([A-Z]{1,2}(?:\.\d+)+|\d+(?:\.\d+)*(?:-\d+(?:\.\d+)*)?|前言)", raw_tgt)
                current_cid = m_clean.group(1) if m_clean else raw_tgt
            current_title = s
            current_page = p_no
            current_items = [item]
            continue

        current_items.append(item)

    flush_amend_item()

    header_lines = [
        f"# {spec['standard_code']} 《{spec['title_cn']}》",
        "",
        f"- **关联主标准**：`GB 17691-2018`《重型柴油车污染物排放限值及测量方法（中国第六阶段）》",
        f"- **文稿阶段**：征求意见稿（2025年3月）",
        f"- **核心修订项**：新增氢燃料发动机（H₂-ICE）排放要求与基准燃料技术要求（表D.7）、新增软件标定识别码（CAL ID）与标定验证码（CVN）计算及备案要求（F.4.10 & F.8.3）、修改失效策略定义（3.10）、新增三元催化器贵金属（Pt/Pd/Rh）检测与生产一致性要求（6.6.3 & I.4.7，引用 HJ 509）、强化排放质保件月度故障率备案（6.7.5）、调整远程监控终端水平定位精度至 ≤5 m（Q.6.5，与 HJ 1239.1 对齐）。",
        "",
        "---",
        "",
    ]
    doc_md = "\n".join(header_lines) + "\n\n".join(c["raw_text"] for c in clauses_list) + "\n"
    return clauses_list, doc_md


def build_cross_standard_comparisons() -> list[dict]:
    """提取本批次标准中的核心跨部委/跨标准技术对比与冲突协同分析"""
    return [
        {
            "comparison_id": "FUEL_HDV_MIIT_GB30510_VS_MOT_JTT719",
            "title": "重型商用车工信部公告准入油耗限值 (GB 30510-2024) vs 交通运输部营运货车达标油耗限值 (JT/T 719-2025) 深度对比",
            "standards_involved": ["GB 30510-2024", "JT/T 719-2025", "HJ 1350-2024"],
            "dimensions": {
                "1_authority_and_homologation_stage": {
                    "GB 30510-2024": "工信部(MIIT)/交通部(MOT)归口，国家强制性标准。用于工信部《道路机动车辆生产企业及产品公告》准入、CCC认证及生态环境部环保信息公开(HJ 1350-2024)。2025-07-01对新申请型式批准车型实施，2027-07-01(第25个月)对在产车实施。",
                    "JT/T 719-2025": "交通运输部(MOT)行业标准。用于《道路运输车辆达标车型表》（道路运输证营运达标核查）。新申请车型配置自发布之日起18个月后直接实施第六阶段限值；已列入达标车型表的车型自发布之日起12个月后实施第五阶段，18个月后实施第六阶段。",
                },
                "2_applicable_vehicles_and_powertrains": {
                    "GB 30510-2024": "最大设计总质量 GVW > 3500 kg 的汽油/柴油商用车（含按 GB/T 19754-2021 测定的重型混合动力电动车辆 HEV），覆盖货车、半挂牵引车、普通客车、自卸汽车（混凝土搅拌运输车按自卸汽车限值执行）、城市客车；不适用于专项作业车。",
                    "JT/T 719-2025": "最大总质量 3500 kg ~ 49000 kg、以柴油或汽油为单一燃料的营运货车（货运汽车单车、自卸汽车单车、混凝土搅拌运输车单车、半挂牵引车列车、牵引货车列车）；不适用于全驱车辆（含越野车辆），不含客车及混合动力车辆。",
                },
                "3_test_cycle_and_measurement_method": {
                    "GB 30510-2024": "引用 GB/T 27840-2021（传统汽柴油车，基于 C-WTVC 中国重型商用车瞬态循环底盘测功机/模拟计算）与 GB/T 19754-2021（重型混合动力电动汽车）。",
                    "JT/T 719-2025": "标准第5章自带满载平直道路试验法（引用 GB/T 12545.2）：由 5 个车速点的等速工况（货车/牵引车 40/50/60/70/80 km/h，危化品车最高 75 km/h；自卸/搅拌车 30/40/50/60/70 km/h）+ 全油门加速工况（50→70 km/h 或 60→80 km/h）+ 怠速工况（300s×3次）按表7时间权重系数（单车 0.72:0.18:0.10；自卸/搅拌 0.64:0.21:0.15；牵引列车 0.79:0.13:0.08）合成计算。",
                },
                "4_evaluation_metrics": {
                    "GB 30510-2024": "考核百公里综合燃料消耗量限值 (L/100km)，并在 5.6 新增对应 CO₂ 排放量计算公式 R_CO2 = K_CO2 × FCL / 100（汽油 K_CO2=2.37×10³ g/L，柴油 K_CO2=2.60×10³ g/L）。",
                    "JT/T 719-2025": "双指标同时考核：(1) 综合燃料消耗量限值 Q (L/100km，表1~表3)；(2) 新增单位额定载质量综合燃料消耗量限值 Q' = Q×10³ / W [L/(t·100km)，表4~表6]，直接约束整车轻量化与载质量利用系数！",
                },
                "5_gasoline_to_diesel_multiplier_conflict": {
                    "GB 30510-2024": "汽油车（货车 GVW≤12500 kg、普通客车 GVW≤7000 kg）限值为表中柴油车相应限值乘以 1.3（四舍五入至小数点后1位）。",
                    "JT/T 719-2025": "汽油营运货车综合油耗限值及单位额定载质量油耗限值均为相应总质量柴油营运货车限值的 1.2 倍（按 GB/T 8170 修约）。汽油营运货车在交通部达标核查中换算裕度比工信部公告准入收紧了约 7.7%（1.2 vs 1.3）！",
                },
                "6_key_limit_values_comparison_diesel": [
                    {
                        "vehicle_type": "柴油货车(单车)",
                        "mass_bin": "3500 < GVW ≤ 4500 kg",
                        "GB_30510_2024_L_100km": 10.6,
                        "JTT_719_2025_Stage5_L_100km": 12.7,
                        "JTT_719_2025_Stage6_L_100km": 11.8,
                        "JTT_719_2025_Stage6_per_ton": 13.13,
                    },
                    {
                        "vehicle_type": "柴油货车(单车)",
                        "mass_bin": "25000 < GVW ≤ 31000 kg",
                        "GB_30510_2024_L_100km": 33.7,
                        "JTT_719_2025_Stage5_L_100km": 33.0,
                        "JTT_719_2025_Stage6_L_100km": 30.7,
                        "JTT_719_2025_Stage6_per_ton": 2.14,
                    },
                    {
                        "vehicle_type": "柴油自卸汽车/混凝土搅拌车",
                        "mass_bin": "25000 < GVW ≤ 31000 kg",
                        "GB_30510_2024_L_100km": 38.2,
                        "JTT_719_2025_Stage5_L_100km": 35.4,
                        "JTT_719_2025_Stage6_L_100km": 32.9,
                        "JTT_719_2025_Stage6_per_ton": 2.10,
                    },
                    {
                        "vehicle_type": "柴油半挂牵引车(列车)",
                        "mass_bin": "43000 < GCW ≤ 49000 kg",
                        "GB_30510_2024_L_100km": "33.7 (43~46t) / 35.8 (46~49t)",
                        "JTT_719_2025_Stage5_L_100km": 42.7,
                        "JTT_719_2025_Stage6_L_100km": 39.7,
                        "JTT_719_2025_Stage6_per_ton": 1.02,
                    },
                ],
            },
        },
        {
            "comparison_id": "HDV_REMOTE_OBD_GB17691_AMENDMENT_VS_HJ1239_SERIES",
            "title": "重型车国六排放修改单 (GB 17691-2018修改单) 与排放远程监控三项标准 (HJ 1239.1/.2/.3-2021) 及环保信息公开 (HJ 1350-2024) 协同关系",
            "standards_involved": [
                "GB 17691-2018（修改单）",
                "HJ 1239.1-2021",
                "HJ 1239.2-2021",
                "HJ 1239.3-2021",
                "HJ 1350-2024",
            ],
            "highlights": [
                "定位精度冲突消除：原 GB 17691-2018 附录 Q.6.5 要求 6b 阶段车载终端定位精度达到 1 m，而 HJ 1239.1-2021 第 5.3.5 b) 条及附录 C.4.2 规定水平定位精度不大于 5 m；本次 GB 17691-2018 修改单将 Q.6.5 a) 正式修订为“水平定位精度不应大于 5 m”，实现国标与行标统一。",
                "协议扩展衔接：HJ 1239.3-2021 在 GB 17691-2018 附录 Q 基础上扩展了 0x06（车辆拆除报警信息）、0x07（激活信息）、0x08（激活信息应答）及安全芯片国密 SM2 数字签名机制，并规范了企业平台（HJ 1239.2-2021，等保三级、热数据保存≥1年、转发时延≤10s、丢包率≤1%）向生态环境部转发的直连链路。",
                "贵金属检测与信息公开闭环：GB 17691-2018 修改单新增 6.6.3 与 I.4.7（按 HJ 509 检测三元催化器 Pt/Pd/Rh 含量及载体体积，型式检验偏差 ≤±10%，生产一致性单件 ≥0.85 倍且均值 ≥0.90 倍信息公开值），与 HJ 1350-2024 污染控制技术信息公开目录形成严格监管闭环。",
            ],
        },
        {
            "comparison_id": "POLICE_INSPECTION_GA801_VS_GB7258_GB1589",
            "title": "公安交管查验规程 (GA 801-2019) 对 GB 7258 与 GB 1589 强制性国标的落地核查映射",
            "standards_involved": ["GA 801-2019", "GB 7258", "GB 1589", "GA 802-2019"],
            "highlights": [
                "外廓尺寸与整备质量查验公差：GA 801-2019 第 5.13、5.14 条及附录 A 明确注册登记实测外廓尺寸与公告值允许误差为 ±1% 或 ±50 mm（正三轮摩托车和低速汽车为 ±3% 或 ±100 mm）；在用机动车安全检验外廓尺寸允许误差为 ±2% 或 ±100 mm；注册登记整备质量实测值与公告值允许误差为 ±3% 或 ±100 kg（轻型货车为 ±3% 或 ±50 kg，正三轮摩托车为 ±5% 或 ±30 kg）。",
                "货车右转弯音响提示与盘式制动器/气囊悬架查验：附录 A 表 A.1 详细规定了总质量 ≥12000 kg 货车打刻 VIN 位置（右前轮纵向中心线前端纵梁外侧）、危险货物运输车及半挂车盘式制动器与空气悬架的实车查验要求。",
            ],
        },
    ]


def write_family_yaml(spec: dict, family_dir: Path) -> None:
    yaml_path = family_dir / "family.yaml"
    if yaml_path.exists() and spec["doc_type"] == "drafting_notes":
        return
    content = (
        f'family_code: "{spec["family_code"]}"\n'
        f'title_zh: "{spec["title_cn"]}"\n'
        f'title_en: "{spec["title_en"]}"\n'
        f'domain: "regulations"\n'
        f'subtype: "technical_standard"\n'
        f'jurisdiction_region: "CN"\n'
        f"authorities:\n"
        + "".join(f'  - "{a}"\n' for a in spec["authorities"])
        + f"editions:\n"
        f'  - edition_code: "{spec["edition"]}"\n'
        f'    full_code: "{spec["standard_code"]}"\n'
        f'    publish_date: "{spec["publish_date"] or ""}"\n'
        f'    effective_date_new_type: "{spec["effective_date"] or ""}"\n'
        f'    compiled_dir: "editions/{spec["edition"]}"\n'
    )
    yaml_path.write_text(content, encoding="utf-8")


def main() -> None:
    manifest_docs = []
    total_clauses_all = 0
    total_tables_all = 0
    total_formulas_all = 0

    for spec in BATCH_3_SPECS:
        family_dir = KB_REG_DIR / spec["agency"] / spec["std_family"]
        edition_dir = family_dir / "editions" / spec["edition"]
        edition_dir.mkdir(parents=True, exist_ok=True)
        write_family_yaml(spec, family_dir)

        if spec["doc_type"] == "amendment":
            clauses_list, doc_md = parse_amendment_document(spec)
        else:
            clauses_list, doc_md = parse_standard_document(spec)

        if spec["doc_type"] == "drafting_notes":
            md_path = edition_dir / "drafting_notes.md"
            json_path = edition_dir / "drafting_notes_clauses.json"
        else:
            md_path = edition_dir / "document.md"
            json_path = edition_dir / "clauses.json"

        md_path.write_text(doc_md, encoding="utf-8")
        json_path.write_text(json.dumps(clauses_list, ensure_ascii=False, indent=2), encoding="utf-8")

        doc_tables = sum(c["tables_count"] for c in clauses_list)
        doc_formulas = doc_md.count("$$") // 2
        all_cited = sorted({s for c in clauses_list for s in c["cited_standards"]})

        total_clauses_all += len(clauses_list)
        total_tables_all += doc_tables
        total_formulas_all += doc_formulas

        print(
            f"[OK] ({spec['doc_index']:02d}/11) {spec['standard_code']} -> {md_path.relative_to(PROJECT_ROOT)} "
            f"(clauses={len(clauses_list)}, tables={doc_tables}, formulas={doc_formulas}, cited={len(all_cited)})"
        )

        manifest_docs.append({
            "source_pdf": str(INBOX_DIR / spec["pdf_filename"]),
            "clean_filename": spec["clean_filename"],
            "standard_code": spec["standard_code"],
            "agency": spec["agency"],
            "std_family": spec["std_family"],
            "family_code": spec["family_code"],
            "edition": spec["edition"],
            "title_cn": spec["title_cn"],
            "title_en": spec["title_en"],
            "publish_date": spec["publish_date"],
            "effective_date": spec["effective_date"],
            "supersedes": spec["supersedes"],
            "doc_type": spec["doc_type"],
            "clauses_count": len(clauses_list),
            "tables_count": doc_tables,
            "formulas_count": doc_formulas,
            "normative_citations": all_cited,
            "normative_citations_count": len(all_cited),
            "output_dir": str(edition_dir),
            "document_md": str(md_path),
            "clauses_json": str(json_path),
        })

    manifest_data = {
        "batch_id": "batch_3",
        "batch_theme": "排放环保 (GB 17691修改单/GB 18285/HJ 1239.1~3/HJ 1350)、重型商用车与营运货车燃料消耗量 (GB 30510-2024/JT/T 719-2025)、营运车辆全景环视 (JT/T 1524-2024) 与公安机动车查验 (GA 801-2019)",
        "parser_engine": "PyMuPDF Native Spatial BBox + pdfplumber 2D Vector Table & Cross-Page Merger + Founder Typography & LaTeX Formula Restorer (v3.2)",
        "total_documents": len(manifest_docs),
        "total_clauses": total_clauses_all,
        "total_tables": total_tables_all,
        "total_formulas": total_formulas_all,
        "documents": manifest_docs,
        "cross_standard_comparisons": build_cross_standard_comparisons(),
    }

    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[DONE] Batch 3 manifest written to: {MANIFEST_PATH}")
    print(f"       Total Documents: {len(manifest_docs)}, Total Clauses: {total_clauses_all}, Total 2D Tables: {total_tables_all}, Total Formulas: {total_formulas_all}")


if __name__ == "__main__":
    main()
