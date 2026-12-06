#!/usr/bin/env python3
"""
中国汽车法规准入与同一型式判定智能工作台 - Web 后端 API 服务 (engine/api_server.py)
架构特点：
1. 零第三方重型框架依赖（基于 Python 标准库 http.server.ThreadingHTTPServer + sqlite3 + urllib.request），
   在任何 Mac / Linux / Windows 环境下毫秒级启动，无需担心 pip 依赖冲突；
2. 确定性四层连坐召回路由器 (Deterministic 4-Layer Co-Retrieval Router)：
   - 根据用户在网页勾选的【车型分类 (乘用车/商用货车/客车/挂车/专用车)】、【动力类型 (传统燃油/新能源/氢能)】、
     【业务场景 (视同判定/限值查表/跨部委冲突)】及【16大子系统桶】，自动从 homologation.db、fu3_structured_rules.json、
     cross_regulation_conflict_audit.json 中将同桶关联标准、原版 HTML 二维表格与冲突预警一次性配齐；
3. 默认对接高级旗舰模型 (Flagship LLM First)：
   - 原生支持 Google Gemini API (OpenAI 兼容端点 https://generativelanguage.googleapis.com/v1beta/openai/，
     默认使用套餐赠金支持的旗舰模型 gemini-2.5-pro，亦可一键切 gemini-2.5-flash / deepseek-reasoner / claude-sonnet)；
   - 支持从项目根目录 .env 读取，或由用户在网页右上角【API 配置】弹窗中实时填入并持久化；
   - 若尚未填入 API Key，自动启用【本地确定性规则与法典合成引擎】，依然能秒级输出结构化法规判定、原版二维表格与跨部委冲突对照！
"""

