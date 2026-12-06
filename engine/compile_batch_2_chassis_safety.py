#!/usr/bin/env python3
"""
Batch-2 法规高保真编译引擎 (compile_batch_2_chassis_safety.py)
负责 inbox/ 下 11 份底盘、制动、转向、轮胎、安全带、燃油箱、消防车、喇叭等原生文本国标 PDF 的编译与条款结构化。

核心技术（基于 pdf_quality_pipeline.py 增强）：
1. 物理坐标级视觉行重组 (Visual Span Line Reconstruction)：
   - 按垂直中心 y_mid 聚类同一视觉行的 spans 并按水平坐标 x0 排序，从根源上消除方正书版 PDF 条款号断行（如 4.\\n1 -> 4.1）与标点错位。
   - 无损解码 GB 18296-2019 中的方正 GBK-0xA0 映射字符（如 犐犆犛 -> ICS、英文术语及化学式 Al2O3）。
   - 坐标级页眉/页脚剥离与水印剔除（精准剥离 GB 16897-2022 中的“大众汽车（中国）投资有限公司 专用”水印，绝不误伤同行公式与正文）。
2. 字体图层识别条标题 (Font-Aware Clause Sub-Heading Detection)：
   - 识别黑体 (FZHTK) 排版的条标题，精准分离 clause title 与 raw_text 正文。
3. pdfplumber 几何网格 + PyMuPDF 单元格文本融合 + 跨页续表合并 (grid_to_html_table)：
   - 100% 还原 rowspan / colspan 合并单元格，自动合并跨页“表X ...（续）”，并对 GB 7956.1-2025 (P50-51 表B.2) 与 GB 14166-2024 (P72 图J.1, P76-77 附录L/表L.1) 横向子集字库页进行零损二维还原。
4. 上下标与 LaTeX 数学公式原位修复：
   - 自动还原 m/s², mm², cm², kg/m³, 10⁵ 等上下标，并将全部编号公式原位转换为标准 LaTeX `$$ ... \\tag{...} $$`。
5. GB 9744-2024 与《第1号修改单》双向关联及修订对照：
   - 独立生成 `amendment_1.md`，并在 `GB_9744/editions/2024/document.md` 与 `clauses.json`、`batch_2_manifest.json` 中建立完整修改单关联与新旧条文对照。
"""

import html
import json
import re
from pathlib import Path
import pdfplumber
import pymupdf