import argparse
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from qa_issue_tracker import (
    append_issue,
    auto_detect_and_record_issues,
    ensure_ledger_initialized,
    load_all_issues,
    match_expert_corrections,
    update_issue,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
KB_ROOT = PROJECT_ROOT / "knowledge_base"
DB_PATH = KB_ROOT / "homologation.db"
OPS_DIR = KB_ROOT / "operations"
GONGGAO_DIR = KB_ROOT / "regulations" / "CN" / "MIIT" / "Gonggao_Access_SameType" / "editions" / "2026"
WEB_DIR = PROJECT_ROOT / "web"
ENV_FILE = PROJECT_ROOT / ".env"

DEFAULT_GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_FLAGSHIP_MODEL = "gemini-2.5-pro"

# ---------------------------------------------------------------------------
# 1. 领域分类与 16 大子系统连坐召回映射字典
# ---------------------------------------------------------------------------

VEHICLE_CATEGORY_PROFILES: dict[str, dict[str, Any]] = {
    "ALL": {
        "label": "全车型综合 (M/N/O全系)",
        "codes": ["M1", "M2", "M3", "N1", "N2", "N3", "O1", "O2", "O3", "O4"],
        "prompt_guidance": "全面覆盖乘用车（M1）、客车（M2/M3）、货车与牵引车（N1/N2/N3）及挂车（O类），在回答时明确区分不同车型类别的差异化限值与适用边界。",
    },
    "PASSENGER_M1": {
        "label": "乘用车 (M1类)",
        "codes": ["M1", "乘用车"],
        "prompt_guidance": "重点聚焦 M1 类乘用车（含轿车、SUV、MPV）。优先引用乘用车适用条款（如制动优先指 GB 21670—2025 第47.3项，座椅含静态/动态/头枕吸能/行李冲击 GB 15083，安全带固定点按 M1 类 13500N×2 + 20倍座椅自重，AEBS 关注轻型车 GB 39901 行人/自行车横穿等），主动过滤纯重型货车/挂车无关条款。",
    },
    "COMMERCIAL_TRUCK_N": {
        "label": "商用货车 / 半挂牵引车 (N1/N2/N3类)",
        "codes": ["N1", "N2", "N3", "载货汽车", "半挂牵引车", "自卸汽车", "货车"],
        "prompt_guidance": "重点聚焦商用载货汽车、自卸汽车与半挂牵引车（N1/N2/N3类）。除了工信部《公告》准入强标（如制动 GB 12676 第47.1项、转向 GB 17675—2025 第48项、驾驶室乘员保护 GB 26512 第A2项、重型油耗 GB 30510—2024 第74.5项、载重轮胎 GB 9744—2024+修改单1）外，必须同步联查【交通运输部道路运输达标要求（JT/T 719—2025 营运货车油耗双控 Q & Q'、JT/T 1242 商用车 AEBS、JT/T 1524 全景环视）】与【公安部上牌查验 GA 802/GA 801 4.5吨/6米轻中型边界】！",
    },
    "COMMERCIAL_BUS_M23": {
        "label": "商用客车 / 城市客车 (M2/M3类)",
        "codes": ["M2", "M3", "客车", "城市客车"],
        "prompt_guidance": "重点聚焦 M2/M3 类大中型客车、城市客车与校车。重点关注客车内饰材料燃烧特性（GB 38262 第B0项）、客车座椅及安全带固定点（M2 6750N+10倍自重 / M3 4500N+6.6倍自重）、商用车 ESC（GB/T 38185）、AEBS（GB 7258—2026 对 >11m 客车第13个月强制实施）、限速系统（GB 24545 第A5项）及重型油耗（GB 30510—2024 表3/表5）。",
    },
    "TRAILER_O": {
        "label": "挂车 / 汽车列车 (O1~O4类)",
        "codes": ["O1", "O2", "O3", "O4", "挂车", "半挂车"],
        "prompt_guidance": "重点聚焦 O1~O4 类半挂车、中置轴挂车及牵引杆挂车。关注挂车转向外摆值与轨迹圆（GB 17675—2025 4.2条）、挂车 ABS 附着系数利用率（GB/T 13594—2025 附录A.2）、外部照明与标志灯安装（GB 4785—2019 6米车长/2.1米车宽门槛）及汽车列车总质量（GCW）油耗匹配。",
    },
    "SPECIAL_VEHICLE": {
        "label": "专项作业车 / 消防车 / 改装车",
        "codes": ["专项作业车", "消防车", "专用车"],
        "prompt_guidance": "重点聚焦专项作业车、消防车（GB 7956.1—2025）及二类底盘改装车。特别注意：1) 专项作业车豁免 GB 30510—2024 重型油耗（第1章明确不适用）；2) 二类底盘改装车在《附3》中多处享有底盘视同豁免（如正面碰撞、驾驶室保护、制动、转向、EMC，或以最大迎风面积/最大整备质量车型为基础车型视同）；3) 公安部 GA 802—2019 对专项作业车按载货汽车划分重/中/轻/微型且规定除消防车外座位数不得超过9个。",
    },
}

POWERTRAIN_PROFILES: dict[str, dict[str, Any]] = {
    "ALL": {
        "label": "全动力类型 (燃油/纯电/混动/氢能)",
        "prompt_guidance": "同时兼顾传统内燃机（柴油/汽油）与新能源（BEV/PHEV/HEV/FCV）的差异化法规要求。",
    },
    "ICE": {
        "label": "传统燃油 / 燃气 (柴油/汽油/NG)",
        "prompt_guidance": "聚焦传统内燃机车型。重点关注柴油/汽油换算倍率冲突（如油耗 GB 30510 汽油×1.3倍 vs JT/T 719 汽油×1.2倍）、国六重型柴油排放（GB 17691—2018修改单：三元催化器贵金属 Pt/Pd/Rh 检测、CAL ID/CVN 防篡改、远程监控终端 HJ 1239.1~3 5m 定位精度）、汽油车双怠速/简易工况排放（GB 18285）、燃油箱安全（GB 18296 第66项 & 第59项排气管距离）。",
    },
    "NEV_BEV_PHEV": {
        "label": "新能源 (纯电动BEV / 插电混动PHEV / 混动HEV)",
        "prompt_guidance": "聚焦新能源汽车（纯电 BEV、插混 PHEV、混动 HEV）。重点关注：1)《附3》第E3项电动汽车安全（GB 18384—2020：B级高压部件如储能装置、驱动电机、电机控制器、转向电机控制器、DC/DC 等型号及生产企业绑定与选装全覆盖规则）、第E4项动力电池安全（GB 38031）、第E7项能耗与续驶里程；2) 重型混动 HEV 在 GB 30510—2024 中按 GB/T 19754—2021 测试（而在 JT/T 719—2025 中暂仅适用单一柴/汽油）；3) 电力再生制动与限速系统（电机限速 第A5.5项）。",
    },
    "FCV_H2": {
        "label": "氢能动力 (燃料电池FCV / 氢内燃机H2-ICE)",
        "prompt_guidance": "聚焦氢燃料电池汽车（FCV，《附3》第H5项）与氢燃料内燃机（H2-ICE）。特别注意本次入库的《GB 17691—2018修改单》已正式将氢燃料单一燃料及双燃料内燃机纳入国六排放体系（表D.7 基准氢纯度≥99.97%，免测 THC、CH4 及烟度）。",
    },
}

SCENE_PROFILES: dict[str, dict[str, Any]] = {
    "ALL": {
        "label": "智能综合诊断 (准入+视同+限值+冲突)",
        "prompt_guidance": "全方位回答用户的法规问题：既给出明确结论，又列出具体标准条款号、二维表格限值、同一型式视同边界以及跨部委冲突提醒。",
    },
    "SAMETYPE_EXEMPTION": {
        "label": "同一型式判定 / 换件改参数能否视同免做实验",
        "prompt_guidance": "核心聚焦工信部2026版《附3 同一型式判定技术条件》！严格按照行业惯例称呼为【第XX项】（去掉5.前缀，新旧版并存时默认锚定最新版）。必须逐条核对《附3》原子判据，明确分为：【🔴 必须重新做的实验】、【🟡 条件触发/需核查软件版本或选装覆盖的实验】、【🟢 可视同豁免免做的实验】三部分！",
    },
    "STANDARD_LIMIT_TEST": {
        "label": "强标技术限值、计算公式与试验方法查询",
        "prompt_guidance": "核心聚焦单行本国家标准/行业标准中的【第4章技术要求/限值表】与【第5章/附录试验方法】！必须给出精确的物理量数值、单位、加载方向、试验车速、持续时间、计算公式及合格判定红线。",
    },
    "CROSS_MINISTRY_CONFLICT": {
        "label": "跨部委双轨标准冲突核查 (工信部 vs 交通部 vs 公安部 vs 生态环境部)",
        "prompt_guidance": "核心聚焦跨部委法规协同与冲突检测！必须主动对比同一车型在【工信部公告准入 (GB / 附3)】、【交通运输部道路运输达标 (JT/T)】、【公安部交管查验与安检 (GA 801 / GA 802 / GB 38900)】、【生态环境部环保信息公开与监控 (HJ 1350 / HJ 1239 / GB 17691修改单)】四套体系下的指标差异、限值倒挂与过渡期时间差，给出取交集（最严包络线）的工程建议。",
    },
}

# 16 大子系统桶的“强制连坐召回配置” (Mandatory Co-Retrieval Bundles)
SUBSYSTEM_BUNDLES: dict[str, dict[str, Any]] = {
    "steering_system": {
        "label_cn": "转向系、线控转向与自动转向 (第48项)",
        "keywords": ["转向", "方向盘", "转向盘", "转向机", "转向器", "转弯半径", "转弯直径", "圈数", "回正", "线控转向", "ACSF", "17675"],
        "mandatory_families": ["GB 17675", "GB 7258", "GB/T 38185"],
        "fu3_keys": ["5.48.1.2", "5.48.1.1", "5.48.2.2", "5.48.3.2", "5.50", "5.57.1", "5.57.2", "5.28", "5.A2", "5.E3"],
        "priority_clauses": [
            ("GB 17675::2025", ["4.1.1", "4.1.2", "4.1.3", "4.3.1.4", "4.3.2", "5.2.1", "5.2.2", "5.2.4", "5.2.5"]),
            ("GB/T 38185::2019", ["5.1", "7.7.1.1", "A.2.2"]),
        ],
        "engineering_playbook": (
            "【转向系统跨标准耦合铁律】：\n"
            "1. 《附3》第48项（48.1.2 GB 17675—2025）硬性要求“转向器形式、型号及生产企业相同”，只要换转向机品牌/生产企业或型号，哪怕技术参数不变也必须重做第48.1项；\n"
            "2. 若转向机集成 EPS/电子控制器且控制器品牌/型号改变，连带触发第48.2项(转向EMC)、第48.3项(转向功能安全 附录D)、第50项(整车EMC GB 34660 窄带+抗扰)；但只要不改转向管柱和方向盘，第57项(转向机构伤害 GB 11557)、第28项(正碰)、第A2项(商用车驾驶室 GB 26512)均可视同豁免！\n"
            "3. 若方向盘总圈数从 N1 变为 N2（如3.5圈变3.0圈，平均转向角传动比减小14.3%）：① 机械增扭比下降，在 GB 17675—2025 第5.2.5条【助力失效/故障状态 20m半径转向圆】试验中，纯人力方向盘操纵力会按 N1/N2 比例刚性暴涨（3.5/3.0=+16.7%），极易突破表2红线（M1/M2/N1≤300N，N2≤400N，M3/N3≤450N）；② 第5.2.2条自动回正试验“最大转向角一半”对应的方向盘输入角参数改变；③ 跨系统冲击 GB/T 38185 ESC 控制器横摆角速度标定 Map！\n"
            "4. 【第48.1.1项 (GB 17675—2021老款) vs 第48.1.2项 (GB 17675—2025新款) 新老款实质对比（去编号/去年代号法则）】：\n"
            "   - **新老款实质完全一致的 6 项核心条件（不算变更！）**：① 轮距变化 < 5%；② 轴距相同或减少；③ 转向轴满载轴荷变化 ≤ 5%；④ 转向车轮布置形式相同；⑤ 转向器形式、型号及生产企业相同；⑥ 转向盘直径（或有效输入半径）相同或增加。\n"
            "   - **真正发生实质变更的仅 3 处**：① **电控系统软件版本放宽**（老款要求控制器硬件型号及软件版本均完全相同；新款48.1.2允许软件版本不同，只要不影响转向性能指标即可视同）；② **辅助转向装置（ASE）最大车轮转向角收紧**（老款为“相同或增加”，新款收紧为“必须相同”）；③ **全动力转向与功能安全拆分**（新款显式点名全动力/线控转向，并将功能安全独立拆分为第48.3.2项，绑定 GB 17675—2025 附录D）。"
        ),
    },
    "abs_esc_aebs": {
        "label_cn": "ABS / ESC / AEBS 自动紧急制动 (第81项)",
        "keywords": ["AEB", "AEBS", "自动紧急制动", "防抱制动", "ABS", "电子稳定", "ESC", "行人", "横穿", "自行车", "TTC", "碰撞预警", "38186", "1242", "13594", "38185"],
        "mandatory_families": ["GB/T 38186", "JT/T 1242", "GB/T 13594", "GB/T 38185", "GB 7258"],
        "fu3_keys": ["5.81", "5.81.1.1", "5.81.2", "5.81.3", "5.47.1", "5.47.3"],
        "priority_clauses": [
            ("GB/T 38186::2019", ["3.3", "3.7", "3.11", "4.2.1", "4.3.1", "4.3.2.1", "4.3.2.4", "4.3.2.5", "4.3.3.1", "4.3.3.3", "5.4.2", "5.5.2"]),
            ("JT/T 1242::2019_EN", ["5.2.1", "5.2.3", "5.3.1", "5.3.2", "5.3.3", "5.4.1", "5.4.2.1", "5.4.2.2", "7.4.5.1", "7.4.7.1", "7.4.7.3"]),
        ],
        "engineering_playbook": (
            "【AEBS 跨部委双轨冲突铁律】：\n"
            "1. 法规不按固定几米刹停考核，而是考核【TTC预计碰撞时间窗口 + 紧急制动减速度(≥4m/s²) + 碰撞前车速降幅 Δv 或完全避撞】；\n"
            "2. 行人横穿冲突：工信部 GB/T 38186—2019 仅考核 M/N/O 类机动车目标，完全不测行人！而交通部营运达标 JT/T 1242—2019 强制要求对行人最大探测距离 ≥60m（5.2.1条），并设有 7.4.7 行人横穿试验（自车 60±2km/h，假人从车道中心左侧 6m 处起步，经 1.5m 加速段在距碰撞点 L 4.5m 处达到 8±1km/h 横穿速度），要求 TTC>4.4s 禁报、紧急制动前 1.4s 一级预警、前 0.8s 二级红闪预警（行人预警需与车辆区分）、TTC<3.0s 启动紧急制动，碰撞时车速下降量 Δv ≥ 20km/h（5.4.2.2条）；\n"
            "3. 自行车横穿：两部2019版商用车标准均未含自行车，自行车横穿（15km/h）在 GB 7258—2026 第4.7.2条强制引用的轻型车 GB 39901（对标 UN R152）中考核；\n"
            "4. 车对车冲突：自车 80km/h 冲向静止车时，GB/T 38186 仅要求降速 Δv≥10km/h，而 JT/T 1242 要求 80km/h 降速 Δv≥30km/h（严3倍）且 40km/h 冲向静止车必须 100% 刹停零碰撞！"
        ),
    },
    "seat_restraint_anchorage": {
        "label_cn": "座椅强度、头枕、安全带与固定点 (第43项/第54项/第55项)",
        "keywords": ["座椅", "头枕", "靠背", "安全带", "固定点", "ISOFIX", "行李冲击", "调角器", "滑轨", "15083", "14166", "14167"],
        "mandatory_families": ["GB 15083", "GB 14167", "GB 14166"],
        "fu3_keys": ["5.43", "5.43.1.1", "5.43.1.2", "5.54.1", "5.54.2", "5.55.1", "5.55.2"],
        "priority_clauses": [
            ("GB 15083::2019", ["4.2.3", "4.2.4", "4.2.5", "4.2.6", "4.2.7", "4.10.1", "4.10.2", "4.10.4", "4.11.1", "5.2", "5.3.1", "5.3.2", "5.4.3.2", "5.4.3.3", "5.4.3.6"]),
            ("GB 14167::2024", ["4.5.1", "4.5.2", "4.5.4", "5.3.2", "5.3.3", "5.4.1.2", "5.4.2", "5.4.3", "5.4.4.2", "5.6.2.5"]),
        ],
        "engineering_playbook": (
            "【座椅静态与动态强度跨标准连坐铁律（GB 15083 + GB 14167 必须同查）】：\n"
            "1. 朝正前方（正面）的静态大拉力在《GB 14167—2024 安全带安装固定点》5.3~5.4条（向上10°±5°在60s或4s内加载并保持≥0.2s）：\n"
            "   - M1/N1类三点式：上模块(肩带) 13500N±200N + 下模块(腰带) 13500N±200N + 座椅总成质量×20倍水平向前惯性静力（25kg座椅总正面静拉力约 31,900N ≈ 3.25吨！）；\n"
            "   - M2/N2类：6750N + 6750N + 座椅质量×10倍；M3/N3类：4500N + 4500N + 座椅质量×6.6倍；两点式腰带 M1/N1 为 22250N + 20倍自重；ISOFIX 座椅惯性力也是 20倍座椅质量向前静拉。\n"
            "2. 朝正后方的静态力矩/推力在《GB 15083—2019 座椅及头枕强度》：5.2条靠背向后施加相对R点 530N·m 力矩；5.4.3条带头枕座椅先对靠背向后加 373N·m 定移位基准线，再对头枕顶下65mm处用165mm头型向后加 373N·m 力矩（头型最大后移量 X<102mm），最后加力至 890N 不断裂（890N不断裂可豁免5.2条530N·m试验）。\n"
            "3. 动态冲击在《GB 15083—2019》：5.3条对车体施加正向和反向 ≥20g、持续30ms 水平冲击（48~52km/h）；4.11条行李冲击用 2×18kg=36kg 样块 20g~28g 正碰砸靠背（靠背前移不超R点前100mm，头枕不超R点前150mm）；附录A头型(6.8kg)以24.1km/h撞击吸能（>80g持续时间≤3ms）。\n"
            "4. 结构完整与原有功能合格判据（GB 15083 4.2.5~4.2.7 & GB 14167 4.5.1~4.5.2）：允许永久变形和裂纹，但骨架/固定点/调角器/滑轨绝不能失效或试验中脱锁；普通调节允许卡死在原锁止位，但【允许或有助于乘员通过的逃生移位装置在试验后必须处于工作状态，至少能保证手动解锁移动一次】！"
        ),
    },
    "heavy_duty_fuel_consumption": {
        "label_cn": "重型商用车与营运货车燃料消耗量限值 (第74项)",
        "keywords": ["油耗", "燃料消耗", "30510", "719", "42吨", "49吨", "69吨", "牵引车", "C-WTVC", "单位额定载质量"],
        "mandatory_families": ["GB 30510", "JT/T 719"],
        "fu3_keys": ["5.74.5", "5.B6", "5.E7.6"],
        "priority_clauses": [
            ("GB 30510::2024", ["1", "4.1", "4.2", "4.3", "5.1", "5.2", "5.3", "5.4", "5.5", "5.6", "6", "7.1", "8"]),
            ("JT/T 719::2025", ["1", "4.1", "4.2", "4.3", "5.1.2", "5.2.4", "5.2.7", "5.3.1.1", "5.3.1.2", "5.3.2.1", "5.3.2.2", "5.3.3.3", "5.5.1", "5.5.4", "5.5.5"]),
        ],
        "engineering_playbook": (
            "【重型商用车油耗工信部 GB 30510—2024 vs 交通部 JT/T 719—2025 双轨铁律】：\n"
            "1. 42吨5轴半挂牵引列车(GCW=42000kg)：GB 30510表2(40~43t档)限值 ≤31.2 L/100km (CO2≤811.20g/km)；JT/T 719(36~43t档)双控：表3综合油耗 Q 五阶段≤40.2 / 六阶段≤37.4 L/100km，表6单位额定载质量油耗 Q' 五阶段≤1.18 / 六阶段≤1.10 L/(t·100km)（半挂牵引车分母 W=准拖挂车总质量）。\n"
            "2. 49吨6轴半挂牵引列车(GCW=49000kg)：GB 30510表2(46~49t档)限值 ≤35.8 L/100km (CO2≤930.80g/km)；JT/T 719(43~49t档)双控：表3综合油耗 Q 五阶段≤42.7 / 六阶段≤39.7 L/100km，表6 Q' 五阶段≤1.10 / 六阶段≤1.02 L/(t·100km)。\n"
            "3. 69吨超重型半挂牵引列车(GCW=69000kg)：在工信部 GB 30510表2落入 `49000<GCW` 封顶档，限值 ≤35.9 L/100km（因 GB/T 27840 对 >49t 列车统一按 49t 基准质量与标准挂车阻力加载）；而在交通部 JT/T 719—2025 第1章中明确适用范围为 `3500~49000kg`，69吨超出上限不适用！\n"
            "4. 实验方法与限值五大冲突：① 工况不同（GB 30510 按 GB/T 27840 跑室内转鼓/仿真 C-WTVC 瞬态循环；JT/T 719 拖真挂车在室外试车场跑 40~80km/h 五点等速[权重79%] + 全油门加速[权重13%] + 怠速[权重8%]，且5.2.4条强制选装最劣斜交/小外径/宽断面轮胎，实测值天然比 C-WTVC 高 4~6 L/100km）；② 汽油车换算系数打架（GB 30510 为柴油×1.3倍，JT/T 719 为柴油×1.2倍，收紧7.7%）；③ 25~31t四轴货车/自卸车 JT/T 719 六阶段限值(30.7/32.9)比 GB 30510(33.7/38.2)更低；④ 在产车大限倒挂9个月（JT/T 719 在产车 2026-09-27 切六阶段，早于 GB 30510 的 2027-07-01）。"
        ),
    },
    "tire_rim": {
        "label_cn": "轮胎规格、负荷指数与轮辋 (第29项/第85项)",
        "keywords": ["轮胎", "轮辋", "静负荷半径", "断面宽", "9744", "2977", "295/80", "315/70", "负荷指数"],
        "mandatory_families": ["GB 9744", "GB 7258", "GB 38900"],
        "fu3_keys": ["5.85", "5.47.1", "5.47.3", "5.48.1.2", "5.74.5", "5.81.2"],
        "priority_clauses": [
            ("GB 9744::2024", ["4.1", "4.2", "4.3", "8.1", "A.2.1", "A.2.2"]),
        ],
        "engineering_playbook": (
            "【轮胎变更与 GB 9744—2024 第1号修改单及 GB/T 2977 标准尺寸速查铁律】：\n"
            "1. 《GB 9744—2024 载重汽车轮胎》正本第4.1条曾规定参数“应符合 GB/T 2977 的规定”，已被《第1号修改单》修正为“在 GB/T 2977 规定参数范围内列明的……应符合 GB/T 2977 的规定”，解除了新型规格轮胎的强标合规死锁；\n"
            "2. 【295/80R22.5 及常用重型商用车子午线轮胎标准尺寸与静负荷半径基准（GB/T 2977—2016 + GB 9744—2024 附录A.2）】：\n"
            "   - **295/80R22.5**（标准测量轮辋 9.00，允许轮辋 8.25）：\n"
            "     ① **宽度**：名义断面宽度 = **295 mm**；GB/T 2977 表6 规定的**新胎设计断面宽度 S = 298 mm**（若装在 8.25 轮辋上约为 290 mm）；按 GB 9744—2024 附录A.2.1 子午线轮胎公差（×0.96 ~ ×1.04），**新胎合格总宽度范围为 286 mm ~ 310 mm**（最小双胎间距 335 mm）；\n"
            "     ② **外直径与静负荷半径**：GB/T 2977 表6 规定的**新胎设计外直径 D₀ = 1044 mm**（自由无载半径 R₀ = 522 mm；按 GB 9744 附录A.2.2 新胎外直径合格范围为 1030 mm ~ 1058 mm）。注意：**GB/T 2977 国标正表只规定设计外直径 D₀，不直接列静负荷半径**；在整车公告与《附3》视同核定中，295/80R22.5（18PR，额定气压 850~900 kPa）的**标准静负荷半径 r_st = 485 mm ~ 487 mm（行业公告最常用基准值为 487 mm**；理论计算：轮辋半径 285.75 mm + 设计断面高 236 mm × 径向静变形系数 0.855 ≈ 487.5 mm；滚动半径约 502~505 mm）。\n"
            "   - **其他常用重卡子午胎速查对比**：\n"
            "     • **12R22.5**（测量轮辋 9.00）：新胎设计断面宽 **300 mm**，新胎设计外直径 **1084 mm**，标准静负荷半径 **约 503~505 mm**；\n"
            "     • **315/80R22.5**（测量轮辋 9.00）：新胎设计断面宽 **312 mm**，新胎设计外直径 **1076 mm**，标准静负荷半径 **约 498~501 mm**；\n"
            "     • **315/70R22.5**（测量轮辋 9.00）：新胎设计断面宽 **312 mm**，新胎设计外直径 **1014 mm**，标准静负荷半径 **约 470~473 mm**；\n"
            "     • **12.00R20**（测量轮辋 8.5）：新胎设计断面宽 **315 mm**，新胎设计外直径 **1122 mm**，标准静负荷半径 **约 520~523 mm**。\n"
            "3. 整车更换轮胎规格（如 295/80R22.5 [宽298/静半径487] 换 315/70R22.5 [宽312(+4.7%)/静半径471(-3.3%)]）会通过断面宽度和静负荷半径联动冲击：第47项制动（断面宽和静负荷半径变化均在±5%以内可免做常规制动，但第81项 ABS 要求轮胎标称尺寸相同，故换规格仍触发 ABS 核查！）、第38项车速表、第74项重型油耗（静负荷半径减小无法视同，487→471 减小了 3.3%，必须重测油耗！）。"
        ),
    },
    "braking_performance": {
        "label_cn": "行车/驻车/应急制动与制动软管 (第47项/第84项)",
        "keywords": ["制动", "刹车", "制动距离", "MFDD", "平均减速度", "制动软管", "驻车制动", "12676", "21670", "16897"],
        "mandatory_families": ["GB 16897", "GB/T 13594", "GB 7258"],
        "fu3_keys": ["5.47.1", "5.47.3", "5.47.2", "5.81.2", "5.84"],
        "priority_clauses": [
            ("GB 16897::2022", ["1", "4.1", "4.2", "5.1", "5.3.2"]),
            ("GB/T 13594::2025", ["6.3.2.1", "6.3.3.2"]),
        ],
        "engineering_playbook": (
            "【第47项制动系统视同与新老款实质对比铁律】：\n"
            "1. 商用车制动看第47.1项（GB 12676—2014），乘用车制动默认看最新版第47.3项（GB 21670—2025，老款为47.2项 GB 21670—2008）；\n"
            "2. 【新老款（47.3 vs 47.2）对比去版本号铁律】：\n"
            "   - **新老款实质完全一致（不算变更）的 12 项核心条件**：①轴数和布置相同、②轴距相同或增加、③轮距相同或增加、④最大总质量相同或减少、⑤空载/整备状态下前轴荷/后轴荷之比相同或减少、⑥最高车速相同或减少(或增加不影响试验车速)、⑦发动机功率/扭矩(及驱动电机功率/转矩)相同或增加、⑧主减速器速比/总速比相同或增加、⑨悬架型式相同、⑩轮胎断面宽度和静负荷半径变化≤5%、⑪行车/应急/驻车制动系统型式及助力方式相同、⑫制动钳/制动盘/制动鼓/制动蹄/制动衬片规格型号相同——以上12条在新老款中虽然排序或同义措辞微调、挂的标准年代号不同，但工程实质完全一致，不算变更！\n"
            "   - **新款（47.3）相比老款（47.2）真正的 3 项实质变更**：① 常规制动中新增对『制动电子控制系统（EBD/ABS/电子制动助力/电力传输线控制动等）型号、生产企业及软件版本相同（不影响常规制动性能时允许软件版本不同）』的绑定；② 新增『临时备用轮胎（非全尺寸备胎/泄气保用轮胎）制动试验（附录E）』视同分项；③ 新增『制动电子控制系统（含电力再生制动、EPB电子驻车）功能安全文档审核与试验（5.1.3、附录A/B/C）』视同分项！"
        ),
    },
    "lighting_signaling": {
        "label_cn": "外部照明与光信号装置安装及配光 (第11~26项)",
        "keywords": ["灯", "照明", "前照灯", "位灯", "示廓灯", "制动灯", "转向灯", "反射器", "侧标志灯", "4785", "5920"],
        "mandatory_families": ["GB 4785", "GB 5920", "GB 38900"],
        "fu3_keys": ["5.26", "5.11", "5.12", "5.13", "5.14", "5.15", "5.16", "5.19", "5.20"],
        "priority_clauses": [
            ("GB 4785::2019", ["4.1", "4.2", "5.1", "5.5", "5.7", "5.15"]),
            ("GB 5920::2019", ["1", "4.1", "4.2"]),
        ],
        "engineering_playbook": (
            "【外部照明与光信号装置版本预警】：2026版《表1》序号02-05及《附3》第11~17项配光性能已升级至《GB 5920—2024 汽车和挂车光信号装置及系统》，而整车灯具安装规定执行《GB 4785—2019》（第26项）。注意车长 ≥6000mm 强制安装侧标志灯/侧反射器，车宽 >2100mm 强制安装示廓灯（车宽 1800~2100mm 为选装）。"
        ),
    },
    "exhaust_emission_obd": {
        "label_cn": "排气污染物、国六修改单、OBD与环保公开 (第5/77/79项)",
        "keywords": ["排放", "国六", "OBD", "污染物", "催化器", "贵金属", "氢内燃机", "双怠速", "环保信息公开", "17691", "18285", "1350"],
        "mandatory_families": ["GB 17691", "GB 18285", "HJ 1350", "HJ 1239.1"],
        "fu3_keys": ["5.5", "5.77.1", "5.79.1", "5.B4", "5.B6"],
        "priority_clauses": [
            ("GB 17691::2018_amendment", ["1", "2", "3", "6", "12"]),
            ("HJ 1350::2024", ["1", "4.1", "4.2", "5.1"]),
        ],
        "engineering_playbook": (
            "【重型车国六排放修改单与环保信息公开铁律】：\n"
            "1. 《GB 17691—2018修改单》三大核心变化：① 将车载终端水平定位精度从 1m 修改为 5m，正式消除了与生态环境部《HJ 1239.1—2021》第5.3.5b)条（≤5m）的跨部委硬件冲突；② 新增氢燃料内燃机（H2-ICE）排放要求（基准氢纯度≥99.97%）；③ 强化软件防篡改（CAL ID/CVN 验证）与三元催化器贵金属（铂Pt/钯Pd/铑Rh 按 HJ 509）检测及生产一致性比对，与《HJ 1350—2024 机动车环保信息公开技术规范》形成闭环。"
        ),
    },
    "remote_emission_monitoring": {
        "label_cn": "重型车远程排放监控终端、平台与协议 (HJ 1239.1~3)",
        "keywords": ["远程监控", "车载终端", "T-Box", "企业平台", "通讯协议", "数据流", "1239", "定位精度"],
        "mandatory_families": ["HJ 1239.1", "HJ 1239.2", "HJ 1239.3", "GB 17691"],
        "fu3_keys": ["5.79.1"],
        "priority_clauses": [
            ("HJ 1239.1::2021", ["1", "4.1", "5.1", "5.2", "5.3"]),
            ("HJ 1239.2::2021", ["1", "4.1", "5.1"]),
            ("HJ 1239.3::2021", ["1", "4", "5.1"]),
        ],
        "engineering_playbook": "重型车远程排放监控由生态环境部《HJ 1239.1—2021（车载终端）》、《HJ 1239.2—2021（企业平台）》、《HJ 1239.3—2021（通讯协议及数据格式）》与《GB 17691—2018》附录Q共同规范。",
    },
    "vehicle_classification_dim_mass": {
        "label_cn": "车型分类、外廓尺寸、轴距与公安查验 (GA 801/802 & GB 38900)",
        "keywords": ["分类", "机动车类型", "蓝牌", "黄牌", "轻型货车", "中型货车", "查验", "安检", "轴距", "外廓尺寸", "总质量", "801", "802", "38900"],
        "mandatory_families": ["GA 802", "GA 801", "GB 38900", "GB 7258"],
        "fu3_keys": ["5.58", "5.60", "5.95", "5.99"],
        "priority_clauses": [
            ("GA 802::2019", ["3.1", "4", "4.1", "5.1"]),
            ("GA 801::2019", ["4.1", "4.2", "5.1"]),
            ("GB 38900::2020", ["6.4.1.1", "6.4.1.3"]),
        ],
        "engineering_playbook": (
            "【工信部车型分类 vs 公安部交管 GA 802—2019 跨部委分类冲突铁律】：\n"
            "工信部按 3500kg 划分 N1（≤3.5t）与 N2（3.5t~12t）；而公安部《GA 802—2019》表1规定：轻型载货汽车为“车长<6000mm 且 总质量<4500kg”，中型载货汽车为“车长≥6000mm 或 4500kg≤总质量<12000kg”。因此 3.5t<总质量<4.5t 且车长<6m 的蓝牌货车，在工信部公告准入中必须按【N2类】考核全部商用车强检项目（如制动GB 12676、侧后防护、防飞溅、限速等），而在公安上牌查验（GA 801/GB 38900）中按【轻型载货汽车】核定！"
        ),
    },
    "cab_occupant_protection": {
        "label_cn": "商用车驾驶室乘员保护与正面摆锤撞击 (第A2项)",
        "keywords": ["驾驶室", "乘员保护", "摆锤", "顶部强度", "后围强度", "A柱撞击", "26512"],
        "mandatory_families": ["GB 26512", "GB 7956.1"],
        "fu3_keys": ["5.A2", "5.28"],
        "priority_clauses": [
            ("GB 26512::2021", ["1", "4.1", "4.2", "4.3", "4.4", "4.5", "5.1", "5.2", "5.3"]),
        ],
        "engineering_playbook": "《GB 26512—2021 商用车驾驶室乘员保护》对应《附3》第A2项（正面撞击、A柱撞击、顶部强度98kN、后围强度）。同一系列高顶/半高顶可视同平顶，单排与双排均检验后排半可视同。",
    },
    "interior_flammability": {
        "label_cn": "客车内饰材料燃烧与阻燃特性 (第B0项)",
        "keywords": ["内饰", "燃烧", "阻燃", "氧指数", "烟密度", "水平燃烧", "垂直燃烧", "38262"],
        "mandatory_families": ["GB 38262"],
        "fu3_keys": ["5.B0"],
        "priority_clauses": [
            ("GB 38262::2019", ["1", "4.1", "4.2", "4.3", "5.1"]),
        ],
        "engineering_playbook": "《GB 38262—2019 客车内饰材料的燃烧特性》对应《附3》第B0项，适用于 M2/M3 类客车，综合考核水平燃烧速率、垂直燃烧速率、氧指数（OI）与烟密度等级（SDR）。",
    },
    "fuel_system_tank": {
        "label_cn": "汽车燃油箱安全性能与排气管距离 (第59项/第66项)",
        "keywords": ["燃油箱", "油箱", "排气管", "耐火", "耐压", "翻转泄漏", "18296"],
        "mandatory_families": ["GB 18296", "GB 7258"],
        "fu3_keys": ["5.59", "5.66", "5.66.1", "5.66.2"],
        "priority_clauses": [
            ("GB 18296::2019", ["1", "4.1", "4.2", "4.3", "5.1", "5.2", "5.6"]),
        ],
        "engineering_playbook": "《GB 18296—2019 汽车燃油箱及其安装的安全性能要求和试验方法》对应《附3》第66项（66.1燃油箱本体安全 + 66.2安装要求），同时关联第59项（GB 7258 燃油系统及排气管：加注口/通气口距排气管出气口距离相同或增加，排气管数量/位置/朝向相同可视同）。",
    },
    "speed_limitation": {
        "label_cn": "车辆车速限制系统与最高车速 (第A5项/第B1项)",
        "keywords": ["限速", "车速限制", "最高车速", "车速表", "24545"],
        "mandatory_families": ["GB 24545", "GB 7258"],
        "fu3_keys": ["5.A5", "5.A5.1", "5.A5.2", "5.A5.3", "5.A5.4", "5.A5.5", "5.B1", "5.10"],
        "priority_clauses": [
            ("GB 24545::2019", ["1", "4.1", "4.2", "4.3", "5.1", "5.2"]),
        ],
        "engineering_playbook": "《GB 24545—2019 车辆车速限制系统技术要求及试验方法》对应《附3》第A5项（分机械式、发动机ECU限速、VCU限速、电机系统限速4类视同子项）及第B1项（GB 7258 限速功能）。",
    },
    "surround_view_visibility": {
        "label_cn": "营运车辆全景环视系统与盲区视野 (JT/T 1524)",
        "keywords": ["环视", "全景", "360", "摄像头", "盲区", "视野", "1524"],
        "mandatory_families": ["JT/T 1524", "GB 7258"],
        "fu3_keys": ["5.29", "5.30"],
        "priority_clauses": [
            ("JT/T 1524::2024", ["1", "4.1", "4.2", "5.1", "5.2", "6.2.1"]),
        ],
        "engineering_playbook": "《JT/T 1524—2024 营运车辆全景环视系统技术要求和试验方法》以及《GB 7258—2026》第4.7.4条新增的全景影像监测系统或盲区监测系统要求。",
    },
    "vin_marking_inspection": {
        "label_cn": "VIN车辆识别代号、WMI、喇叭、ETC与消防车 (第40/46/G1项)",
        "keywords": ["VIN", "车辆识别代号", "WMI", "喇叭", "ETC", "不停车收费", "消防车", "16735", "16737", "15742", "38444", "7956"],
        "mandatory_families": ["GB 16735", "GB 16737", "GB 15742", "GB/T 38444", "GB 7956.1"],
        "fu3_keys": ["5.40", "5.41", "5.46", "5.G1"],
        "priority_clauses": [
            ("GB 16735::2019", ["1", "4.1", "4.2", "4.3"]),
            ("GB 15742::2019", ["1", "3.1", "3.2"]),
            ("GB/T 38444::2019", ["1", "4.1", "4.2"]),
            ("GB 7956.1::2025", ["1", "5.1", "5.2"]),
        ],
        "engineering_playbook": "涵盖 VIN（GB 16735 第46项）、WMI（GB 16737）、喇叭（GB 15742 第40/41项）、ETC车载电子单元（GB/T 38444 第G1项）及消防车通用技术条件（GB 7956.1—2025）。",
    },
    "gb7258_general_safety": {
        "label_cn": "GB 7258—2026 vs 2017 机动车运行安全技术条件换版与整车强检",
        "keywords": ["7258", "运行安全", "半挂牵引车", "两桥", "三桥", "盘式制动", "液力缓速器", "EBS", "爆胎应急", "右转弯", "注意力监测", "车道偏离", "安全带提醒"],
        "mandatory_families": ["GB 7258", "GB 12676", "GB/T 38185", "GB/T 38186"],
        "fu3_keys": ["5.47.1", "5.81", "5.B1", "5.H1", "5.59"],
        "priority_clauses": [
            ("GB 7258::2026", ["4.7.1", "4.7.2", "4.7.3", "4.7.4", "4.7.5", "4.7.6", "4.18.1", "4.18.3", "7.2.6", "7.2.12", "7.5.1", "7.8.1", "8.6.5", "8.6.7", "8.6.9", "9.2.4", "9.2.5", "10.2.1", "11.5.3", "11.10.8", "12.1.5", "12.15.2", "12.15.3", "15.1", "15.2", "15.3"]),
            ("GB 7258::2017", ["4.17.3", "4.17.4", "7.2.6", "7.2.12", "7.5.1", "7.8.1", "8.6.5", "8.6.7", "9.2.4", "10.2.1", "10.5.2", "12.1.5", "12.15.2"]),
        ],
        "engineering_playbook": (
            "【GB 7258—2017 升级至 GB 7258—2026 对 N3类半挂牵引车（两桥 4×2 vs 三桥 6×4/6×2）实质新增试验全清单】：\n"
            "一、仅【三桥(6×4 / 6×2)半挂牵引车】额外增加、而【两桥(4×2)非危化牵引车免做】的 5 项专属新增试验：\n"
            "  1. 液力缓速器或 7%坡道 40km/h×15km 下坡辅助制动试验 (第7.5.1条，15.1g 第13个月实施)：2017版半挂牵引车仅需通过 GB 12676 ⅡA型试验（6%坡道、30km/h、6km）；2026版对【三轴及三轴以上货车】新增强制要求“装备液力缓速器，或能保证满载在7%坡道上仅用辅助制动以40km/h平均车速下坡行驶15km”！两桥牵引车仍只做ⅡA型试验；\n"
            "  2. 转向轮轮胎爆胎应急防护装置 (第9.2.4条，15.1l 第13个月实施)：2017版仅校车/>9m客车/危化车强制；2026版扩展至【三轴和三轴以上货车（双转向轴或有内胎除外）】转向轮必须装符合 GB/T 38796 的爆胎应急防护装置！两桥非危化牵引车不强制；\n"
            "  3. 前轮盘式制动器 + 储气筒气压联动升至1000kPa (第7.2.6条 & 第7.8.1条，15.2g 第25个月实施)：2017版仅校车/危化车/>9m客车前轮强制盘刹；2026版新增【三轴及三轴以上货车前轮】必须装备盘式制动器（前鼓刹三桥牵引车必须改前盘刹并重做 GB 12676 制动试验；且一旦装盘式制动器，直接触发第7.8.1条“装备空气悬架或盘式制动器时储气筒额定工作气压应≥1000kPa”，若原全鼓刹板簧车为850kPa储气筒则气路系统也必须升压至1000kPa！两桥非危化牵引车前轮仍可用鼓刹）；\n"
            "  4. 单胎车轮轮胎气压监测系统 TPMS (第9.2.5条，15.2k 第25个月实施)：2017版无；2026版新增【三轴及三轴以上货车（双转向轴除外）使用单胎的车轮】必须装符合 GB 26149 的 TPMS（三桥牵引车前转向单胎及6×2随动单胎桥必装！两桥非危化牵引车不强制）；\n"
            "  5. 驾驶人注意力监测系统 DMS (第4.7.5条，15.3b 第37个月实施)：2017版无；2026版新增【三轴及三轴以上货车】必须装备符合 GB/T 41797 的 DMS（两桥非危化牵引车不强制）！\n"
            "二、两桥(4×2)与三桥(6×4/6×2)半挂牵引车【共同新增】的 7 项强制要求与试验：\n"
            "  1. 电控制动系统 EBS (第7.2.12条，即刻实施)：2017版仅要求≥12t危化品货车装EBS；2026版新增【所有半挂牵引车】必须装备EBS（且第15.2h条仅给>10t半挂车留25个月过渡期，半挂牵引车无延期过渡期！），需做 GB 12676 EBS电控响应与冗余制动试验；\n"
            "  2. 副驾及同排中间座椅安全带未系声光提醒 (第12.1.5条，15.1q 第13个月实施)：2017版仅要求主驾提醒；2026版扩展至“驾驶人及其同排乘员乘坐位置”且不可关闭屏蔽；\n"
            "  3. 行驶记录仪音视频记录 + 免访问控制防篡改读取接口 (第8.6.5 & 8.6.7条，15.1j 第13个月实施)：新增音视频记录、蓝牙/USB接口及防篡改无访问控制读取试验（GB/T 19056）；\n"
            "  4. 车道偏离预警 LDWS (第4.7.1条，15.2a 第25个月实施)：2017版4.17.3仅要求>11m大客车；2026版所有≥4500kg货车必须具备符合 GB/T 41796 的车道偏离预警功能；\n"
            "  5. 电子稳定性控制系统 ESC (第4.7.3条，15.2b 第25个月实施)：2017版4.17.4仅要求≥3.7m大客车和危化车；2026版所有货车/半挂牵引车强制装备符合 GB 38185 的 ESC；\n"
            "  6. 全景影像或盲区监测 BSD (第4.7.4条，15.2c 第25个月实施)：2017版无；2026版≥4500kg货车必须装备符合 GB/T 44176 的全景影像或符合 GB/T 39265 的盲区监测系统；\n"
            "  7. 自动紧急制动系统 AEBS (第4.7.2条，15.3a 第37个月实施)：2017版4.17.3仅要求>11m大客车；2026版所有货车/半挂牵引车强制装备符合 GB/T 38186 的 AEBS（另：第11.5.3条机械车门外/内把手 GB 48001、第11.10.8条挡位/灯光/雨刮/除霜/缓速器实体操纵件均在第25个月实施）。\n"
            "三、【典型“条款号搬家但实质要求一致（不算新增变更）”警示】：\n"
            "  - **车辆右转弯音响提示装置（2017版第8.6.7条 → 2026版第8.6.9条）**：2017版第8.6.7条就已经强制规定“总质量≥12000kg的货车应装备符合标准要求的车辆右转弯音响提示装置，并在设计和制造上保证驾驶人不能关闭”（自2017版第13个月即2019年已实施）！2026版仅仅是因为在前面新插入了8.6.7(数据读取防篡改)和8.6.8(新能源OBD读取)，导致条款号顺延到了第8.6.9条，并把“符合标准要求”写明了具体标准号“符合 GB/T 38694 规定”。实质要求完全一样，老款已按 GB/T 38694 达标的牵引车不算新增变更！\n"
            "  - **自动变速器起动联锁与两动作换入R挡（第10.2.1条）**：2017版第10.2.1条已有完全相同的P/N挡起动与两动作换R挡规定；2026版第10.2.1条新增的“至少具备驻车挡P挡”对≥12000kg货车明确写明“如配备空挡N挡，应视为满足要求”，因此对N3重型牵引车而言实质要求完全一致，不算变更！"
        ),
    },
}


# ---------------------------------------------------------------------------
# 2. 环境变量 / API 密钥配置管理
# ---------------------------------------------------------------------------

def load_llm_settings() -> dict[str, str]:
    """
    读取当前 LLM API 配置。
    支持：
    - LLM_API_BASE (默认 https://generativelanguage.googleapis.com/v1beta/openai)
    - LLM_API_KEY 或 GEMINI_API_KEY 或 OPENAI_API_KEY
    - LLM_MODEL (默认旗舰模型 gemini-2.5-pro)
    """
    env_map: dict[str, str] = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                k, v = s.split("=", 1)
                env_map[k.strip()] = v.strip().strip('"').strip("'")

    api_base = (
        os.environ.get("LLM_API_BASE")
        or env_map.get("LLM_API_BASE")
        or os.environ.get("OPENAI_BASE_URL")
        or env_map.get("OPENAI_BASE_URL")
        or DEFAULT_GEMINI_BASE
    ).rstrip("/")

    api_key = (
        os.environ.get("LLM_API_KEY")
        or env_map.get("LLM_API_KEY")
        or os.environ.get("GEMINI_API_KEY")
        or env_map.get("GEMINI_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or env_map.get("OPENAI_API_KEY")
        or ""
    ).strip()

    model = (
        os.environ.get("LLM_MODEL")
        or env_map.get("LLM_MODEL")
        or DEFAULT_FLAGSHIP_MODEL
    ).strip()

    return {
        "api_base": api_base,
        "api_key": api_key,
        "has_api_key": bool(api_key),
        "api_key_masked": (api_key[:6] + "..." + api_key[-4:]) if len(api_key) > 10 else ("已配置" if api_key else "未配置"),
        "model": model,
    }


def save_llm_settings_to_env(api_base: str, api_key: str, model: str) -> dict[str, str]:
    """将用户在网页端填写的 API Base / Key / Model 持久化写入项目根目录 .env 文件。"""
    existing_lines = []
    if ENV_FILE.exists():
        existing_lines = ENV_FILE.read_text(encoding="utf-8").splitlines()

    keys_to_update = {
        "LLM_API_BASE": api_base.strip() or DEFAULT_GEMINI_BASE,
        "LLM_MODEL": model.strip() or DEFAULT_FLAGSHIP_MODEL,
    }
    if api_key.strip() and "..." not in api_key:
        keys_to_update["LLM_API_KEY"] = api_key.strip()

    updated_keys = set()
    new_lines = []
    for line in existing_lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in keys_to_update:
                new_lines.append(f'{k}="{keys_to_update[k]}"')
                updated_keys.add(k)
                continue
        new_lines.append(line)

    for k, v in keys_to_update.items():
        if k not in updated_keys:
            new_lines.append(f'{k}="{v}"')

    ENV_FILE.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return load_llm_settings()


# ---------------------------------------------------------------------------
# 3. 确定性四层连坐召回路由器 (Deterministic 4-Layer Co-Retrieval Engine)
# ---------------------------------------------------------------------------

class HomologationKnowledgeEngine:
    def __init__(self) -> None:
        self.fu3_rules: dict[str, Any] = {}
        self.t1_rows: list[dict[str, Any]] = []
        self.conflict_audit: dict[str, Any] = {}
        self._load_static_json()

    def _load_static_json(self) -> None:
        fu3_p = GONGGAO_DIR / "fu3_structured_rules.json"
        if fu3_p.exists():
            self.fu3_rules = json.loads(fu3_p.read_text(encoding="utf-8"))
        t1_p = GONGGAO_DIR / "table1_to_fu3_mapping.json"
        if t1_p.exists():
            self.t1_rows = json.loads(t1_p.read_text(encoding="utf-8"))
        ca_p = OPS_DIR / "cross_regulation_conflict_audit.json"
        if ca_p.exists():
            self.conflict_audit = json.loads(ca_p.read_text(encoding="utf-8"))
        self.reload_self_evo_bundles()

    def reload_self_evo_bundles(self) -> int:
        evo_p = OPS_DIR / "self_evo_bundles.json"
        if evo_p.exists():
            try:
                evo_data = json.loads(evo_p.read_text(encoding="utf-8"))
                for tag, cfg in evo_data.items():
                    SUBSYSTEM_BUNDLES[tag] = cfg
                return len(evo_data)
            except Exception as exc:
                print(f"[SELF-EVO LOAD WARN] {exc}", flush=True)
        return 0

    def get_db_meta(self) -> dict[str, Any]:
        conn = sqlite3.connect(str(DB_PATH))
        cur = conn.cursor()
        families_cnt = cur.execute("SELECT COUNT(*) FROM regulation_families").fetchone()[0]
        editions_cnt = cur.execute("SELECT COUNT(*) FROM regulation_editions").fetchone()[0]
        clauses_cnt = cur.execute("SELECT COUNT(*) FROM regulation_clauses").fetchone()[0]
        citations_cnt = cur.execute("SELECT COUNT(*) FROM citation_relations").fetchone()[0]

        editions_list = []
        for r in cur.execute(
            """
            SELECT e.edition_uid, e.full_code, f.title_zh, e.lifecycle_stage, e.metadata_json
            FROM regulation_editions e
            JOIN regulation_families f ON e.family_code = f.family_code
            WHERE e.family_code != 'Auto_Standards_Catalog'
            ORDER BY e.family_code, e.edition_code
            """
        ):
            meta = json.loads(r[4]) if r[4] else {}
            editions_list.append(
                {
                    "edition_uid": r[0],
                    "full_code": r[1],
                    "title_zh": r[2],
                    "stage": r[3],
                    "clauses_count": meta.get("clauses_count", 0),
                    "tables_count": meta.get("tables_count", 0),
                }
            )
        conn.close()

        return {
            "families_count": families_cnt,
            "editions_count": editions_cnt,
            "clauses_count": clauses_cnt,
            "citations_count": citations_cnt,
            "fu3_rules_count": len(self.fu3_rules),
            "table1_rows_count": len(self.t1_rows),
            "subsystems": [
                {"tag": k, "label_cn": v["label_cn"]}
                for k, v in SUBSYSTEM_BUNDLES.items()
            ],
            "vehicle_categories": [
                {"id": k, "label": v["label"]}
                for k, v in VEHICLE_CATEGORY_PROFILES.items()
            ],
            "powertrains": [
                {"id": k, "label": v["label"]}
                for k, v in POWERTRAIN_PROFILES.items()
            ],
            "scenes": [
                {"id": k, "label": v["label"]}
                for k, v in SCENE_PROFILES.items()
            ],
            "editions": editions_list,
            "deep_conflicts": self.conflict_audit.get("four_layer_analysis", {}).get("deep_conflicts", []),
            "llm_config": load_llm_settings(),
        }

    def detect_matching_subsystems(self, question: str, explicit_tag: str | None = None) -> list[str]:
        matched: list[str] = []
        if explicit_tag and explicit_tag in SUBSYSTEM_BUNDLES and explicit_tag != "ALL":
            matched.append(explicit_tag)

        q_lower = question.lower()
        scored: list[tuple[int, str]] = []
        for tag, cfg in SUBSYSTEM_BUNDLES.items():
            score = sum(3 if kw.lower() in q_lower else 0 for kw in cfg["keywords"])
            if score > 0 and tag not in matched:
                scored.append((score, tag))
        scored.sort(reverse=True)
        for _, t in scored[:3]:
            matched.append(t)

        if not matched:
            # 默认兜底：车型分类与通用安全
            matched.append("vehicle_classification_dim_mass")
        return matched

    def retrieve_evidence_pack(
        self,
        question: str,
        vehicle_category: str = "ALL",
        powertrain_type: str = "ALL",
        query_scene: str = "ALL",
        subsystem_tag: str | None = None,
    ) -> dict[str, Any]:
        """
        四层确定性连坐召回：
        1. 识别命中的子系统碰撞桶 (matched_buckets)
        2. 强制召回该桶内绑定的《附3》同一型式判定条款 (matched_fu3_rules)
        3. 强制召回该桶内绑定的核心国标/行标重点条款 + FTS5 关键词命中条款 (matched_clauses)
        4. 强制召回相关的跨部委/跨版本冲突预警 (matched_conflicts)
        """
        matched_tags = self.detect_matching_subsystems(question, subsystem_tag)
        playbooks: list[str] = []
        fu3_keys_to_load: list[str] = []
        priority_clause_targets: list[tuple[str, list[str]]] = []
        target_families: set[str] = set()

        for tag in matched_tags:
            b = SUBSYSTEM_BUNDLES[tag]
            playbooks.append(b["engineering_playbook"])
            for fk in b["fu3_keys"]:
                if fk not in fu3_keys_to_load:
                    fu3_keys_to_load.append(fk)
            priority_clause_targets.extend(b["priority_clauses"])
            target_families.update(b["mandatory_families"])

        # 此外用问题中的关键词动态扫描《附3》
        q_tokens = [tok for tok in re.findall(r"[\u4e00-\u9fff]{2,5}|[A-Za-z0-9]{3,}", question) if tok not in ("如果", "什么", "哪些", "需要", "实验", "试验", "汽车", "车辆", "标准", "要求", "情况")]
        for fk, fval in self.fu3_rules.items():
            if len(fu3_keys_to_load) >= 14:
                break
            title_and_txt = fval.get("title", "") + " " + fval.get("raw_text", "")
            if any(tok in title_and_txt for tok in q_tokens[:6]):
                if fk not in fu3_keys_to_load:
                    fu3_keys_to_load.append(fk)

        matched_fu3_rules = []
        for fk in fu3_keys_to_load[:12]:
            r = self.fu3_rules.get(fk)
            if r:
                matched_fu3_rules.append(
                    {
                        "key": fk,
                        "industry_label": r.get("industry_label") or f"第{fk.removeprefix('5.')}项",
                        "title": r.get("title", ""),
                        "cited_stds": r.get("cited_stds", []),
                        "version_note": r.get("version_note", ""),
                        "raw_text": r.get("raw_text", ""),
                        "predicates_count": len(r.get("predicates", [])),
                    }
                )

        # 从 SQLite 捞取绑定的核心条款 + FTS/LIKE 补充条款
        conn = sqlite3.connect(str(DB_PATH))
        cur = conn.cursor()
        matched_clauses: list[dict[str, Any]] = []
        seen_cuids: set[str] = set()

        for ed_uid, cids in priority_clause_targets:
            placeholders = ",".join("?" for _ in cids)
            rows = cur.execute(
                f"""
                SELECT c.clause_uid, e.full_code, f.title_zh, c.clause_id, c.chapter_path_json, c.raw_text
                FROM regulation_clauses c
                JOIN regulation_editions e ON c.edition_uid = e.edition_uid
                JOIN regulation_families f ON e.family_code = f.family_code
                WHERE c.edition_uid = ? AND c.clause_id IN ({placeholders})
                """,
                [ed_uid, *cids],
            ).fetchall()
            for r in rows:
                if r[0] not in seen_cuids:
                    seen_cuids.add(r[0])
                    ch_list = json.loads(r[4]) if r[4] else []
                    matched_clauses.append(
                        {
                            "clause_uid": r[0],
                            "standard_code": r[1],
                            "standard_title": r[2],
                            "clause_id": r[3],
                            "clause_title": ch_list[0] if ch_list else "",
                            "raw_text": r[5],
                            "has_table": "<table" in r[5],
                        }
                    )

        # 补充基于关键词与 system_tag 的动态检索（优先带表格或核心技术章节 4.x / 5.x / 7.x）
        for tok in q_tokens[:5]:
            if len(matched_clauses) >= 24:
                break
            rows = cur.execute(
                """
                SELECT c.clause_uid, e.full_code, f.title_zh, c.clause_id, c.chapter_path_json, c.raw_text
                FROM regulation_clauses c
                JOIN regulation_editions e ON c.edition_uid = e.edition_uid
                JOIN regulation_families f ON e.family_code = f.family_code
                WHERE e.family_code != 'Auto_Standards_Catalog'
                  AND c.raw_text LIKE ?
                ORDER BY (CASE WHEN c.raw_text LIKE '%<table%' THEN 0 ELSE 1 END), LENGTH(c.raw_text) DESC
                LIMIT 6
                """,
                (f"%{tok}%",),
            ).fetchall()
            for r in rows:
                if r[0] not in seen_cuids and len(matched_clauses) < 24:
                    seen_cuids.add(r[0])
                    ch_list = json.loads(r[4]) if r[4] else []
                    matched_clauses.append(
                        {
                            "clause_uid": r[0],
                            "standard_code": r[1],
                            "standard_title": r[2],
                            "clause_id": r[3],
                            "clause_title": ch_list[0] if ch_list else "",
                            "raw_text": r[5],
                            "has_table": "<table" in r[5],
                        }
                    )

        # 如果 GB 7258-2026 的相关章节命中，也从编译好的 Markdown 中提取对应条款块
        gb7258_md = KB_ROOT / "regulations" / "CN" / "GB" / "GB_7258" / "editions" / "2026" / "GB_7258-2026_完整还原全文.md"
        if gb7258_md.exists() and ("GB 7258" in target_families or "7258" in question):
            gb_txt = gb7258_md.read_text(encoding="utf-8")
            for tok in q_tokens[:4]:
                for m in re.finditer(rf"(\*\*[0-9]+\.[0-9]+(?:\.[0-9]+)*\*\*[^\n]*{re.escape(tok)}[^\n]*(?:\n(?!(?:\*\*[0-9]|##)).*){{0,8}})", gb_txt):
                    snippet = m.group(1).strip()
                    cid_m = re.match(r"\*\*([0-9\.]+)\*\*", snippet)
                    cid_str = cid_m.group(1) if cid_m else "条款"
                    uid = f"GB 7258::2026::{cid_str}"
                    if uid not in seen_cuids and len(matched_clauses) < 26:
                        seen_cuids.add(uid)
                        matched_clauses.append(
                            {
                                "clause_uid": uid,
                                "standard_code": "GB 7258-2026",
                                "standard_title": "机动车运行安全技术条件(2026最新版)",
                                "clause_id": cid_str,
                                "clause_title": "GB 7258-2026 强制性要求",
                                "raw_text": snippet,
                                "has_table": "<table" in snippet,
                            }
                        )

        conn.close()

        # 匹配冲突预警
        all_conflicts = self.conflict_audit.get("four_layer_analysis", {}).get("deep_conflicts", [])
        matched_conflicts = []
        for c in all_conflicts:
            blob = json.dumps(c, ensure_ascii=False)
            if any(fam in blob for fam in target_families) or any(tok in blob for tok in q_tokens):
                matched_conflicts.append(c)
        if not matched_conflicts:
            matched_conflicts = all_conflicts[:3]

        return {
            "matched_subsystems": [
                {"tag": t, "label_cn": SUBSYSTEM_BUNDLES[t]["label_cn"]}
                for t in matched_tags
            ],
            "vehicle_profile": VEHICLE_CATEGORY_PROFILES.get(vehicle_category, VEHICLE_CATEGORY_PROFILES["ALL"]),
            "powertrain_profile": POWERTRAIN_PROFILES.get(powertrain_type, POWERTRAIN_PROFILES["ALL"]),
            "scene_profile": SCENE_PROFILES.get(query_scene, SCENE_PROFILES["ALL"]),
            "engineering_playbooks": playbooks,
            "matched_fu3_rules": matched_fu3_rules,
            "matched_clauses": matched_clauses,
            "matched_conflicts": matched_conflicts,
        }


# ---------------------------------------------------------------------------
# 4. 高级旗舰模型推理调用与离线兜底合成器
# ---------------------------------------------------------------------------

def build_expert_messages(question: str, evidence: dict[str, Any]) -> list[dict[str, str]]:
    veh_p = evidence["vehicle_profile"]
    pwr_p = evidence["powertrain_profile"]
    scn_p = evidence["scene_profile"]

    fu3_context = "\n\n".join(
        f"### 【《附3》{r['industry_label']}：{r['title']}】 (引用标准: {', '.join(r['cited_stds'])})\n{r['raw_text'][:2200]}"
        for r in evidence["matched_fu3_rules"]
    )
    clauses_context = "\n\n".join(
        f"### 【{c['standard_code']} 《{c['standard_title']}》 条款 {c['clause_id']} {c['clause_title']}】\n{c['raw_text'][:2500]}"
        for c in evidence["matched_clauses"][:16]
    )
    conflicts_context = "\n\n".join(
        f"- **{c['id']} ({c['title']})**:\n  " + "\n  ".join(c["findings"])
        for c in evidence["matched_conflicts"]
    )
    playbooks_context = "\n\n".join(evidence["engineering_playbooks"])
    matched_tags = [s["tag"] for s in evidence.get("matched_subsystems", [])]
    expert_corrs = match_expert_corrections(question, matched_tags)
    expert_corr_context = ""
    if expert_corrs:
        corr_lines = []
        for ec in expert_corrs:
            gt = ec.get("expert_ground_truth") or ec.get("fix_action") or ""
            corr_lines.append(
                f"- **[{ec.get('issue_id')}] 针对历史问题「{ec.get('trigger_question')}」的专家纠偏**：\n"
                f"  - 原易错点/症状：{ec.get('symptom')}\n"
                f"  - **专家确认的真实答案/强制执行口径**：{gt}"
            )
        expert_corr_context = (
            "\n\n---\n### 【零、专家实证纠偏与真实答案记忆库（最高优先级！若与下方常规推演冲突，必须无条件以本节专家真实答案为准）】\n"
            + "\n".join(corr_lines)
        )

    system_prompt = f"""你是中国汽车法规准入（工信部公告/CCC/交通部达标/公安安检/生态环境部环保公开）与同一型式判定首席专家系统。
请严格基于下方由知识库确定性四层关系图谱为你配齐的【法规原文、二维HTML表格、附3视同法典与跨部委冲突预警】，高水准、高精度地回答客户的问题。

### 一、 客户当前选定的领域与车型约束（请高度针对该分类作答！）
- **目标车辆分类**：`{veh_p['label']}` -> {veh_p['prompt_guidance']}
- **目标动力总成**：`{pwr_p['label']}` -> {pwr_p['prompt_guidance']}
- **目标业务场景**：`{scn_p['label']}` -> {scn_p['prompt_guidance']}

### 二、 必须遵守的五大行业输出铁律
1. **《附3》项目标准称呼**：提及工信部《附3 同一型式判定技术条件》中的项目时，一律去掉 `5.` 前缀，按行业惯例称为 **“第XX项（项目名）”**（如“第47项制动”、“第48项转向”、“第43项座椅”、“第55项安全带固定点”、“第74项燃料消耗量”、“第A2项驾驶室乘员保护”）。
2. **新旧版本优先级**：同一实验存在新旧标准版本并存时（如 GB 17675—2025 vs 2021、GB 7258—2026 vs 2017、GB 21670—2025 vs 2008、GB/T 13594—2025 vs 2003），**默认以最新版标准为准**进行判定。
3. **【核心澄清】新老款/新旧版对比的“去条款号、去版本号、只看实质内容”铁律**：
   - 当客户询问“新老款有什么区别 / 新旧版标准或视同条件有什么变化”时，**绝不能把“仅仅是标准年代号变了（如从2008变成2025、从2021变成2025）”、“仅仅是条款号顺延/搬家了（如从第5.3条挪到第4.1.6条）”、或“仅仅是条目排版先后顺序调整、同义词微调（但具体技术条件和限值其实是同一件事）”当成区别/变更来汇报！**
   - 如果某项具体要求（例如制动的轴距/轮距/轮胎±5%条件、或转向的轮距<5%/轴距相同或减少/转向器型号及生产企业相同）在新款和老款里实质内容一样，只是挂的标准号或条款号不一样，**必须明确告诉客户：“该项要求新老款实质一致，不算变更”**；
   - 回答“新老款区别”时，必须严格过滤掉上述编号/顺序噪音，只提炼真正改变工程试验或视同结果的**【实质性技术变更】**（如：1. 具体限值、公差或计算公式变了；2. 适用车型范围变了；3. 新增或废止了某项试验工况或部件要求；4. 视同门槛实质放宽或收紧，例如从“软件版本必须相同”放宽为“不影响性能前提下允许软件版本不同”）。
4. **跨部委与跨系统连坐预警**：
   - 只要涉及商用车（货车/牵引车/客车），必须主动区分并对比【工信部准入强标 (GB)】、【交通运输部营运达标行标 (JT/T)】、【公安部查验与安检 (GA 801/802 & GB 38900)】、【生态环境部监控与公开 (HJ)】之间的限值或试验方法差异；
   - 必须指出物理参数变更对其他关联子系统（如换轮胎对制动/ABS/车速表/油耗、改转向圈数对助力失效操纵力和ESC）的隐式连锁影响。
5. **精确引用条文号与数值**：所有结论必须标明具体标准号、条款号（如 `GB 15083—2019 第 5.4.3.6 条`、`JT/T 719—2025 表3 & 表6`）和准确数值/公式，使用清晰的分节、Markdown 表格与重点高亮。"""

    user_prompt = f"""### 【客户提问】
{question}{expert_corr_context}

---
### 【一、子系统工程耦合铁律锦囊 (Domain Engineering Playbook)】
{playbooks_context}

---
### 【二、已召回的工信部 2026《附3》同一型式判定条款原文】
{fu3_context or "（当前问题未直接指定附3条款，请参考下方国标条款）"}

---
### 【三、已召回的国家标准/行业标准原文与二维表格 (homologation.db)】
{clauses_context}

---
### 【四、已检出的跨法规/跨部委冲突与版本代差预警】
{conflicts_context}

请针对客户选定的【{veh_p['label']} | {pwr_p['label']} | {scn_p['label']}】，给出结构清晰、数据精确、可直接指导认证与工程试验的权威解答："""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def call_flagship_llm(
    messages: list[dict[str, str]],
    runtime_cfg: dict[str, str] | None = None,
) -> tuple[str, dict[str, Any]]:
    """
    调用高级旗舰大模型 (OpenAI 兼容接口：支持 Google Gemini API / Metapi / DeepSeek / Claude / OpenAI)。
    """
    cfg = load_llm_settings()
    if runtime_cfg:
        if runtime_cfg.get("api_base"):
            cfg["api_base"] = runtime_cfg["api_base"].rstrip("/")
        if runtime_cfg.get("api_key") and "..." not in runtime_cfg["api_key"]:
            cfg["api_key"] = runtime_cfg["api_key"].strip()
        if runtime_cfg.get("model"):
            cfg["model"] = runtime_cfg["model"].strip()

    if not cfg["api_key"]:
        raise ValueError("NO_API_KEY_CONFIGURED")

    url = f"{cfg['api_base']}/chat/completions"
    payload = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": 0.2,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg['api_key']}",
        "User-Agent": "Homologation-AI-Workbench/2.0",
    }

    t0 = time.perf_counter()
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        res_data = json.loads(resp.read().decode("utf-8"))

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    choice = res_data.get("choices", [{}])[0]
    msg_obj = choice.get("message", {})
    content = msg_obj.get("content", "")
    reasoning_content = msg_obj.get("reasoning_content", "")
    usage = res_data.get("usage", {})
    print(
        f"[LLM API OK] model={cfg['model']} | status=200 | elapsed={elapsed_ms}ms | "
        f"prompt_tok={usage.get('prompt_tokens')} | completion_tok={usage.get('completion_tokens')} | "
        f"reasoning_tok={usage.get('completion_tokens_details', {}).get('reasoning_tokens', 0)}",
        flush=True,
    )
    return content, {
        "mode": "FLAGSHIP_LLM",
        "model": cfg["model"],
        "api_base": cfg["api_base"],
        "elapsed_ms": elapsed_ms,
        "usage": usage,
        "reasoning_content": reasoning_content,
        "response_id": res_data.get("id"),
    }


def synthesize_deterministic_fallback(question: str, evidence: dict[str, Any], err_msg: str | None = None) -> str:
    """
    当用户尚未配置 API Key（或网络异常）时的本地确定性专家法典合成器：
    直接将命中的【工程耦合铁律锦囊】+【附3同一型式判定条款】+【核心国标条款与二维表格】+【跨法规冲突预警】
    组装成结构化报告，确保网页随时100%可用！
    """
    veh_p = evidence["vehicle_profile"]
    pwr_p = evidence["powertrain_profile"]
    scn_p = evidence["scene_profile"]
    sub_labels = "、".join(f"**{s['label_cn']}**" for s in evidence["matched_subsystems"])

    lines = [
        f"> 🎯 **当前锁定领域维度**：`{veh_p['label']}` ｜ `{pwr_p['label']}` ｜ `{scn_p['label']}`",
        f"> 🧩 **自动命中的跨标准耦合桶**：{sub_labels}",
    ]
    if err_msg and err_msg != "NO_API_KEY_CONFIGURED":
        lines.append(f"> ⚠️ **大模型接口提示**：`{err_msg}`（已自动切换为本地确定性法典与四层关联图谱直出模式）")
    else:
        lines.append(
            "> 💡 **当前处于「本地四层关联法典确定性直出模式」**：点击页面右上角 **【⚙️ 旗舰模型 API 配置】** 填入您的 Gemini API Key（或聚合网关 Key），即可激活 `gemini-2.5-pro` / `deepseek-reasoner` 深度自由推演。"
        )

    lines.extend(["", "---", "", "## 一、 核心工程判定与跨系统耦合铁律（系统内置专家锦囊）", ""])
    for pb in evidence["engineering_playbooks"]:
        lines.append(pb)
        lines.append("")

    if evidence["matched_fu3_rules"]:
        lines.extend(["---", "", "## 二、 命中的工信部 2026《附3》同一型式判定条件（按行业惯例称呼）", ""])
        for r in evidence["matched_fu3_rules"][:6]:
            stds_str = " / ".join(r["cited_stds"]) if r["cited_stds"] else "通用"
            lines.append(f"### 📌 {r['industry_label']}：{r['title']}（依据标准：`{stds_str}`）")
            lines.append(r["raw_text"])
            lines.append("")

    if evidence["matched_clauses"]:
        lines.extend(["---", "", "## 三、 命中的国家标准 / 行业标准核心条文与原版二维限值表", ""])
        for c in evidence["matched_clauses"][:10]:
            lines.append(f"### 📖 `{c['standard_code']}` 《{c['standard_title']}》 — 条款 `{c['clause_id']}` {c['clause_title']}")
            lines.append(c["raw_text"])
            lines.append("")

    if evidence["matched_conflicts"]:
        lines.extend(["---", "", "## 四、 跨法规 / 跨部委冲突与版本代差预警", ""])
        for cf in evidence["matched_conflicts"]:
            lines.append(f"### 🚨 {cf['id']} | {cf['title']}")
            for f in cf["findings"]:
                lines.append(f"- {f}")
            lines.append(f"- **💡 系统消解策略**：{cf['resolution_advice']}")
            lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 5. HTTP 服务路由处理器
# ---------------------------------------------------------------------------

KNOWLEDGE_ENGINE = HomologationKnowledgeEngine()


class WorkbenchRequestHandler(BaseHTTPRequestHandler):
    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html_path: Path) -> None:
        body = html_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self._send_json({"ok": True})

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            index_file = WEB_DIR / "index.html"
            if index_file.exists():
                self._send_html(index_file)
            else:
                self._send_json({"error": "web/index.html not found"}, status=404)
            return

        if path == "/api/meta":
            self._send_json(KNOWLEDGE_ENGINE.get_db_meta())
            return

        if path == "/api/search":
            qs = parse_qs(parsed.query)
            q = (qs.get("q", [""])[0]).strip()
            ev = KNOWLEDGE_ENGINE.retrieve_evidence_pack(q)
            self._send_json(ev)
            return

        if path == "/api/logs":
            log_file = OPS_DIR / "api_call_logs.jsonl"
            logs = []
            if log_file.exists():
                for line in log_file.read_text(encoding="utf-8").splitlines()[-20:]:
                    if line.strip():
                        logs.append(json.loads(line))
            self._send_json({"count": len(logs), "logs": list(reversed(logs))})
            return

        if path == "/api/issues":
            issues = load_all_issues()
            open_cnt = sum(1 for x in issues if x.get("status") != "FIXED")
            fixed_cnt = sum(1 for x in issues if x.get("status") == "FIXED")
            self._send_json(
                {
                    "total_count": len(issues),
                    "open_count": open_cnt,
                    "fixed_count": fixed_cnt,
                    "issues": list(reversed(issues)),
                }
            )
            return

        self._send_json({"error": f"Not found: {path}"}, status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        content_len = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(content_len).decode("utf-8") if content_len > 0 else "{}"
        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError:
            self._send_json({"error": "Invalid JSON body"}, status=400)
            return

        if path == "/api/config":
            saved = save_llm_settings_to_env(
                api_base=payload.get("api_base", ""),
                api_key=payload.get("api_key", ""),
                model=payload.get("model", ""),
            )
            self._send_json({"ok": True, "llm_config": saved})
            return

        if path == "/api/issues":
            action = payload.get("action", "create")
            if action == "update":
                updated = update_issue(
                    issue_id=payload.get("issue_id", ""),
                    status=payload.get("status"),
                    fix_action=payload.get("fix_action"),
                    root_cause=payload.get("root_cause"),
                )
                self._send_json({"ok": bool(updated), "issue": updated})
                return
            created = append_issue(
                source=payload.get("source", "USER_EXPERT_CORRECTION"),
                category=payload.get("category", "DOMAIN_LOGIC_OR_CLAUSE_FLAW"),
                severity=payload.get("severity", "HIGH"),
                trigger_question=payload.get("trigger_question", ""),
                symptom=payload.get("symptom", ""),
                root_cause=payload.get("root_cause", "专家在网页端核验回答时提交纠偏与真实答案"),
                fix_action=payload.get("fix_action", "待排查与修复"),
                status=payload.get("status", "OPEN"),
                expert_ground_truth=payload.get("expert_ground_truth", ""),
                subsystem_tags=payload.get("subsystem_tags") or KNOWLEDGE_ENGINE.detect_matching_subsystems(payload.get("trigger_question", "")),
            )
            self._send_json({"ok": True, "issue": created})
            return

        if path == "/api/chat":
            question = (payload.get("question") or "").strip()
            if not question:
                self._send_json({"error": "请输入您要咨询的汽车法规或视同判定问题"}, status=400)
                return

            vehicle_cat = payload.get("vehicle_category", "ALL")
            powertrain = payload.get("powertrain_type", "ALL")
            scene = payload.get("query_scene", "ALL")
            subsystem_tag = payload.get("subsystem_tag", "ALL")
            runtime_llm_cfg = payload.get("llm_config")

            t0 = time.perf_counter()
            evidence = KNOWLEDGE_ENGINE.retrieve_evidence_pack(
                question=question,
                vehicle_category=vehicle_cat,
                powertrain_type=powertrain,
                query_scene=scene,
                subsystem_tag=subsystem_tag if subsystem_tag != "ALL" else None,
            )
            retrieve_ms = int((time.perf_counter() - t0) * 1000)

            messages = build_expert_messages(question, evidence)
            try:
                answer_md, llm_meta = call_flagship_llm(messages, runtime_cfg=runtime_llm_cfg)
            except Exception as exc:
                err_str = str(exc)
                print(f"[LLM API FALLBACK] error={err_str}", flush=True)
                answer_md = synthesize_deterministic_fallback(question, evidence, err_msg=err_str)
                llm_meta = {
                    "mode": "DETERMINISTIC_KNOWLEDGE_GRAPH",
                    "model": "本地四层关联法典引擎 v2.0 (待配置旗舰 LLM API Key)",
                    "elapsed_ms": retrieve_ms,
                    "fallback_reason": err_str,
                }

            # 自动运行 5 项问答漏洞与逻辑异常探针，捕获即写入 qa_bug_and_logic_ledger.jsonl 并刷新 Markdown 看板
            filters_dict = {
                "vehicle_category": vehicle_cat,
                "powertrain_type": powertrain,
                "query_scene": scene,
                "subsystem_tag": subsystem_tag,
            }
            auto_detected_issues = []
            try:
                auto_detected_issues = auto_detect_and_record_issues(
                    question=question,
                    filters=filters_dict,
                    evidence=evidence,
                    llm_meta=llm_meta,
                    answer_md=answer_md,
                )
            except Exception as probe_exc:
                print(f"[AUTO PROBE WARN] {probe_exc}", flush=True)

            # 自动落盘完整请求与响应审计日志 (knowledge_base/operations/api_call_logs.jsonl)
            try:
                OPS_DIR.mkdir(parents=True, exist_ok=True)
                log_entry = {
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "question": question,
                    "filters": filters_dict,
                    "matched_subsystems": [s["tag"] for s in evidence["matched_subsystems"]],
                    "retrieve_ms": retrieve_ms,
                    "llm_meta": llm_meta,
                    "auto_detected_issues": [it.get("issue_id") for it in auto_detected_issues],
                    "answer_preview": answer_md[:500],
                    "answer_length": len(answer_md),
                }
                with open(OPS_DIR / "api_call_logs.jsonl", "a", encoding="utf-8") as lf:
                    lf.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
            except Exception as log_exc:
                print(f"[LOG WRITE WARN] {log_exc}", flush=True)

            self._send_json(
                {
                    "ok": True,
                    "question": question,
                    "retrieve_ms": retrieve_ms,
                    "llm_meta": llm_meta,
                    "auto_detected_issues": auto_detected_issues,
                    "answer_markdown": answer_md,
                    "evidence": {
                        "matched_subsystems": evidence["matched_subsystems"],
                        "vehicle_profile": evidence["vehicle_profile"],
                        "powertrain_profile": evidence["powertrain_profile"],
                        "scene_profile": evidence["scene_profile"],
                        "matched_fu3_rules": evidence["matched_fu3_rules"],
                        "matched_clauses": evidence["matched_clauses"],
                        "matched_conflicts": evidence["matched_conflicts"],
                    },
                }
            )
            return

        self._send_json({"error": f"Unknown POST endpoint: {path}"}, status=404)


def main() -> None:
    parser = argparse.ArgumentParser(description="启动中国汽车法规准入与同一型式判定智能工作台 Web API 服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址 (默认 127.0.0.1，外网访问可设 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8090, help="监听端口 (默认 8090)")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), WorkbenchRequestHandler)
    cfg = load_llm_settings()
    print("=" * 72)
    print("🚀 中国汽车法规准入与同一型式判定智能工作台 Web 服务已启动！")
    print(f"   🌐 浏览器访问地址 : http://{args.host}:{args.port}/")
    print(f"   🗄️ 本地知识库路径 : {DB_PATH}")
    print(f"   🧠 默认旗舰模型   : {cfg['model']} ({cfg['api_base']})")
    print(f"   🔑 API Key 状态   : {cfg['api_key_masked']}")
    print("=" * 72, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