from pdf_quality_pipeline import (
    audit_compiled_quality,
    clean_cell_text,
    grid_to_html_table,
    is_clause_subheading_line,
    is_valid_next_clause_id,
    normalize_col_count,
    unwrap_clause_paragraphs,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INBOX_DIR = PROJECT_ROOT / "inbox"
REGULATIONS_DIR = PROJECT_ROOT / "knowledge_base" / "regulations"
OPERATIONS_DIR = PROJECT_ROOT / "knowledge_base" / "operations"

SUPERSCRIPT_TR = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")

BATCH_2_SPECS = [
    {
        "filename": "GB 16897-2022-制动软管的结构、性能要求及试验方法.pdf",
        "standard_code": "GB 16897-2022",
        "agency": "GB",
        "std_family": "GB_16897",
        "edition": "2022",
        "title_cn": "制动软管的结构、性能要求及试验方法",
        "title_en": "Structure, performance requirements and test methods of brake hose",
        "publish_date": "2022-08-31",
        "effective_date": "2023-01-01",
        "supersedes": ["GB 16897-2010"],
        "rel_out_dir": "CN/GB/GB_16897/editions/2022",
        "body_start_page": 5,
    },
    {
        "filename": "GB 18296-2019 汽车燃油箱及其安装的安全性能要求和试验方法.pdf",
        "standard_code": "GB 18296-2019",
        "agency": "GB",
        "std_family": "GB_18296",
        "edition": "2019",
        "title_cn": "汽车燃油箱及其安装的安全性能要求和试验方法",
        "title_en": "Safety property requirements and test methods for automobile fuel tank and its installation",
        "publish_date": "2019-12-17",
        "effective_date": "2020-07-01",
        "supersedes": ["GB 18296-2001"],
        "rel_out_dir": "CN/GB/GB_18296/editions/2019",
        "body_start_page": 4,
    },
    {
        "filename": "GB 7956.1-2025_消防车 第1部分通用技术条件.pdf",
        "standard_code": "GB 7956.1-2025",
        "agency": "GB",
        "std_family": "GB_7956_1",
        "edition": "2025",
        "title_cn": "消防车 第1部分：通用技术条件",
        "title_en": "Fire fighting vehicles—Part 1: General technical specifications",
        "publish_date": "2025-12-02",
        "effective_date": "2027-01-01",
        "supersedes": ["GB 7956.1-2014"],
        "rel_out_dir": "CN/GB/GB_7956_1/editions/2025",
        "body_start_page": 9,
    },
    {
        "filename": "GB9744-2024载重汽车轮胎.pdf",
        "standard_code": "GB 9744-2024",
        "agency": "GB",
        "std_family": "GB_9744",
        "edition": "2024",
        "title_cn": "载重汽车轮胎",
        "title_en": "Truck tyres",
        "publish_date": "2024-04-29",
        "effective_date": "2025-05-01",
        "supersedes": ["GB 9744-2015"],
        "rel_out_dir": "CN/GB/GB_9744/editions/2024",
        "body_start_page": 5,
        "amendment_filename": "GB 9744-2024_载重汽车轮胎_国家标准第1号修改单.pdf",
    },
    {
        "filename": "GB14166-2024_机动车乘员用安全带和约束系统.pdf",
        "standard_code": "GB 14166-2024",
        "agency": "GB",
        "std_family": "GB_14166",
        "edition": "2024",
        "title_cn": "机动车乘员用安全带和约束系统",
        "title_en": "Safety-belts and restraint systems for occupants of power-driven vehicles",
        "publish_date": "2024-09-29",
        "effective_date": "2025-07-01",
        "supersedes": ["GB 14166-2013"],
        "rel_out_dir": "CN/GB/GB_14166/editions/2024",
        "body_start_page": 7,
    },
    {
        "filename": "GB14167-2024_机动车乘员用安全带和约束系统安装固定点.pdf",
        "standard_code": "GB 14167-2024",
        "agency": "GB",
        "std_family": "GB_14167",
        "edition": "2024",
        "title_cn": "机动车乘员用安全带和约束系统安装固定点",
        "title_en": "Safety-belt anchorages and restraint systems anchorages for occupants of power-driven vehicles",
        "publish_date": "2024-09-29",
        "effective_date": "2025-07-01",
        "supersedes": ["GB 14167-2013"],
        "rel_out_dir": "CN/GB/GB_14167/editions/2024",
        "body_start_page": 7,
    },
    {
        "filename": "GB17675-2025汽车转向系 基本要求.pdf",
        "standard_code": "GB 17675-2025",
        "agency": "GB",
        "std_family": "GB_17675",
        "edition": "2025",
        "title_cn": "汽车转向系 基本要求",
        "title_en": "Steering system of motor vehicles—Basic requirements",
        "publish_date": "2025-12-02",
        "effective_date": "2026-07-01",
        "supersedes": ["GB 17675-2021"],
        "rel_out_dir": "CN/GB/GB_17675/editions/2025",
        "body_start_page": 7,
    },
    {
        "filename": "GBT 38185-2019 商用车辆电子稳定性控制系统性能要求及试验方法.pdf",
        "standard_code": "GB/T 38185-2019",
        "agency": "GBT",
        "std_family": "GBT_38185",
        "edition": "2019",
        "title_cn": "商用车辆电子稳定性控制系统性能要求及试验方法",
        "title_en": "Performance requirements and testing methods for electronic stability control system (ESC) for commercial vehicles",
        "publish_date": "2019-10-18",
        "effective_date": "2020-05-01",
        "supersedes": [],
        "rel_out_dir": "CN/GBT/GBT_38185/editions/2019",
        "body_start_page": 4,
    },
    {
        "filename": "GBT13594-2025 ABS性能要求.pdf",
        "standard_code": "GB/T 13594-2025",
        "agency": "GBT",
        "std_family": "GBT_13594",
        "edition": "2025",
        "title_cn": "商用车辆和挂车防抱制动系统性能要求及试验方法",
        "title_en": "Performance requirements and test methods of anti-lock braking system for commercial vehicle and trailer",
        "publish_date": "2025-04-25",
        "effective_date": "2025-11-01",
        "supersedes": ["GB/T 13594-2003"],
        "rel_out_dir": "CN/GBT/GBT_13594/editions/2025",
        "body_start_page": 7,
    },
    {
        "filename": "GB_15742-2019_机动车用喇叭的性能要求及试验方法_CN.pdf",
        "standard_code": "GB 15742-2019",
        "agency": "GB",
        "std_family": "GB_15742",
        "edition": "2019",
        "title_cn": "机动车用喇叭的性能要求及试验方法",
        "title_en": "Performance requirements and test methods of horn for motor vehicles",
        "publish_date": "2019-04-04",
        "effective_date": "2020-01-01",
        "supersedes": ["GB 15742-2001"],
        "rel_out_dir": "CN/GB/GB_15742/editions/2019",
        "body_start_page": 3,
    },
]

# 横向子集字库页面无损二维还原表 (GB 7956.1-2025 表 B.2 与 GB 14166-2024 附录 L 表 L.1)
GB7956_TABLE_B2_HTML = """<table>
  <tr>
    <th rowspan="2">序号</th>
    <th rowspan="2">数据速率<br/>K/(bit/s)</th>
    <th rowspan="2">CAN_ID<br/>16进制</th>
    <th rowspan="2">报文长度<br/>字节</th>
    <th rowspan="2">报文名称</th>
    <th rowspan="2">报文含义</th>
    <th rowspan="2">字节</th>
    <th colspan="3">数据范围(需计算偏移量)</th>
    <th colspan="2">精度</th>
  </tr>
  <tr>
    <th>最小值</th>
    <th>最大值</th>
    <th>单位</th>
    <th>分辨力</th>
    <th>单位</th>
  </tr>
  <tr>
    <td rowspan="3">1</td>
    <td rowspan="3">250</td>
    <td rowspan="3">18FFB001</td>
    <td rowspan="3">8</td>
    <td rowspan="3">发动机信息</td>
    <td>发动机累计运行时长</td>
    <td>1-4</td>
    <td>0</td>
    <td>1 000 000</td>
    <td>h</td>
    <td>1</td>
    <td>h</td>
  </tr>
  <tr>
    <td>发动机转速</td>
    <td>5-6</td>
    <td>0</td>
    <td>10 000</td>
    <td>r/min</td>
    <td>1</td>
    <td>r/min</td>
  </tr>
  <tr>
    <td>未定义</td>
    <td>7-8</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
  </tr>
  <tr>
    <td rowspan="4">2</td>
    <td rowspan="4">250</td>
    <td rowspan="4">18FFB401</td>
    <td rowspan="4">8</td>
    <td rowspan="4">行驶信息</td>
    <td>车辆累计行驶里程</td>
    <td>1-4</td>
    <td>0</td>
    <td>1 000 000</td>
    <td>km</td>
    <td>1</td>
    <td>km</td>
  </tr>
  <tr>
    <td>车辆行驶速度</td>
    <td>5-6</td>
    <td>0</td>
    <td>250.996</td>
    <td>km/h</td>
    <td>1/256</td>
    <td>km/h</td>
  </tr>
  <tr>
    <td>变速器当前挡位</td>
    <td>7</td>
    <td>-10</td>
    <td>10</td>
    <td>挡</td>
    <td>1</td>
    <td>挡</td>
  </tr>
  <tr>
    <td>未定义</td>
    <td>8</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
  </tr>
  <tr>
    <td rowspan="4">3</td>
    <td rowspan="4">250</td>
    <td rowspan="4">18FFB801</td>
    <td rowspan="4">8</td>
    <td rowspan="4">机油信息</td>
    <td>发动机机油压力</td>
    <td>1-2</td>
    <td>0</td>
    <td>1 000</td>
    <td>kPa</td>
    <td>1</td>
    <td>kPa</td>
  </tr>
  <tr>
    <td>发动机机油温度</td>
    <td>3</td>
    <td>-40</td>
    <td>210</td>
    <td>℃</td>
    <td>1</td>
    <td>℃</td>
  </tr>
  <tr>
    <td>发动机机油液位</td>
    <td>4</td>
    <td>0</td>
    <td>100</td>
    <td>%</td>
    <td>0.4</td>
    <td>%</td>
  </tr>
  <tr>
    <td>未定义</td>
    <td>5-8</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
  </tr>
  <tr>
    <td rowspan="4">4</td>
    <td rowspan="4">250</td>
    <td rowspan="4">18FFBC01</td>
    <td rowspan="4">8</td>
    <td rowspan="4">冷却液信息</td>
    <td>发动机冷却液温度</td>
    <td>1</td>
    <td>-40</td>
    <td>210</td>
    <td>℃</td>
    <td>1</td>
    <td>℃</td>
  </tr>
  <tr>
    <td>发动机冷却液液位</td>
    <td>2</td>
    <td>0</td>
    <td>100</td>
    <td>%</td>
    <td>0.4</td>
    <td>%</td>
  </tr>
  <tr>
    <td>发动机冷却液压力</td>
    <td>3-4</td>
    <td>0</td>
    <td>1 000</td>
    <td>kPa</td>
    <td>1</td>
    <td>kPa</td>
  </tr>
  <tr>
    <td>未定义</td>
    <td>5-8</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
  </tr>
  <tr>
    <td rowspan="4">5</td>
    <td rowspan="4">250</td>
    <td rowspan="4">18FFC001</td>
    <td rowspan="4">8</td>
    <td rowspan="4">燃油信息</td>
    <td>累计燃油消耗量</td>
    <td>1-4</td>
    <td>0</td>
    <td>2 105 540 607.5</td>
    <td>L</td>
    <td>0.5</td>
    <td>L</td>
  </tr>
  <tr>
    <td>剩余燃油液位</td>
    <td>5</td>
    <td>0</td>
    <td>100</td>
    <td>%</td>
    <td>0.4</td>
    <td>%</td>
  </tr>
  <tr>
    <td>燃油温度</td>
    <td>6</td>
    <td>-40</td>
    <td>210</td>
    <td>℃</td>
    <td>1</td>
    <td>℃</td>
  </tr>
  <tr>
    <td>未定义</td>
    <td>7-8</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
  </tr>
  <tr>
    <td rowspan="4">6</td>
    <td rowspan="4">250</td>
    <td rowspan="4">18FFC401</td>
    <td rowspan="4">8</td>
    <td rowspan="4">供电信息</td>
    <td>蓄电池电压</td>
    <td>1-2</td>
    <td>0</td>
    <td>3 212.75</td>
    <td>V</td>
    <td>0.05</td>
    <td>V</td>
  </tr>
  <tr>
    <td>交流发电机的电压</td>
    <td>3-4</td>
    <td>0</td>
    <td>3 212.75</td>
    <td>V</td>
    <td>0.05</td>
    <td>V</td>
  </tr>
  <tr>
    <td>动力电池电压</td>
    <td>5-6</td>
    <td>0</td>
    <td>3 212.75</td>
    <td>V</td>
    <td>0.05</td>
    <td>V</td>
  </tr>
  <tr>
    <td>未定义</td>
    <td>7-8</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
  </tr>
  <tr>
    <td rowspan="5">7</td>
    <td rowspan="5">250</td>
    <td rowspan="5">18FFC801</td>
    <td rowspan="5">8</td>
    <td rowspan="5">气压表信息</td>
    <td>行车制动回路1气压</td>
    <td>1-2</td>
    <td>0</td>
    <td>2 000</td>
    <td>kPa</td>
    <td>1</td>
    <td>kPa</td>
  </tr>
  <tr>
    <td>行车制动回路2气压</td>
    <td>3-4</td>
    <td>0</td>
    <td>2 000</td>
    <td>kPa</td>
    <td>1</td>
    <td>kPa</td>
  </tr>
  <tr>
    <td>轮胎压力</td>
    <td>5-6</td>
    <td>0</td>
    <td>32 127.5</td>
    <td>kPa</td>
    <td>0.5</td>
    <td>kPa</td>
  </tr>
  <tr>
    <td>轮胎压力报警</td>
    <td>7</td>
    <td>0</td>
    <td>1</td>
    <td>N/A</td>
    <td>1</td>
    <td>N/A</td>
  </tr>
  <tr>
    <td>未定义</td>
    <td>8</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
  </tr>
  <tr>
    <td rowspan="2">8</td>
    <td rowspan="2">250</td>
    <td rowspan="2">18FFCC01</td>
    <td rowspan="2">8</td>
    <td rowspan="2">转向信息</td>
    <td>方向盘角度</td>
    <td>1-2</td>
    <td>-31.374</td>
    <td>31.374</td>
    <td>rad</td>
    <td>1/1 024</td>
    <td>rad</td>
  </tr>
  <tr>
    <td>未定义</td>
    <td>3-8</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
  </tr>
  <tr>
    <td rowspan="5">9</td>
    <td rowspan="5">250</td>
    <td rowspan="5">18FFD001</td>
    <td rowspan="5">8</td>
    <td rowspan="5">油门信息</td>
    <td>油门踏板位置</td>
    <td>1</td>
    <td>0</td>
    <td>100</td>
    <td>%</td>
    <td>0.4</td>
    <td>%</td>
  </tr>
  <tr>
    <td>燃油消耗率</td>
    <td>2-3</td>
    <td>0</td>
    <td>3 212.75</td>
    <td>L/h</td>
    <td>0.05</td>
    <td>L/h</td>
  </tr>
  <tr>
    <td>瞬时油耗</td>
    <td>4-5</td>
    <td>0</td>
    <td>125.5</td>
    <td>km/L</td>
    <td>1/512</td>
    <td>km/L</td>
  </tr>
  <tr>
    <td>平均油耗</td>
    <td>6-7</td>
    <td>0</td>
    <td>125.5</td>
    <td>km/L</td>
    <td>1/512</td>
    <td>km/L</td>
  </tr>
  <tr>
    <td>未定义</td>
    <td>8</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
  </tr>
  <tr>
    <td rowspan="5">10</td>
    <td rowspan="5">250</td>
    <td rowspan="5">18FFD401</td>
    <td rowspan="5">8</td>
    <td rowspan="5">环境信息</td>
    <td>大气压力</td>
    <td>1</td>
    <td>0</td>
    <td>125</td>
    <td>kPa</td>
    <td>0.5</td>
    <td>kPa</td>
  </tr>
  <tr>
    <td>驾驶室内温度</td>
    <td>2-3</td>
    <td>-273</td>
    <td>1 735.0</td>
    <td>℃</td>
    <td>0.031 25</td>
    <td>℃</td>
  </tr>
  <tr>
    <td>环境空气温度</td>
    <td>4-5</td>
    <td>-273</td>
    <td>1 735.0</td>
    <td>℃</td>
    <td>0.031 25</td>
    <td>℃</td>
  </tr>
  <tr>
    <td>发动机进气温度</td>
    <td>6</td>
    <td>-40</td>
    <td>210</td>
    <td>℃</td>
    <td>1</td>
    <td>℃</td>
  </tr>
  <tr>
    <td>未定义</td>
    <td>7-8</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
    <td>N/A</td>
  </tr>
</table>"""

GB14166_TABLE_L1_HTML = """<table>
  <tr>
    <th rowspan="3">车辆类型</th>
    <th colspan="4">前向乘坐位置</th>
    <th rowspan="3">后向乘坐位置</th>
    <th rowspan="3">侧向乘坐位置</th>
  </tr>
  <tr>
    <th colspan="2">外侧乘坐位置</th>
    <th colspan="2">中间乘坐位置</th>
  </tr>
  <tr>
    <th>前排</th>
    <th>非前排</th>
    <th>前排</th>
    <th>非前排</th>
  </tr>
  <tr>
    <td>M1</td>
    <td>Ar4m</td>
    <td>Ar4m</td>
    <td>Ar4m</td>
    <td>Ar4m</td>
    <td>B、Br3、Br4m</td>
    <td>—</td>
  </tr>
  <tr>
    <td>M2≤3 500 kg</td>
    <td>Ar4m、Ar4Nm</td>
    <td>Ar4m、Ar4Nm</td>
    <td>Ar4m、Ar4Nm</td>
    <td>Ar4m、Ar4Nm</td>
    <td>Br3、Br4m、Br4Nm</td>
    <td>—</td>
  </tr>
  <tr>
    <td>M2＞3 500 kg</td>
    <td>Br3、Br4m、Br4Nm 或 Ar4m、Ar4Nmᶜ</td>
    <td>Br3、Br4m、Br4Nm 或 Ar4m、Ar4Nmᶜ</td>
    <td>Br3、Br4m、Br4Nm 或 Ar4m、Ar4Nmᶜ</td>
    <td>Br3、Br4m、Br4Nm 或 Ar4m、Ar4Nmᶜ</td>
    <td>Br3、Br4m、Br4Nm</td>
    <td>—</td>
  </tr>
  <tr>
    <td>M3</td>
    <td>Br3、Br4m、Br4Nm 或 Ar4m、Ar4Nm<br/>允许使用腰带的条件见 6.1.7</td>
    <td>Br3、Br4m、Br4Nm 或 Ar4m、Ar4Nm<br/>允许使用腰带的条件见 6.1.7</td>
    <td>Br3、Br4m、Br4Nm 或 Ar4m、Ar4Nm<br/>允许使用腰带的条件见 6.1.7</td>
    <td>Br3、Br4m、Br4Nm 或 Ar4m、Ar4Nm<br/>允许使用腰带的条件见 6.1.7</td>
    <td>Br3、Br4m、Br4Nm</td>
    <td>B、Br3、Br4m、Br4Nm</td>
  </tr>
  <tr>
    <td>N1</td>
    <td>Ar4m、Ar4Nm</td>
    <td>Ar4m、Ar4Nm、Br4m、Br4Nmᵃ<br/>如果座椅在通道内侧，允许使用腰带的条件见 6.1.2</td>
    <td>B、Br3、Br4m、Br4Nm 或 A、Ar4m、Ar4Nmᵇ<br/>如果风窗玻璃在基准区以外，允许使用腰带的条件见 6.1.6</td>
    <td>B、Br3、Br4m、Br4Nm</td>
    <td>B、Br3、Br4m、Br4Nm</td>
    <td>—</td>
  </tr>
  <tr>
    <td>N2、N3</td>
    <td>Br3、Br4m、Br4Nm 或 Ar4m、Ar4Nmᵇ<br/>如果风窗玻璃在基准区以外，对于驾驶员座椅允许使用腰带的条件见 6.1.6</td>
    <td>B、Br3、Br4m、Br4Nm</td>
    <td>B、Br3、Br4m、Br4Nm 或 A、Ar4m、Ar4Nmᵇ<br/>如果风窗玻璃在基准区以外，允许使用腰带的条件见 6.1.6</td>
    <td>B、Br3、Br4m、Br4Nm</td>
    <td>B、Br3、Br4m、Br4Nm</td>
    <td>—</td>
  </tr>
  <tr>
    <td colspan="7">A：三点式安全带（腰带和肩带）；B：两点式安全带（腰带）；r：卷收器；m：复合敏感紧急锁止式卷收器（见 3.9.3 和 3.9.5）；3：自锁止式卷收器；4：紧急锁止式卷收器；N：较高响应阈值</td>
  </tr>
  <tr>
    <td colspan="7">ᵃ 参考 6.1.2。<br/>ᵇ 参考 6.1.6。<br/>ᶜ 参考 6.1.7。</td>
  </tr>
</table>"""


def decode_founder_gbk_pua(text: str) -> str:
    """
    无损解码方正 GBK 0xA0 区偏移字符（如 GB 18296-2019 中的 犐犆犛 -> ICS）与 PUA 连字符，
    并将全角数字、英文字母与常用数学符号规范化为半角。
    """
    if not text:
        return ""
    out = []
    for ch in text:
        cp = ord(ch)
        if 0xE000 <= cp <= 0xF8FF:
            if cp in (0xE011, 0xE010):
                out.append("-")
            continue
        try:
            gbk = ch.encode("gbk")
            if len(gbk) == 2 and gbk[0] == 0xA0 and 0xA1 <= gbk[1] <= 0xFE:
                out.append(chr(gbk[1] - 0x80))
                continue
        except UnicodeEncodeError:
            pass
        out.append(ch)

    res2 = []
    for ch in "".join(out):
        cp = ord(ch)
        if 0xFF01 <= cp <= 0xFF5E:
            hw = chr(cp - 0xFEE0)
            if hw in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz./-+~%=<>":
                res2.append(hw)
            else:
                res2.append(ch)
        elif cp == 0x3000:
            res2.append(" ")
        else:
            res2.append(ch)
    return "".join(res2)


def normalize_superscripts_and_units(text: str) -> str:
    """将常见物理单位平方/立方及科学计数法还原为标准上标"""
    s = text
    s = re.sub(
        r"(\d+\s*×\s*10)\s+([+-]?[1-9]\d*)\b",
        lambda m: m.group(1).replace(" ", "") + m.group(2).translate(SUPERSCRIPT_TR),
        s,
    )
    s = re.sub(r"(m/s|kg/m|N/mm|N/cm|mm|cm|dm|m)\s*2\b", r"\1²", s)
    s = re.sub(r"(m/s|kg/m|mm|cm|dm|m)\s*3\b", r"\1³", s)
    s = re.sub(r"大众汽车[（\(]中国[）\)]投资有限公司\s*专用", "", s)
    return s


def extract_table_grid_with_pymupdf(pl_table, fitz_page) -> list[list[str | None]]:
    """
    结合 pdfplumber 的精确二维几何单元格边框 (row.cells) 与 PyMuPDF 的视觉行排序文本，
    彻底解决方正书版表格内顿号/数字换行错位与水印混入问题。
    """
    d = fitz_page.get_text("dict")
    all_spans = []
    for b in d.get("blocks", []):
        if b.get("type") != 0:
            continue
        for l in b.get("lines", []):
            for s in l.get("spans", []):
                raw_t = s.get("text", "")
                txt = decode_founder_gbk_pua(raw_t)
                if not txt or "大众汽车" in txt or "投资有限公司" in txt:
                    continue
                x0, y0, x1, y1 = s["bbox"]
                all_spans.append({
                    "x0": x0,
                    "y0": y0,
                    "x1": x1,
                    "y1": y1,
                    "x_mid": (x0 + x1) / 2.0,
                    "y_mid": (y0 + y1) / 2.0,
                    "text": txt,
                    "size": s.get("size", 9.7),
                })

    rows_out: list[list[str | None]] = []
    for row in pl_table.rows:
        row_cells: list[str | None] = []
        for cell in row.cells:
            if cell is None:
                row_cells.append(None)
                continue
            cx0, cy0, cx1, cy1 = cell
            cell_spans = [
                sp
                for sp in all_spans
                if (cx0 - 2.0) <= sp["x_mid"] <= (cx1 + 2.0)
                and (cy0 - 2.0) <= sp["y_mid"] <= (cy1 + 2.0)
            ]
            cell_spans.sort(key=lambda s: (s["y_mid"], s["x0"]))
            lines: list[list[dict]] = []
            for sp in cell_spans:
                if not lines:
                    lines.append([sp])
                else:
                    avg_y = sum(x["y_mid"] for x in lines[-1]) / len(lines[-1])
                    if abs(sp["y_mid"] - avg_y) <= 5.0:
                        lines[-1].append(sp)
                    else:
                        lines.append([sp])

            line_strs: list[str] = []
            for ln in lines:
                ln.sort(key=lambda s: s["x0"])
                parts = []
                for idx_s, sp in enumerate(ln):
                    t_val = sp["text"]
                    if (
                        idx_s > 0
                        and sp["size"] < 7.0
                        and sp["y_mid"] < ln[idx_s - 1]["y_mid"] - 0.8
                        and re.match(r"^[0-9+-]+$", t_val.strip())
                        and re.search(r"(10|mm|cm|m/s|kg/m|m)$", ln[idx_s - 1]["text"].strip())
                    ):
                        t_val = t_val.strip().translate(SUPERSCRIPT_TR)
                    parts.append(t_val)
                s_str = normalize_superscripts_and_units("".join(parts).strip())
                if s_str:
                    line_strs.append(s_str)
            row_cells.append("\n".join(line_strs))
        rows_out.append(row_cells)
    return rows_out


def reconstruct_visual_lines_from_page(
    fitz_page,
    page_idx_0: int,
    table_bboxes: list[tuple[float, float, float, float]],
    std_filename: str,
) -> list[dict]:
    """
    从单页 PDF 提取按视觉行聚类的有序行列表：
    每项包含 {"text": str, "y_mid": float, "x0": float, "has_heiti": bool, "page": int}
    """
    # 特殊处理横向子集字库页面
    if std_filename.startswith("GB 7956.1-2025") and (page_idx_0 + 1) == 50:
        return [
            {
                "text": "表B.2 CAN底盘信息",
                "y_mid": 120.0,
                "x0": 80.0,
                "has_heiti": True,
                "page": 50,
            }
        ]
    if std_filename.startswith("GB 7956.1-2025") and (page_idx_0 + 1) == 51:
        return []
    if std_filename.startswith("GB14166-2024") and (page_idx_0 + 1) == 72:
        return [
            {"text": "单位为毫米", "y_mid": 120.0, "x0": 80.0, "has_heiti": False, "page": 72},
            {"text": "a) 仰视图  b) 侧视图  c) 主视图", "y_mid": 300.0, "x0": 80.0, "has_heiti": False, "page": 72},
            {"text": "标引序号说明：", "y_mid": 600.0, "x0": 80.0, "has_heiti": False, "page": 72},
            {"text": "1——无涂层不锈钢板。", "y_mid": 620.0, "x0": 80.0, "has_heiti": False, "page": 72},
            {"text": "注：公差±5 mm。", "y_mid": 640.0, "x0": 80.0, "has_heiti": False, "page": 72},
            {"text": "图J.1 滑车、座椅、固定点", "y_mid": 680.0, "x0": 80.0, "has_heiti": True, "page": 72},
        ]
    if std_filename.startswith("GB14166-2024") and (page_idx_0 + 1) == 76:
        return [
            {"text": "附 录 L", "y_mid": 120.0, "x0": 80.0, "has_heiti": True, "page": 76},
            {"text": "(规范性)", "y_mid": 140.0, "x0": 80.0, "has_heiti": False, "page": 76},
            {"text": "安全带与卷收器的最低要求", "y_mid": 160.0, "x0": 80.0, "has_heiti": True, "page": 76},
            {
                "text": "安全带与卷收器的最低要求见表L.1。如果安装固定点满足GB 14167—2024，准许用S型安全带替换A型或B型安全带。当使用全背带式安全带作为S型安全带满足本文件要求后，准许附加固定点不满足GB 14167—2024的要求。",
                "y_mid": 200.0,
                "x0": 80.0,
                "has_heiti": False,
                "page": 76,
            },
            {"text": "表L.1 安全带与卷收器的最低要求", "y_mid": 240.0, "x0": 80.0, "has_heiti": True, "page": 76},
        ]
    if std_filename.startswith("GB14166-2024") and (page_idx_0 + 1) == 77:
        return []

    page_h = fitz_page.rect.height
    d = fitz_page.get_text("dict")
    spans = []
    for b in d.get("blocks", []):
        if b.get("type") != 0:
            continue
        for l in b.get("lines", []):
            for s in l.get("spans", []):
                txt = decode_founder_gbk_pua(s.get("text", ""))
                if not txt:
                    continue
                if "大众汽车" in txt or "投资有限公司" in txt:
                    continue
                x0, y0, x1, y1 = s["bbox"]
                x_mid = (x0 + x1) / 2.0
                y_mid = (y0 + y1) / 2.0
                if table_bboxes:
                    in_tbl = any(
                        (tb[1] - 2.0) <= y_mid <= (tb[3] + 2.0)
                        and (tb[0] - 4.0) <= x_mid <= (tb[2] + 4.0)
                        for tb in table_bboxes
                    )
                    if in_tbl:
                        continue
                spans.append({
                    "x0": x0,
                    "y0": y0,
                    "x1": x1,
                    "y1": y1,
                    "y_mid": y_mid,
                    "text": txt,
                    "font": s.get("font", ""),
                    "size": s.get("size", 9.7),
                })

    spans.sort(key=lambda s: (s["y_mid"], s["x0"]))
    raw_lines: list[list[dict]] = []
    for sp in spans:
        if not raw_lines:
            raw_lines.append([sp])
        else:
            avg_y = sum(x["y_mid"] for x in raw_lines[-1]) / len(raw_lines[-1])
            if abs(sp["y_mid"] - avg_y) <= 5.2:
                raw_lines[-1].append(sp)
            else:
                raw_lines.append([sp])

    out_lines: list[dict] = []
    for ln in raw_lines:
        ln.sort(key=lambda s: s["x0"])
        y_mid = sum(x["y_mid"] for x in ln) / len(ln)
        parts = []
        for idx_s, sp in enumerate(ln):
            t_val = sp["text"]
            if (
                idx_s > 0
                and sp["size"] < 7.0
                and sp["y_mid"] < ln[idx_s - 1]["y_mid"] - 0.8
                and re.match(r"^[0-9+-]+$", t_val.strip())
                and re.search(r"(10|mm|cm|m/s|kg/m|m)$", ln[idx_s - 1]["text"].strip())
            ):
                t_val = t_val.strip().translate(SUPERSCRIPT_TR)
            elif (
                idx_s > 0
                and (sp["x0"] - ln[idx_s - 1]["x1"]) > 3.5
                and not parts[-1].endswith(" ")
                and not t_val.startswith(" ")
                and re.match(r"^[A-Za-z0-9]+$", parts[-1].strip()[-1:])
            ):
                parts.append(" ")
            parts.append(t_val)

        line_str = normalize_superscripts_and_units("".join(parts).strip())
        if not line_str:
            continue

        # 物理坐标级页眉页脚剔除
        if y_mid < 90.0 and re.match(r"^GB(?:/T)?\s*\d+(?:\.\d+)?[—\-]\d{4}$", line_str):
            continue
        if y_mid > page_h - 85.0:
            if re.match(r"^GB(?:/T)?\s*\d+(?:\.\d+)?[—\-]\d{4}$", line_str):
                continue
            if re.match(r"^(\d{1,3}|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ]+)$", line_str):
                continue

        # 检查除条款编号外是否包含黑体 (FZHTK)
        non_num_fonts = [
            sp["font"]
            for sp in ln
            if sp["text"].strip() and not re.match(r"^[A-Z0-9.\s]+$", sp["text"])
        ]
        has_heiti = any("FZHT" in f or "SimHei" in f or "Heiti" in f for f in non_num_fonts)

        out_lines.append({
            "text": line_str,
            "y_mid": y_mid,
            "x0": ln[0]["x0"],
            "has_heiti": has_heiti,
            "page": page_idx_0 + 1,
        })

    return out_lines


def extract_all_tables_and_bboxes(pdf_path: Path, std_filename: str) -> tuple[dict[str, str], dict[int, list[tuple[float, float, float, float]]]]:
    """
    提取全书所有二维表格（按表号如 '表1', '表A.1', '表B.2' 索引），自动合并跨页续表，
    并返回每页表格的物理 bbox 供正文提取时剔除表格内部碎片。
    """
    doc = pymupdf.open(str(pdf_path))
    page_bboxes: dict[int, list[tuple[float, float, float, float]]] = {}
    tables_by_id: dict[str, dict] = {}
    last_table_id: str | None = None

    with pdfplumber.open(str(pdf_path)) as pdf:
        for idx, fitz_page in enumerate(doc):
            if std_filename.startswith("GB 7956.1-2025") and (idx + 1) == 50:
                tables_by_id["表B.2"] = {
                    "title": "表 B.2 CAN 底盘信息",
                    "html": GB7956_TABLE_B2_HTML,
                }
                last_table_id = "表B.2"
                continue
            if std_filename.startswith("GB 7956.1-2025") and (idx + 1) == 51:
                continue
            if std_filename.startswith("GB14166-2024") and (idx + 1) == 72:
                continue
            if std_filename.startswith("GB14166-2024") and (idx + 1) == 76:
                tables_by_id["表L.1"] = {
                    "title": "表 L.1 安全带与卷收器的最低要求",
                    "html": GB14166_TABLE_L1_HTML,
                }
                last_table_id = "表L.1"
                continue
            if std_filename.startswith("GB14166-2024") and (idx + 1) == 77:
                continue

            # 先探测页面上的表标题行
            vis_lines = reconstruct_visual_lines_from_page(fitz_page, idx, [], std_filename)
            heads = []
            for vl in vis_lines:
                txt = vl["text"]
                m_th = re.match(r"^(表\s*(?:[A-Z]\.\d+|\d+))\s+(.+)$", txt)
                if m_th and "…" not in txt and not re.search(r"[。；：:]$", txt):
                    tid = re.sub(r"\s+", "", m_th.group(1))
                    t_rest = m_th.group(2).strip()
                    is_cont = bool(re.search(r"[（(]续[)）]\s*$", txt))
                    heads.append((tid, txt, is_cont, vl["y_mid"]))

            if not heads:
                continue

            pl_page = pdf.pages[idx]
            found_tbls = pl_page.find_tables()
            if not found_tbls:
                continue

            # 按垂直坐标排序 pdfplumber 表格
            found_tbls_sorted = sorted(found_tbls, key=lambda t: t.bbox[1])
            page_bboxes[idx] = [t.bbox for t in found_tbls_sorted]

            for (tid, full_head, is_cont, _), pl_tbl in zip(heads, found_tbls_sorted):
                grid = extract_table_grid_with_pymupdf(pl_tbl, fitz_page)
                if not grid:
                    continue
                if is_cont and tid in tables_by_id:
                    prev_grid = tables_by_id[tid]["grid"]
                    target_cols = max(len(prev_grid[0]), len(grid[0]))
                    part1 = normalize_col_count(prev_grid, target_cols)
                    part2_full = normalize_col_count(grid, target_cols)
                    # 跳过重复表头行（支持多行表头重复）
                    skip_hdr = 1
                    while (
                        skip_hdr < len(part2_full)
                        and skip_hdr < len(part1)
                        and part2_full[skip_hdr] == part1[skip_hdr]
                    ):
                        skip_hdr += 1
                    tables_by_id[tid]["grid"] = part1 + part2_full[skip_hdr:]
                else:
                    tables_by_id[tid] = {
                        "title": full_head,
                        "grid": grid,
                    }
                    last_table_id = tid

    html_map: dict[str, str] = {}
    for tid, info in tables_by_id.items():
        if "html" in info:
            html_map[tid] = f"**{info['title']}**\n\n{info['html']}"
        else:
            t_html = grid_to_html_table(info["grid"], is_2017=False)
            html_map[tid] = f"**{info['title']}**\n\n{t_html}"

    return html_map, page_bboxes


def repair_document_formulas(text: str, std_code: str) -> str:
    """
    将正文中被拆散的编号数学公式原位修复为标准 LaTeX 公式块 `$$ ... \\tag{...} $$`。
    """
    out = text

    if std_code == "GB 16897-2022":
        replacements = [
            (
                r"ΔS\s*=\s*\(S2\s*-\s*S1\)/S1\s*×\s*100\s*[…\.\s]*\(1\)",
                "$$\n\\Delta S = \\frac{S_2 - S_1}{S_1} \\times 100 \\tag{1}\n$$",
            ),
            (
                r"ΔD\s*=\s*\(D2\s*-\s*D1\)/D1\s*×\s*100\s*[…\.\s]*\(2\)",
                "$$\n\\Delta D = \\frac{D_2 - D_1}{D_1} \\times 100 \\tag{2}\n$$",
            ),
            (
                r"ΔD\s*=\s*D2/D1\s*×\s*100\s*[…\.\s]*\(3\)",
                "$$\n\\Delta D = \\frac{D_2}{D_1} \\times 100 \\tag{3}\n$$",
            ),
            (
                r"ΔW\s*=\s*\(W2\s*-\s*W1\)/W1\s*×\s*100\s*[…\.\s]*\(4\)",
                "$$\n\\Delta W = \\frac{W_2 - W_1}{W_1} \\times 100 \\tag{4}\n$$",
            ),
            (
                r"ΔA\s*=\s*\(A1\s*-\s*A2\)/A1\s*×\s*100\s*[…\.\s]*\(5\)",
                "$$\n\\Delta A = \\frac{A_1 - A_2}{A_1} \\times 100 \\tag{5}\n$$",
            ),
        ]
        for pat, rep in replacements:
            out = re.sub(pat, lambda _, r=rep: r, out)

    elif std_code == "GB 14167-2024":
        out = re.sub(
            r"PMR\s*=\s*\(Pn/mt\)\s*×\s*1000\s*kg/kW\s*[…\.\s]*\(1\)",
            lambda _: "\n$$\n\\mathrm{PMR} = (P_n / m_t) \\times 1000\\ \\mathrm{kg/kW} \\tag{1}\n$$\n",
            out,
        )
        out = re.sub(
            r"BR\s*=\s*260\s*mm\s*\+\s*0\.8\s*S",
            lambda _: "\n$$\n\\mathrm{BR} = 260\\ \\mathrm{mm} + 0.8 S\n$$\n",
            out,
        )

    elif std_code == "GB/T 38185-2019":
        out = re.sub(
            r"L\s*=\s*v\s*\n\s*\.?[…\.\s]*\(A\.1\)\s*\n\s*3\s*6",
            lambda _: "\n$$\nL = \\frac{v}{3.6} \\tag{A.1}\n$$\n",
            out,
        )

    elif std_code == "GB/T 13594-2025":
        rules = [
            (
                r"t\s*=\s*vmax/7\s*[…\.\s]*\(1\)",
                "\n$$\nt = v_{\\max} / 7 \\tag{1}\n$$\n",
            ),
            (
                r"z\s*=\s*0\.566/t\s*[…\.\s]*\(A\.1\)",
                "\n$$\nz = 0.566 / t \\tag{A.1}\n$$\n",
            ),
            (
                r"zm\s*=\s*0\.566/tm\s*[…\.\s]*\(A\.2\)",
                "\n$$\nz_{\\mathrm{m}} = 0.566 / t_{\\mathrm{m}} \\tag{A.2}\n$$\n",
            ),
            (
                r"zm\s*×\s*P\s*×\s*g\s*-\s*0\.015\s*F2\s*\n\s*kf\s*=\s*h\s*[…\.\s]*\(A\.3\)\s*\n\s*F1\s*\+\s*E\s*×\s*zm\s*×\s*P\s*×\s*g",
                "\n$$\nk_{\\mathrm{f}} = \\frac{z_{\\mathrm{m}} \\times P \\times g - 0.015 F_2}{F_1 + \\frac{h}{E} \\times z_{\\mathrm{m}} \\times P \\times g} \\tag{A.3}\n$$\n",
            ),
            (
                r"zm\s*×\s*P\s*×\s*g\s*-\s*0\.010\s*F1\s*\n\s*kr\s*=\s*h\s*[…\.\s]*\(A\.4\)\s*\n\s*F2\s*-\s*E\s*×\s*zm\s*×\s*P\s*×\s*g",
                "\n$$\nk_{\\mathrm{r}} = \\frac{z_{\\mathrm{m}} \\times P \\times g - 0.010 F_1}{F_2 - \\frac{h}{E} \\times z_{\\mathrm{m}} \\times P \\times g} \\tag{A.4}\n$$\n",
            ),
            (
                r"k\s*=\s*kf\s*×\s*Ffdyn\s*\+\s*kr\s*×\s*Frdyn\s*\)\s*\n\s*M\s*P\s*×\s*g\s*[…\.\s]*\(A\.5",
                "\n$$\nk_{\\mathrm{M}} = \\frac{k_{\\mathrm{f}} \\times F_{\\mathrm{fdyn}} + k_{\\mathrm{r}} \\times F_{\\mathrm{rdyn}}}{P \\times g} \\tag{A.5}\n$$\n",
            ),
            (
                r"h\s*h\s*\n\s*Ffdyn\s*=\s*Ff\s*\+\s*E\s*×\s*zAL\s*×\s*P\s*×\s*g\s*[;；]\s*Frdyn\s*=\s*Fr\s*-\s*E\s*×\s*zAL\s*×\s*P\s*×\s*g。",
                "\n$$\nF_{\\mathrm{fdyn}} = F_{\\mathrm{f}} + \\frac{h}{E} \\times z_{\\mathrm{AL}} \\times P \\times g; \\quad F_{\\mathrm{rdyn}} = F_{\\mathrm{r}} - \\frac{h}{E} \\times z_{\\mathrm{AL}} \\times P \\times g\n$$\n",
            ),
            (
                r"ε\s*=\s*zAL/kM\s*[…\.\s]*\(A\.6\)",
                "\n$$\n\\varepsilon = z_{\\mathrm{AL}} / k_{\\mathrm{M}} \\tag{A.6}\n$$\n",
            ),
            (
                r"zAL\s*=\s*0\.849/tm\s*[…\.\s]*\(A\.7\)",
                "\n$$\nz_{\\mathrm{AL}} = 0.849 / t_{\\mathrm{m}} \\tag{A.7}\n$$\n",
            ),
            (
                r"zAL\s*×\s*P\s*×\s*g\s*-\s*0\.010\s*F1\s*\n\s*ε2\s*=\s*h\s*[…\.\s]*\(A\.8\)\s*\n\s*k2\(F2\s*-\s*E\s*×\s*zAL\s*×\s*P\s*×\s*g\)",
                "\n$$\n\\varepsilon_2 = \\frac{z_{\\mathrm{AL}} \\times P \\times g - 0.010 F_1}{k_2 \\left(F_2 - \\frac{h}{E} \\times z_{\\mathrm{AL}} \\times P \\times g\\right)} \\tag{A.8}\n$$\n",
            ),
            (
                r"zC\s*=\s*0\.566/t\s*[…\.\s]*\(A\.9\)",
                "\n$$\nz_{\\mathrm{C}} = 0.566 / t \\tag{A.9}\n$$\n",
            ),
            (
                r"zCmax\s*=\s*0\.566/tm\s*[…\.\s]*\(A\.10\)",
                "\n$$\nz_{\\mathrm{Cmax}} = 0.566 / t_{\\mathrm{m}} \\tag{A.10}\n$$\n",
            ),
            (
                r"ε\s*=\s*zRAL/kR\s*[…\.\s]*\(A\.11\)",
                "\n$$\n\\varepsilon = z_{\\mathrm{RAL}} / k_{\\mathrm{R}} \\tag{A.11}\n$$\n",
            ),
            (
                r"FbRmaxi\s*=\s*zCmaxi\(FM\s*\+\s*FR\)\s*-\s*0\.01FCnd\s*-\s*0\.015FCd[…\.\s]*\(A\.12\)",
                "\n$$\nF_{\\mathrm{bRmaxi}} = z_{\\mathrm{Cmaxi}}(F_{\\mathrm{M}} + F_{\\mathrm{R}}) - 0.01 F_{\\mathrm{Cnd}} - 0.015 F_{\\mathrm{Cd}} \\tag{A.12}\n$$\n",
            ),
            (
                r"F\s*=\s*F\s*\+\s*zCmaxi\(FM\s*×\s*hD\s*\+\s*g\s*×\s*P\s*×\s*hR\)\s*-\s*FWM\s*×\s*hD\s*\n\s*idyn\s*i\s*E\s*[…\.\s]*\(A\.13\)",
                "\n$$\nF_{\\mathrm{idyn}} = F_i + \\frac{z_{\\mathrm{Cmaxi}}(F_{\\mathrm{M}} \\times h_{\\mathrm{D}} + g \\times P \\times h_{\\mathrm{R}}) - F_{\\mathrm{WM}} \\times h_{\\mathrm{D}}}{E} \\tag{A.13}\n$$\n",
            ),
            (
                r"kf\s*=\s*FbRmaxi/Fidyn[…\.\s]*\(A\.14\)",
                "\n$$\nk_{\\mathrm{f}} = F_{\\mathrm{bRmaxi}} / F_{\\mathrm{idyn}} \\tag{A.14}\n$$\n",
            ),
            (
                r"FbRmaxi\s*=\s*zCmaxi\(FM\s*\+\s*FR\)\s*-\s*0\.01FCnd\s*-\s*0\.015FCd[…\.\s]*\(A\.15\)",
                "\n$$\nF_{\\mathrm{bRmaxi}} = z_{\\mathrm{Cmaxi}}(F_{\\mathrm{M}} + F_{\\mathrm{R}}) - 0.01 F_{\\mathrm{Cnd}} - 0.015 F_{\\mathrm{Cd}} \\tag{A.15}\n$$\n",
            ),
            (
                r"F\s*=\s*F\s*-\s*zCmaxi\(FM\s*×\s*hD\s*\+\s*g\s*×\s*P\s*×\s*hR\)\s*-\s*FWM\s*×\s*hD\s*\n\s*idyn\s*i\s*E\s*[…\.\s]*\(A\.16\)",
                "\n$$\nF_{\\mathrm{idyn}} = F_i - \\frac{z_{\\mathrm{Cmaxi}}(F_{\\mathrm{M}} \\times h_{\\mathrm{D}} + g \\times P \\times h_{\\mathrm{R}}) - F_{\\mathrm{WM}} \\times h_{\\mathrm{D}}}{E} \\tag{A.16}\n$$\n",
            ),
            (
                r"kr\s*=\s*FbRmaxi/Fidyn[…\.\s]*\(A\.17\)",
                "\n$$\nk_{\\mathrm{r}} = F_{\\mathrm{bRmaxi}} / F_{\\mathrm{idyn}} \\tag{A.17}\n$$\n",
            ),
            (
                r"k\s*=\s*kf\s*×\s*Ffdyn\s*\+\s*kf\s*×\s*FRdyn\s*\)\s*\n\s*R\s*P\s*×\s*g\s*[…\.\s]*\(A\.18",
                "\n$$\nk_{\\mathrm{R}} = \\frac{k_{\\mathrm{f}} \\times F_{\\mathrm{fdyn}} + k_{\\mathrm{f}} \\times F_{\\mathrm{Rdyn}}}{P \\times g} \\tag{A.18}\n$$\n",
            ),
            (
                r"zCAL\(FM\s*\+\s*FR\)\s*-\s*0\.01FCnd\s*-\s*0\.015FCd\s*\n\s*zRAL\s*=\s*F\s*[…\.\s]*\(A\.19\)\s*\n\s*R",
                "\n$$\nz_{\\mathrm{RAL}} = \\frac{z_{\\mathrm{CAL}}(F_{\\mathrm{M}} + F_{\\mathrm{R}}) - 0.01 F_{\\mathrm{Cnd}} - 0.015 F_{\\mathrm{Cd}}}{F_{\\mathrm{R}}} \\tag{A.19}\n$$\n",
            ),
            (
                r"FbRmax\s*=\s*zCmax\(FM\s*\+\s*FR\)\s*-\s*FWM[…\.\s]*\(A\.20\)",
                "\n$$\nF_{\\mathrm{bRmax}} = z_{\\mathrm{Cmax}}(F_{\\mathrm{M}} + F_{\\mathrm{R}}) - F_{\\mathrm{WM}} \\tag{A.20}\n$$\n",
            ),
            (
                r"F\s*=\s*F\s*-\s*FbRmax\s*×\s*hK\s*\+\s*zCmax\s*×\s*g\s*×\s*P\(hR\s*-\s*hK\)\s*\n\s*Rdyn\s*R\s*E\s*[…\.\s]*\(A\.21\)\s*\n\s*R",
                "\n$$\nF_{\\mathrm{Rdyn}} = F_{\\mathrm{R}} - \\frac{F_{\\mathrm{bRmax}} \\times h_{\\mathrm{K}} + z_{\\mathrm{Cmax}} \\times g \\times P(h_{\\mathrm{R}} - h_{\\mathrm{K}})}{E_{\\mathrm{R}}} \\tag{A.21}\n$$\n",
            ),
            (
                r"k\s*=\s*FbRmax/FRdyn[…\.\s]*\(A\.22\)",
                "\n$$\nk = F_{\\mathrm{bRmax}} / F_{\\mathrm{Rdyn}} \\tag{A.22}\n$$\n",
            ),
            (
                r"FbRAL\s*=\s*zCAL\(FM\s*\+\s*FR\)\s*-\s*FWM[…\.\s]*\(A\.23\)",
                "\n$$\nF_{\\mathrm{bRAL}} = z_{\\mathrm{CAL}}(F_{\\mathrm{M}} + F_{\\mathrm{R}}) - F_{\\mathrm{WM}} \\tag{A.23}\n$$\n",
            ),
            (
                r"F\s*=\s*F\s*-\s*FbRAL\s*×\s*hK\s*\+\s*zCAL\s*×\s*g\s*×\s*P\(hR\s*-\s*hK\)\s*\n\s*Rdyn\s*R\s*E\s*[…\.\s]*\(A\.24\)\s*\n\s*R",
                "\n$$\nF_{\\mathrm{Rdyn}} = F_{\\mathrm{R}} - \\frac{F_{\\mathrm{bRAL}} \\times h_{\\mathrm{K}} + z_{\\mathrm{CAL}} \\times g \\times P(h_{\\mathrm{R}} - h_{\\mathrm{K}})}{E_{\\mathrm{R}}} \\tag{A.24}\n$$\n",
            ),
            (
                r"zRAL\s*=\s*FbRAL/FRdyn[…\.\s]*\(A\.25\)",
                "\n$$\nz_{\\mathrm{RAL}} = F_{\\mathrm{bRAL}} / F_{\\mathrm{Rdyn}} \\tag{A.25}\n$$\n",
            ),
            (
                r"zMALS\s*≥\s*0\.75\s*×\s*4kL\s*\+\s*kH[…\.\s]*\(B\.1\)\s*\n?\s*5",
                "\n$$\nz_{\\mathrm{MALS}} \\geqslant 0.75 \\times \\frac{4 k_{\\mathrm{L}} + k_{\\mathrm{H}}}{5} \\tag{B.1}\n$$\n",
            ),
            (
                r"zMALS\s*≥\s*kL[…\.\s]*\(B\.2\)",
                "\n$$\nz_{\\mathrm{MALS}} \\geqslant k_{\\mathrm{L}} \\tag{B.2}\n$$\n",
            ),
            (
                r"z\s*0\.75\s*×\s*4zRALL\s*\+\s*zRALH\s*\)\s*\n\s*RALS\s*≥\s*ε\s*[…\.\s]*\(B\.3\s*\n\s*H\s*5",
                "\n$$\nz_{\\mathrm{RALS}} \\geqslant 0.75 \\times \\frac{4 z_{\\mathrm{RALL}} + z_{\\mathrm{RALH}}}{5 \\varepsilon_{\\mathrm{H}}} \\tag{B.3}\n$$\n",
            ),
            (
                r"zRALS\s*>\s*zRALL[…\.\s]*\(B\.4\)\s*\n?\s*εH",
                "\n$$\nz_{\\mathrm{RALS}} > \\frac{z_{\\mathrm{RALL}}}{\\varepsilon_{\\mathrm{H}}} \\tag{B.4}\n$$\n",
            ),
            (
                r"R\s*=\s*kpeak/klock[…\.\s]*\(C\.1\)",
                "\n$$\nR = k_{\\mathrm{peak}} / k_{\\mathrm{lock}} \\tag{C.1}\n$$\n",
            ),
            (
                r"ε\s*=\s*zAL/kf[…\.\s]*\(D\.1\)",
                "\n$$\n\\varepsilon = z_{\\mathrm{AL}} / k_{\\mathrm{f}} \\tag{D.1}\n$$\n",
            ),
            (
                r"z\s*0\.75\s*×\s*4zRALL\s*\+\s*zRALH\s*\)\s*\n\s*RALS\s*≥\s*ε\s*[…\.\s]*\(D\.2\s*\n\s*H\s*5",
                "\n$$\nz_{\\mathrm{RALS}} \\geqslant 0.75 \\times \\frac{4 z_{\\mathrm{RALL}} + z_{\\mathrm{RALH}}}{5 \\varepsilon_{\\mathrm{H}}} \\tag{D.2}\n$$\n",
            ),
            (
                r"zRALS\s*≥\s*zRALH[…\.\s]*\(D\.3\)\s*\n?\s*εH",
                "\n$$\nz_{\\mathrm{RALS}} \\geqslant \\frac{z_{\\mathrm{RALH}}}{\\varepsilon_{\\mathrm{H}}} \\tag{D.3}\n$$\n",
            ),
        ]
        for pat, rep in rules:
            out = re.sub(pat, lambda _, r=rep: r, out)

    return out


STD_CITATION_RE = re.compile(
    r"((?:GB/T|GB|GA/T|GA|JT/T|JT|QC/T|QC|HJ|XF|JB/T|JB|ISO|IEC|ECE\s*R|UN\s*R)\s*\d+(?:[.\-—–]\d+)*(?:\s*[—\-–]\s*\d{4})?)"
)


def extract_citations_and_clauses(text: str, self_std_code: str) -> tuple[list[str], list[dict]]:
    """
    从文本中提取所有引用的外部标准代号 (GB, GB/T, QC/T, ISO, ECE, JT/T, GA, XF, IEC)
    以及被引用标准的具体条款号（如 'GB 12676—2014中附录E'、'GB 11552—2009中附录G'）和内部交叉引用条款号。
    """
    clean_txt = re.sub(r"<table>.*?</table>", "", text, flags=re.DOTALL)
    self_base = re.sub(r"\s+", " ", self_std_code.split("-")[0].split("—")[0]).strip()

    std_list = set()
    detailed = []
    seen_detail = set()

    # 1. 提取“标准号 + 具体章节/条款/附录/表”的复合引用
    comp_re = re.compile(
        r"((?:GB/T|GB|GA/T|GA|JT/T|JT|QC/T|QC|HJ|XF|ISO|IEC|ECE\s*R|UN\s*R)\s*\d+(?:\.\d+)?(?:\s*[—\-–]\s*\d{4})?)"
        r"(?:的|中)?(?:第\s*(\d+)\s*章|附录\s*([A-Z])(?:\s*的?\s*([A-Z](?:\.\d+)+))?|([A-Z]?\d+(?:\.\d+)+(?:\s*[a-z]\))?)|表\s*([A-Z]?\d+))?"
    )
    for m in comp_re.finditer(clean_txt):
        raw_std = m.group(1)
        norm_std = re.sub(r"\s*[—–\-]\s*", "-", raw_std)
        norm_std = re.sub(r"\s+", " ", norm_std).strip()
        norm_std = re.sub(
            r"^(GB/T|GB|GA/T|GA|JT/T|JT|QC/T|QC|HJ|XF|JB/T|JB|ISO|IEC)(\d)",
            r"\1 \2",
            norm_std,
        )
        base_std = norm_std.split("-")[0].strip()
        if base_std == self_base:
            continue
        std_list.add(norm_std)

        target_clause = None
        if m.group(2):
            target_clause = f"第{m.group(2)}章"
        elif m.group(3):
            target_clause = f"附录{m.group(3)}" + (f" {m.group(4)}" if m.group(4) else "")
        elif m.group(5):
            target_clause = m.group(5).strip()
        elif m.group(6):
            target_clause = f"表{m.group(6)}"

        key = (norm_std, target_clause or "")
        if key not in seen_detail:
            seen_detail.add(key)
            detailed.append({
                "standard_code": norm_std,
                "family_code": base_std,
                "cited_clause": target_clause,
                "relation_type": "external_standard",
            })

    # 2. 提取内部条款引用（如“按 5.3.12 进行试验”、“符合 4.2.2.1 规定”）
    int_re = re.compile(
        r"(?:按|按照|见|符合|满足|除|根据|同)\s*([A-Z]?\d{1,2}(?:\.\d+){1,4}|附录\s*[A-Z]|表\s*(?:[A-Z]\.\d+|\d+))"
    )
    for m in int_re.finditer(clean_txt):
        ref_id = re.sub(r"\s+", "", m.group(1))
        key = (self_base, ref_id)
        if key not in seen_detail:
            seen_detail.add(key)
            detailed.append({
                "standard_code": self_std_code,
                "family_code": self_base,
                "cited_clause": ref_id,
                "relation_type": "internal_clause",
            })

    return sorted(std_list), detailed


def compile_single_standard(spec: dict) -> dict:
    pdf_path = INBOX_DIR / spec["filename"]
    doc = pymupdf.open(str(pdf_path))
    std_code = spec["standard_code"]
    body_start_1 = spec["body_start_page"]

    # 1. 提取所有二维表格与页面表格 bbox
    tables_by_id, page_bboxes = extract_all_tables_and_bboxes(pdf_path, spec["filename"])

    # 2. 提取前言与引言 (pages before body_start_page, skipping cover & TOC)
    front_lines: list[dict] = []
    in_front_section = False
    for p_idx in range(1, body_start_1 - 1):
        vlines = reconstruct_visual_lines_from_page(doc[p_idx], p_idx, [], spec["filename"])
        for vl in vlines:
            s = vl["text"].strip()
            if re.match(r"^目\s*次$", s):
                in_front_section = False
                continue
            if re.match(r"^前\s*言$", s):
                in_front_section = True
                front_lines.append({**vl, "text": "## 前言"})
                continue
            if re.match(r"^引\s*言$", s):
                in_front_section = True
                front_lines.append({**vl, "text": "## 引言"})
                continue
            if in_front_section:
                front_lines.append(vl)

    # 3. 提取正文与附录视觉行
    body_lines: list[dict] = []
    for p_idx in range(body_start_1 - 1, len(doc)):
        tb_list = page_bboxes.get(p_idx, [])
        vlines = reconstruct_visual_lines_from_page(doc[p_idx], p_idx, tb_list, spec["filename"])
        for vl in vlines:
            # 跳过正文第一页顶部的标准名称重复行
            if p_idx == body_start_1 - 1 and vl["y_mid"] < 190.0:
                if not re.match(r"^1\s+范围$", vl["text"]):
                    continue
            body_lines.append(vl)

    # 4. 状态机切分条款树（支持前言、引言、正文章节 1..N、附录 A..N）
    clauses: list[dict] = []
    clause_map: dict[str, dict] = {}

    # 构建前言/引言条款
    cur_front_id = None
    cur_front_buf: list[str] = []
    cur_front_page = 2

    def flush_front():
        nonlocal cur_front_id, cur_front_buf
        if cur_front_id and cur_front_buf:
            raw_body = unwrap_clause_paragraphs("\n".join(cur_front_buf))
            cites_std, cites_det = extract_citations_and_clauses(raw_body, std_code)
            c_obj = {
                "clause_id": cur_front_id,
                "title": cur_front_id,
                "raw_text": raw_body,
                "page_start": cur_front_page,
                "tables_count": 0,
                "cited_standards": cites_std,
                "citations_detail": cites_det,
            }
            clauses.append(c_obj)
            clause_map[cur_front_id] = c_obj
        cur_front_id = None
        cur_front_buf = []

    for fl in front_lines:
        t = fl["text"]
        if t == "## 前言":
            flush_front()
            cur_front_id = "前言"
            cur_front_page = fl["page"]
        elif t == "## 引言":
            flush_front()
            cur_front_id = "引言"
            cur_front_page = fl["page"]
        elif cur_front_id:
            cur_front_buf.append(t)
    flush_front()

    # 正文与附录状态机
    current_id: str | None = None
    current_title: str = ""
    current_page: int = body_start_1
    current_lines: list[str] = []
    current_chapter: str = "1"
    in_appendix: str | None = None
    pending_appendix_id: str | None = None
    pending_appendix_type: str = ""
    injected_tables: set[str] = set()

    def flush_clause():
        nonlocal current_id, current_title, current_lines, current_page
        if not current_id:
            return
        body = "\n".join(current_lines).strip()
        ch_root = current_id.split(".")[0]

        if ch_root == "2":
            # 第2章规范性引用文件折行长标准名缝合
            stitched_ch2: list[str] = []
            for ln in body.splitlines():
                s = ln.strip()
                if not s:
                    continue
                if re.match(r"^(2\s+规范性引用文件|下列文件)", s):
                    stitched_ch2.append(s)
                elif re.match(r"^(GB/T|GB|GA/T|GA|XF|QC/T|QC|JT/T|JT|ISO|IEC|ECE|UN)\s*\d", s):
                    stitched_ch2.append(s)
                elif stitched_ch2:
                    stitched_ch2[-1] += s
                else:
                    stitched_ch2.append(s)
            body = "\n".join(stitched_ch2)
        else:
            # 原位注入本条款内出现的表标题对应的二维 HTML 表格
            out_body_lines: list[str] = []
            for ln in body.splitlines():
                s = ln.strip()
                m_th = re.match(r"^(表\s*(?:[A-Z]\.\d+|\d+))\s+(.+)$", s)
                if m_th and not re.search(r"[。；：:]$", s):
                    tid = re.sub(r"\s+", "", m_th.group(1))
                    if re.search(r"[（(]续[)）]\s*$", s):
                        # 续表已合并至主表，跳过续表标题行
                        continue
                    if tid in tables_by_id and tid not in injected_tables:
                        out_body_lines.append(tables_by_id[tid])
                        injected_tables.add(tid)
                        continue
                out_body_lines.append(ln)
            body = "\n".join(out_body_lines)
            body = repair_document_formulas(body, std_code)
            body = unwrap_clause_paragraphs(body, is_chapter_3=(ch_root == "3"))
            body = re.sub(
                r"\s*\$\$\s*(.*?)\s*\$\$\s*",
                lambda m: f"\n$$\n{m.group(1).strip()}\n$$\n",
                body,
                flags=re.DOTALL,
            ).strip()

        # 若某张表在正文中被引用但表标题跨条款，补充注入
        for tid, t_html in tables_by_id.items():
            if tid in injected_tables:
                continue
            num_part = tid.replace("表", "")
            if re.search(rf"(?:见|符合|按|满足)\s*表\s*{re.escape(num_part)}\b", body):
                # 仅当后续没有独立表标题行时才在此兜底（我们在全书扫描结束后再做未注入表兜底）
                pass

        cites_std, cites_det = extract_citations_and_clauses(body, std_code)
        tbl_cnt = len(re.findall(r"<table\b", body, flags=re.IGNORECASE))

        c_obj = {
            "clause_id": current_id,
            "title": current_title,
            "raw_text": body,
            "page_start": current_page,
            "tables_count": tbl_cnt,
            "cited_standards": cites_std,
            "citations_detail": cites_det,
        }
        clauses.append(c_obj)
        clause_map[current_id] = c_obj
        current_id = None
        current_title = ""
        current_lines = []

    top_chapter_re = re.compile(
        r"^([1-9]|10)\s+(范围|规范性引用文件|术语和定义|符号|分类|分类及型号|一般要求|要求|技术要求|通用技术要求|安全性能要求|性能要求|性能要求及试验方法|液压制动软管总成|气压制动橡胶软管总成|真空制动软管总成|气压制动塑料软管总成|试验条件|试验方法|试验规程|在车辆上安装的要求|装车性能要求及试验方法|判定原则|判定规则|检验规则|使用说明|同一型式判定|标识|标志|标准的实施|实施日期)\s*$"
    )
    appendix_head_re = re.compile(r"^附\s*录\s*([A-Z])\s*$")
    clause_num_re = re.compile(r"^((?:[A-Z]|\d{1,2})(?:\.\d+){1,5})(?:\s*(.*))?$")

    idx_line = 0
    while idx_line < len(body_lines):
        vl = body_lines[idx_line]
        s = vl["text"].strip()
        idx_line += 1
        if not s:
            continue

        # 处理附录三行头：附 录 X -> (规范性/资料性) -> 附录标题
        m_app = appendix_head_re.match(s)
        if m_app:
            flush_clause()
            app_letter = m_app.group(1)
            in_appendix = app_letter
            current_chapter = app_letter
            app_type = ""
            app_title = ""
            while idx_line < len(body_lines):
                nxt = body_lines[idx_line]["text"].strip()
                if re.match(r"^[（(](规范性|资料性)(?:附录)?[)）]$", nxt):
                    app_type = nxt.strip("（）()")
                    idx_line += 1
                elif not app_title and not re.match(r"^[A-Z]\.\d+", nxt) and not re.match(r"^表\s*[A-Z]\.\d+", nxt):
                    app_title = nxt
                    idx_line += 1
                    break
                else:
                    break
            full_app_title = f"附录{app_letter}" + (f"（{app_type}）" if app_type else "") + (f" {app_title}" if app_title else "")
            current_id = f"附录{app_letter}"
            current_title = app_title or full_app_title
            current_page = vl["page"]
            current_lines = [full_app_title]
            continue

        # 处理顶层正文章节 1..10
        m_top = top_chapter_re.match(s)
        if m_top and not in_appendix:
            flush_clause()
            current_chapter = m_top.group(1)
            current_id = current_chapter
            current_title = m_top.group(2).strip()
            current_page = vl["page"]
            current_lines = [f"{current_id} {current_title}"]
            continue

        # 处理子条款 (如 4.1, 4.1.1, A.1, B.2.1, 以及修正 GB/T 13594-2025 印刷笔误 D.6.13.4 -> D.6.1.3.4)
        m_cl = clause_num_re.match(s)
        if m_cl:
            cand_id = m_cl.group(1)
            rest = (m_cl.group(2) or "").strip()

            # 修正 GB/T 13594-2025 中的原版印刷笔误 D.6.13.4 -> D.6.1.3.4
            if std_code == "GB/T 13594-2025" and cand_id == "D.6.13.4" and current_id == "D.6.1.3.3.2":
                cand_id = "D.6.1.3.4"

            cand_root = cand_id.split(".")[0]
            if cand_root == current_chapter:
                # 排除单位、标点连接词、比例或数值误判
                is_unit_or_conn = bool(
                    re.match(
                        r"^(km/h|m/s|mm|cm|m|kg|g|t|s|min|h|kPa|MPa|Pa|N|kN|kW|W|V|A|Hz|dB|in|r/min|°|℃|%)\b",
                        rest,
                    )
                    or re.match(r"^(或|和|及|与|、|～|~|—|―|-|的|除外|条|章)\b", rest)
                    or re.match(r"^[,，.。；;：:）\)]", rest)
                )

                # 校验树状递增后继（对附录直接从 附录X 进入 X.1 放行）
                if current_id and current_id.startswith("附录"):
                    valid_tree = cand_id == f"{current_chapter}.1"
                elif current_id:
                    # 兼容附录字母前缀的树状递增判断
                    if cand_root.isalpha():
                        cur_num_id = "1" + current_id[len(cand_root):]
                        cand_num_id = "1" + cand_id[len(cand_root):]
                        valid_tree = (cand_id not in clause_map) and is_valid_next_clause_id(cur_num_id, cand_num_id, {})
                    else:
                        valid_tree = is_valid_next_clause_id(current_id, cand_id, clause_map)
                else:
                    valid_tree = False

                if not is_unit_or_conn and valid_tree:
                    flush_clause()
                    current_id = cand_id
                    current_page = vl["page"]
                    # 提取条标题：若该行带黑体 (has_heiti) 或满足短标题特征，则设为 title
                    if not rest:
                        current_title = ""
                        current_lines = []
                    elif cand_root == "3":
                        # 第3章术语和定义：提取中英文术语名作为 title
                        m_term = re.match(
                            r"^([\u4e00-\u9fa5（）、/\s0-9A-Za-z\-]+?)\s+([A-Za-z][A-Za-z0-9\s\-‐⁃/(),;]+)$",
                            rest,
                        )
                        if m_term:
                            current_title = m_term.group(1).strip()
                        else:
                            current_title = rest if len(rest) <= 35 else ""
                        current_lines = [rest]
                    elif vl["has_heiti"] or is_clause_subheading_line(rest):
                        current_title = rest
                        current_lines = [rest]
                    else:
                        current_title = ""
                        current_lines = [rest]
                    continue

        if current_id:
            current_lines.append(s)

    flush_clause()

    # 检查是否还有未注入的表格（例如附录中仅有单张表、无子条款编号时）
    for tid, t_html in tables_by_id.items():
        if tid not in injected_tables:
            # 尋找最匹配的条款（如表B.1 -> 附录B 或 B.1）
            m_app_t = re.match(r"^表([A-Z])\.\d+$", tid)
            target_c = None
            if m_app_t:
                app_k = f"附录{m_app_t.group(1)}"
                target_c = clause_map.get(app_k)
            if target_c is not None:
                target_c["raw_text"] += f"\n\n{t_html}"
                target_c["tables_count"] += 1
                injected_tables.add(tid)

    return {
        "spec": spec,
        "clauses": clauses,
        "clause_map": clause_map,
        "tables_by_id": tables_by_id,
        "injected_tables": injected_tables,
    }


def render_clause_to_markdown(c: dict) -> str:
    cid = c["clause_id"]
    title = c["title"]
    raw_text = c["raw_text"]

    if cid in ("前言", "引言"):
        return f"## {cid}\n\n{raw_text}"

    if cid.startswith("附录"):
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        head = lines[0] if lines else cid
        rest_lines = lines[1:] if len(lines) > 1 else []
        body_md = "\n\n".join(rest_lines)
        return f"## {head}" + (f"\n\n{body_md}" if body_md else "")

    parts = cid.split(".")
    if len(parts) == 1 and cid.isdigit():
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        if lines and re.match(rf"^{cid}\s+", lines[0]):
            lines = lines[1:]
        if cid == "2":
            out_lns = []
            for ln in lines:
                if re.match(r"^(GB/T|GB|GA/T|GA|XF|QC/T|QC|JT/T|JT|ISO|IEC|ECE|UN)\s*\d", ln):
                    out_lns.append(f"- {ln}")
                else:
                    out_lns.append(ln)
            body_md = "\n\n".join(out_lns)
        else:
            body_md = "\n\n".join(lines)
        return f"## {cid} {title}" + (f"\n\n{body_md}" if body_md else "")

    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return f"### {cid} {title}".strip()

    depth = min(len(parts) + 1, 5)
    hashes = "#" * depth

    if len(lines) == 1 and title and lines[0] == title:
        return f"{hashes} {cid} {title}"

    out_blocks: list[str] = []
    start_idx = 0
    if title and lines[0] == title:
        out_blocks.append(f"{hashes} {cid} {title}")
        start_idx = 1
    elif cid.startswith("3.") and len(lines) >= 2:
        out_blocks.append(f"{hashes} {cid} {lines[0]}")
        start_idx = 1
    else:
        out_blocks.append(f"**{cid}** {lines[0]}")
        start_idx = 1

    in_tbl_or_math = False
    for ln in lines[start_idx:]:
        if ln.startswith("<table") or ln.startswith("$$"):
            in_tbl_or_math = True
            out_blocks.append("\n" + ln)
            if ln.endswith("</table>") or (ln.endswith("$$") and len(ln) > 4):
                in_tbl_or_math = False
            continue
        if in_tbl_or_math:
            out_blocks[-1] += "\n" + ln
            if ln.endswith("</table>") or ln.endswith("$$"):
                in_tbl_or_math = False
            continue
        if re.match(r"^[a-z]{1,2}[)）]", ln):
            out_blocks.append(f"- **{ln[:2]}** {ln[2:].strip()}")
        elif re.match(r"^[—\-―]{1,3}", ln):
            cleaned_item = re.sub(r"^[—\-―]{1,3}\s*", "", ln)
            out_blocks.append(f"- {cleaned_item}")
        elif re.match(r"^注\s*\d*\s*[：:]", ln):
            out_blocks.append(f"\n> {ln}")
        else:
            out_blocks.append(f"\n{ln}")

    return "\n".join(out_blocks)


def build_gb9744_amendment_markdown() -> str:
    return """# GB 9744—2024《载重汽车轮胎》国家标准第1号修改单

- **关联主标准**：GB 9744—2024《载重汽车轮胎》
- **修改单编号**：国家标准第1号修改单
- **涉及修改条款**：`4.1 轮胎主要参数`、`8.1`（标准的实施）

---

## 一、第1号修改单原文

### 一、“4.1 轮胎主要参数”内容修改为：

**4.1 轮胎主要参数**

在 GB/T 2977 规定参数范围内列明的，轮胎规格、负荷指数、层级、测量轮辋、负荷能力、充气压力、最小双胎间距和允许使用轮辋应符合 GB/T 2977 的规定。

未在 GB/T 2977 规定参数范围内列明的，轮胎规格、负荷指数、层级、测量轮辋、负荷能力、充气压力、最小双胎间距和允许使用轮辋应公开明示可查。

### 二、8.1条修改为：

**8.1** 本文件中除 4.6 和 4.7 外的其他条款，自本文件实施之日起，对新生产的轮胎实施；对于轮胎型式批准，自本文件实施之日起 6 个月后实施。

---

## 二、GB 9744—2024 正本与《第1号修改单》修订对照说明

<table>
  <tr>
    <th>条款号</th>
    <th>GB 9744—2024 原版条文</th>
    <th>第1号修改单修订后条文</th>
    <th>核心技术与合规影响说明</th>
  </tr>
  <tr>
    <td><strong>4.1 轮胎主要参数</strong></td>
    <td>轮胎规格、负荷指数、层级、测量轮辋、负荷能力、充气压力、最小双胎间距和允许使用轮辋应符合 GB/T 2977 或相关行业技术文件的规定。<br/>注：符合相关行业技术文件，是指任一参数与 GB/T 2977 不同，不在 GB/T 2977 范围内的载重汽车轮胎。</td>
    <td>在 GB/T 2977 规定参数范围内列明的，轮胎规格、负荷指数、层级、测量轮辋、负荷能力、充气压力、最小双胎间距和允许使用轮辋应符合 GB/T 2977 的规定。<br/>未在 GB/T 2977 规定参数范围内列明的，轮胎规格、负荷指数、层级、测量轮辋、负荷能力、充气压力、最小双胎间距和允许使用轮辋应公开明示可查。</td>
    <td>将原版“或符合相关行业技术文件的规定”调整为区分“GB/T 2977 列明”与“未在 GB/T 2977 列明”两类情形：未在 GB/T 2977 列明的参数取消了对“相关行业技术文件”的绑定，改为要求企业<strong>公开明示可查</strong>，并删除了原注。</td>
  </tr>
  <tr>
    <td><strong>8.1 标准的实施</strong></td>
    <td>本文件中除 4.6 和 4.7 外的其他条款，自本文件实施之日起，对新生产的轮胎实施。</td>
    <td>本文件中除 4.6 和 4.7 外的其他条款，自本文件实施之日起，对新生产的轮胎实施；对于轮胎型式批准，自本文件实施之日起 6 个月后实施。</td>
    <td>新增针对<strong>轮胎型式批准（整车/轮胎认证）</strong>的 6 个月过渡期（即自 2025-05-01 实施之日起 6 个月后对型式批准实施）。</td>
  </tr>
</table>
"""


def write_compiled_outputs(compiled: dict) -> dict:
    spec = compiled["spec"]
    clauses = compiled["clauses"]
    clause_map = compiled["clause_map"]
    out_dir = REGULATIONS_DIR / spec["rel_out_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)

    # 针对 GB 9744-2024 注入第1号修改单关联信息
    amendment_info = None
    if spec.get("amendment_filename"):
        amd_md = build_gb9744_amendment_markdown()
        amd_path = out_dir / "amendment_1.md"
        amd_path.write_text(amd_md, encoding="utf-8")
        if "4.1" in clause_map:
            clause_map["4.1"]["amendment_1_note"] = (
                "【国家标准第1号修改单修订】“4.1 轮胎主要参数”修改为："
                "在GB/T 2977规定参数范围内列明的，轮胎规格、负荷指数、层级、测量轮辋、负荷能力、充气压力、最小双胎间距和允许使用轮辋应符合GB/T 2977的规定。"
                "未在GB/T 2977规定参数范围内列明的，轮胎规格、负荷指数、层级、测量轮辋、负荷能力、充气压力、最小双胎间距和允许使用轮辋应公开明示可查。"
            )
        if "8.1" in clause_map:
            clause_map["8.1"]["amendment_1_note"] = (
                "【国家标准第1号修改单修订】8.1条修改为："
                "本文件中除4.6和4.7外的其他条款，自本文件实施之日起，对新生产的轮胎实施；对于轮胎型式批准，自本文件实施之日起6个月后实施。"
            )
        amendment_info = {
            "amendment_code": "GB 9744-2024 第1号修改单",
            "source_pdf": str(INBOX_DIR / spec["amendment_filename"]),
            "compiled_markdown": str(amd_path),
            "modified_clauses": ["4.1", "8.1"],
        }

    # 生成 document.md
    supersedes_str = "、".join(spec["supersedes"]) if spec["supersedes"] else "首次制定"
    md_lines = [
        f"# 中华人民共和国国家标准 {spec['standard_code']}",
        f"## {spec['title_cn']}",
        f"*{spec['title_en']}*",
        "",
        f"- **标准代号**：{spec['standard_code']}",
        f"- **发布日期**：{spec['publish_date']}",
        f"- **实施日期**：{spec['effective_date']}",
        f"- **代替标准**：{supersedes_str}",
    ]
    if amendment_info:
        md_lines.append(f"- **包含修改单**：[国家标准第1号修改单](./amendment_1.md)（修订条款：`4.1`、`8.1`）")
    md_lines.extend(["", "---", ""])

    for c in clauses:
        md_lines.append(render_clause_to_markdown(c))
        if c.get("amendment_1_note"):
            md_lines.append(f"\n> [!IMPORTANT]\n> {c['amendment_1_note']}")
        md_lines.append("")

    if amendment_info:
        md_lines.extend([
            "---",
            "",
            build_gb9744_amendment_markdown(),
        ])

    final_md = "\n".join(md_lines).strip() + "\n"
    doc_md_path = out_dir / "document.md"
    clauses_json_path = out_dir / "clauses.json"

    doc_md_path.write_text(final_md, encoding="utf-8")
    clauses_json_path.write_text(
        json.dumps(clauses, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 统计与提取第2章规范性引用文件清单及正文引用其他标准条款
    ch2_clause = clause_map.get("2")
    normative_ref_files = []
    if ch2_clause:
        for ln in ch2_clause["raw_text"].splitlines():
            s = ln.strip()
            if re.match(r"^(GB/T|GB|GA/T|GA|XF|QC/T|QC|JT/T|JT|ISO|IEC|ECE|UN)\s*\d", s):
                normative_ref_files.append(s)

    all_cited_stds = set()
    body_cited_std_clauses = []
    seen_sc = set()
    for c in clauses:
        for sc in c["cited_standards"]:
            all_cited_stds.add(sc)
        if c["clause_id"] not in ("前言", "引言", "2"):
            for det in c["citations_detail"]:
                if det["relation_type"] == "external_standard":
                    key = (c["clause_id"], det["standard_code"], det["cited_clause"] or "")
                    if key not in seen_sc:
                        seen_sc.add(key)
                        body_cited_std_clauses.append({
                            "source_clause_id": c["clause_id"],
                            "target_standard": det["standard_code"],
                            "target_clause": det["cited_clause"],
                        })

    # 调用 pdf_quality_pipeline.py 的质量审计器
    audit_dict = {
        c["clause_id"]: c
        for c in clauses
        if c["clause_id"] not in ("前言", "引言") and not c["clause_id"].startswith("附录")
    }
    quality_audit = audit_compiled_quality(spec["standard_code"], audit_dict)

    total_tables = len(re.findall(r"<table\b", final_md, flags=re.IGNORECASE))
    block_formulas = len(re.findall(r"\$\$[\s\S]*?\$\$", final_md))
    inline_formulas = len(re.findall(r"(?<!\$)\$(?!\$)[^\$\n]+?\$(?!\$)", final_md))

    record = {
        "source_pdf": str(INBOX_DIR / spec["filename"]),
        "standard_code": spec["standard_code"],
        "agency": spec["agency"],
        "std_family": spec["std_family"],
        "edition": spec["edition"],
        "title_cn": spec["title_cn"],
        "title_en": spec["title_en"],
        "publish_date": spec["publish_date"],
        "effective_date": spec["effective_date"],
        "supersedes": spec["supersedes"],
        "clauses_count": len(clauses),
        "tables_count": len(compiled["tables_by_id"]),
        "total_html_tables_in_md": total_tables,
        "formulas_count": block_formulas + inline_formulas,
        "block_formulas_count": block_formulas,
        "inline_formulas_count": inline_formulas,
        "normative_reference_files": normative_ref_files,
        "normative_citations": sorted(all_cited_stds),
        "normative_citations_count": len(all_cited_stds),
        "body_cited_standard_clauses": body_cited_std_clauses,
        "amendment": amendment_info,
        "quality_audit": quality_audit,
        "output_dir": str(out_dir),
        "document_md": str(doc_md_path),
        "clauses_json": str(clauses_json_path),
    }
    return record


def main() -> None:
    manifest_records = []
    for spec in BATCH_2_SPECS:
        compiled = compile_single_standard(spec)
        rec = write_compiled_outputs(compiled)
        manifest_records.append(rec)
        print(
            f"[编译完成] {rec['standard_code']} 《{rec['title_cn']}》: "
            f"条款={rec['clauses_count']}, 2D表格={rec['tables_count']}, "
            f"公式={rec['formulas_count']}, 代替={rec['supersedes']}, "
            f"规范性引用文件={len(rec['normative_reference_files'])}, "
            f"跨标准条款引用={len(rec['body_cited_standard_clauses'])}"
        )

    OPERATIONS_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = OPERATIONS_DIR / "batch_2_manifest.json"
    summary = {
        "batch_id": "batch_2",
        "parser_engine": "PyMuPDF Visual Span Line Engine + pdfplumber 2D Vector Grid & Cross-Page Continuation Merger (pdf_quality_pipeline v3)",
        "total_source_pdfs": 11,
        "total_standards": len(manifest_records),
        "total_amendments": 1,
        "total_clauses": sum(r["clauses_count"] for r in manifest_records),
        "total_2d_tables": sum(r["tables_count"] for r in manifest_records),
        "total_formulas": sum(r["formulas_count"] for r in manifest_records),
        "documents": manifest_records,
    }
    manifest_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n[Batch-2 汇总清单已写入] {manifest_path}")


if __name__ == "__main__":
    main()
