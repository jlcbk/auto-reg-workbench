#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
工信部《道路机动车辆产品准入审查要求 + 同一型式判定技术条件（2026正式版）》
双向映射与结构化视同判定规则编译器 (v1.0)

核心产出：
1. 任务一：第一模块《表1：汽车及挂车适用强检标准总表（165行/144项）》 <---> 第二模块《附3：汽车及挂车同一型式判定条件（310条）》双向映射矩阵
   - 输出 Markdown: 03_准入强检标准(表1)与同一型式判定(附3)双向映射总表.md
   - 输出 JSON:     table1_to_fu3_mapping.json
2. 任务二：第二模块《附3（310条：285项现行有效 + 25项已废止）》原子判定算子拆解与《表5（43项基本参数）+ 表6（876项备案参数）》字段级绑定法典
   - 输出 Markdown: 04_附3汽车同一型式判定(285项)结构化规则与参数映射法典.md
   - 输出 JSON:     fu3_structured_rules.json
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ED_DIR = ROOT_DIR / "knowledge_base" / "regulations" / "CN" / "MIIT" / "Gonggao_Access_SameType" / "editions" / "2026"
CLAUSES_JSON = ED_DIR / "clauses.json"

# 2024版三大灯具/反射器整合新国标与表1旧分项标准的映射关系
LAMP_CONSOLIDATED_MAP = {
    "02-01": ["5.8", "5.8.1", "5.8.2", "5.8.3"],          # GB 4599 汽车道路照明装置及系统/前照灯
    "02-02": ["5.8", "5.8.1"],                            # GB 21259 气体放电光源前照灯 -> 5.8.1 (GB 4599-2024整合)
    "02-03": ["5.9"],                                     # GB 4660 前雾灯配光性能 -> 5.9 (GB 4599-2024整合)
    "02-04": ["5.98", "5.8.1"],                           # GB 25991 LED前照灯 -> 5.98 / 5.8.1 (GB 4599-2024整合)
    "02-05": ["5.11", "5.12", "5.13", "5.14", "5.15", "5.16", "5.17"],  # GB 5920 前后位灯、示廓灯和制动灯 -> 5.11~5.17
    "02-06": ["5.10"],                                    # GB 11554 后雾灯配光性能 -> 5.10 (GB 5920-2024整合)
    "02-07": ["5.18", "5.18.1", "5.18.2"],                # GB 15235 倒车灯及慢行灯配光性能 -> 5.18 (GB 5920-2024整合)
    "02-08": ["5.19", "5.20", "5.21"],                    # GB 17509 前/后/侧转向信号灯配光性能 -> 5.19~5.21 (GB 5920-2024整合)
    "02-09": ["5.64"],                                    # GB 18099 侧标志灯配光性能 -> 5.64 (GB 5920-2024整合)
    "02-10": ["5.67"],                                    # GB 18409 驻车灯配光性能 -> 5.67 (GB 5920-2024整合)
    "02-11": ["5.91"],                                    # GB 18408 后牌照板照明装置配光性能 -> 5.91 (GB 5920-2024整合)
    "02-12": ["5.92"],                                    # GB 23255 昼间行驶灯配光性能 -> 5.92 (GB 5920-2024整合)
    "02-13": ["5.22", "5.23", "5.24", "5.25"],            # GB 11564 机动车回复反射器 -> 5.22~5.25
    "02-14": ["5.65"],                                    # GB 19151 机动车用三角警告牌 -> 5.65 (GB 11564-2024整合)
    "02-15": ["5.94", "5.94.1", "5.94.2", "5.95"],        # GB 23254 货车及挂车车身反光标识 -> 5.94/5.95 (GB 11564-2024整合)
    "02-16": ["5.97", "5.A4", "5.A4.1", "5.A4.2"],        # GB 25990 车辆尾部标志板 -> 5.97/5.A4 (GB 11564-2024整合)
}

# 表1特殊标准号/代号变更与附3/附7/正文的精确映射补偿
SPECIAL_SEQ_MAP = {
    "01-29": (["5.A5", "5.A5.1", "5.A5.2", "5.A5.3", "5.A5.4", "5.A5.5"], "附3.5.A5（原件笔误写为 GB/T 24545—2019）"),
    "01-35": (["附7.5.10"], "三轮汽车专属强检项，对应《附7：三轮汽车同一型式判定》5.10 安全标志"),
    "01-36": (["附7.5.1~5.35"], "三轮汽车整车安全通用规范，拆解对应《附7：三轮汽车同一型式判定》各专项"),
    "01-37": (["附7.5.11"], "三轮汽车专属强检项，对应《附7：三轮汽车同一型式判定》5.11 后视镜性能和安装要求"),
    "04-12": (["附7.5.29"], "三轮汽车专属强检项，对应《附7》5.29 自由加速烟度排放"),
    "04-13": (["附7.5.27"], "三轮汽车专属强检项，对应《附7》5.27 加速行驶车外噪声"),
    "04-14": (["附7.5.27"], "三轮汽车专属强检项，对应《附7》5.27 噪声限值"),
    "04-15": (["附7.5.28"], "三轮汽车专属强检项，对应《附7》5.28 柴油机排气污染物"),
    "04-16": (["附7.5.30"], "三轮汽车专属强检项，对应《附7》5.30 燃料消耗量"),
    "05-28": (["5.EJ", "5.EJ.1", "5.EJ.2", "5.EJ.3", "5.EJ.4"], "表1列工信部装〔2016〕377号文，附3.5.EJ已升级为国家标准 GB 38032—2020《电动客车安全要求》"),
    "05-37": (["5.EV"], "对应附3.5.EV《电动汽车换电安全要求》（GB/T 40032）"),
    "05-38": (["正文.3.25.1"], "定型试验规程由第一部分《正文.3.25.1 新能源汽车可靠性》统一规定（不走附3单项视同）"),
    "05-39": (["正文.3.25.1"], "定型试验规程由第一部分《正文.3.25.1 新能源汽车可靠性》统一规定（不走附3单项视同）"),
    "05-40": (["正文.3.25.1"], "定型试验规程由第一部分《正文.3.25.1 新能源汽车可靠性》统一规定（不走附3单项视同）"),
    "05-41": (["正文.3.25.1"], "定型试验规程由第一部分《正文.3.25.1 新能源汽车可靠性》统一规定（不走附3单项视同）"),
    "05-43": (["5.EA", "5.ED"], "2024新增推荐性转准入标准，碰撞后氢系统安全目前结合 5.EA (GB/T 24549) 与 5.ED (GB/T 26990) 判定"),
}

# 附3内部“同一实验新旧版本并存”映射字典：旧版子项 -> (替代它的最新版子项, 旧版标准号, 最新版标准号)
LEGACY_TO_LATEST_SUBITEM_MAP = {
    "5.35.1": ("5.35.2", "GB 11555—2009", "GB 11555—2025"),
    "5.36.1": ("5.36.2", "GB 11555—2009", "GB 11555—2025"),
    "5.42.1": ("5.42.2", "GB 11566—2009", "GB 11566—2024"),
    "5.42.3": ("5.42.4", "GB 20182—2006", "GB 20182—2024"),
    "5.47.2": ("5.47.3", "GB 21670—2008", "GB 21670—2025"),
    "5.48.1.1": ("5.48.1.2", "GB 17675—2021", "GB 17675—2025"),
    "5.48.2.1": ("5.48.2.2", "GB 17675—2021", "GB 17675—2025"),
    "5.48.3.1": ("5.48.3.2", "GB 17675—2021", "GB 17675—2025"),
    "5.74.1": ("5.74.2", "GB 19578—2021", "GB 19578—2024"),
    "5.74.3": ("5.74.4", "GB 20997—2015", "GB 20997—2024"),
    "5.75.1": ("5.75.2", "GB 20071—2006", "GB 20071—2025"),
    "5.76.1": ("5.76.2", "GB 20072—2006", "GB 20072—2024"),
    "5.81.1.2": ("5.81.1.3", "GB 21670—2008", "GB 21670—2025"),
    "5.81.3.1": ("5.81.3.2", "GB 21670—2008", "GB 21670—2025"),
    "5.82.1": ("5.82.2", "GB 21668—2008", "GB 21668—2025"),
    "5.83.1": ("5.83.2", "GB 15740—2006", "GB 15740—2024"),
    "5.A4.1": ("5.A4.2", "GB 25990—2010", "GB 11564—2024"),
    "5.E1.4.1": ("5.E1.4.2", "GB 38031—2020", "GB 38031—2025"),
    "5.E2.1": ("5.E2.2", "GB/T 18488.1/.2—2015", "GB/T 18488—2024"),
    "5.E2.1.1": ("5.E2.2.1", "GB/T 18488.1/.2—2015", "GB/T 18488—2024"),
    "5.E2.1.2": ("5.E2.2.2", "GB/T 18488.1/.2—2015", "GB/T 18488—2024"),
    "5.E7.1": ("5.E7.4", "GB/T 18386—2017", "GB/T 18386.1—2021 / .2—2022"),
    "5.E7.3": ("5.E7.5", "GB/T 19753—2013", "GB/T 19753—2021"),
}
LATEST_SUBITEMS_SET = {v[0] for v in LEGACY_TO_LATEST_SUBITEM_MAP.values()}


def to_industry_item_label(lid: str) -> str:
    """将 '5.47.1' 转化为行业通称 '第47项(47.1)'，将 '5.A3' 转化为 '第A3项'。"""
    short_id = re.sub(r"^5\.", "", lid)
    root_id = short_id.split(".")[0]
    if "." in short_id:
        return f"第{root_id}项({short_id})"
    return f"第{root_id}项"


def norm_std_base(s: str) -> str:
    s = s.replace(" ", "").upper()
    s = s.replace("GB/T", "GB").replace("GB/Z", "GB").replace("QC/T", "QC")
    m = re.search(r"((?:GB|QC|JB/T|HJ|CNCA)[A-Z0-9\.]*?)(?:[—\-]\d{4}|$)", s)
    code = m.group(1) if m else s
    return code.split(".")[0]


def norm_std_exact(s: str) -> str:
    s = s.replace(" ", "").upper()
    s = s.replace("GB/T", "GB").replace("GB/Z", "GB").replace("QC/T", "QC")
    m = re.search(r"((?:GB|QC|JB/T|HJ|CNCA)[A-Z0-9\.]*?)(?:[—\-]\d{4}|$)", s)
    return m.group(1) if m else s


def parse_table1(clauses: dict) -> list[dict]:
    c221 = clauses["正文.2.2.1"]["raw_text"]
    trs = re.findall(r"<tr>(.*?)</tr>", c221, flags=re.DOTALL)
    grid = []
    active_rowspans: dict[int, list] = {}
    for tr in trs[1:]:
        cells = re.findall(r"<t[hd]([^>]*)>(.*?)</t[hd]>", tr, flags=re.DOTALL)
        row_vals = []
        cell_iter = iter(cells)
        for col in range(9):
            if col in active_rowspans and active_rowspans[col][0] > 0:
                row_vals.append(active_rowspans[col][1])
                active_rowspans[col][0] -= 1
            else:
                try:
                    attr, txt = next(cell_iter)
                    clean_txt = re.sub(r"<[^>]+>", "", txt).strip()
                    m_rs = re.search(r'rowspan="(\d+)"', attr)
                    if m_rs and int(m_rs.group(1)) > 1:
                        active_rowspans[col] = [int(m_rs.group(1)) - 1, clean_txt]
                    row_vals.append(clean_txt)
                except StopIteration:
                    row_vals.append("")
        if not row_vals[1] or row_vals[0].startswith("备注"):
            continue
        grid.append(
            {
                "category": row_vals[0],
                "seq": row_vals[1],
                "std_code": row_vals[2],
                "std_name": row_vals[3],
                "M_passenger": row_vals[4],
                "N_truck": row_vals[5],
                "M_bus": row_vals[6],
                "O_trailer": row_vals[7],
                "three_wheeler": row_vals[8],
            }
        )
    return grid


def parse_gonggao_parameters(clauses: dict) -> tuple[list[dict], list[dict]]:
    """提取表5（43项车辆基本特征参数）与表6（876项其他参数及图纸清单）。"""
    t5_list = []
    for tr in re.findall(r"<tr>(.*?)</tr>", clauses["正文.4.1"]["raw_text"], flags=re.DOTALL)[1:]:
        cells = [re.sub(r"<[^>]+>", "", txt).strip() for _, txt in re.findall(r"<t[hd]([^>]*)>(.*?)</t[hd]>", tr, flags=re.DOTALL)]
        if len(cells) >= 2 and cells[0].isdigit():
            t5_list.append({"table": "表5", "param_id": f"表5#{cells[0]}", "seq": int(cells[0]), "name": cells[1]})

    t6_list = []
    for tr in re.findall(r"<tr>(.*?)</tr>", clauses["正文.4.2"]["raw_text"], flags=re.DOTALL)[1:]:
        cells = [re.sub(r"<[^>]+>", "", txt).strip() for _, txt in re.findall(r"<t[hd]([^>]*)>(.*?)</t[hd]>", tr, flags=re.DOTALL)]
        if len(cells) >= 2 and cells[0].isdigit():
            t6_list.append({"table": "表6", "param_id": f"表6#{cells[0]}", "seq": int(cells[0]), "name": cells[1]})

    return t5_list, t6_list


# 关键词 -> 表5/表6 官方参数编号与名称的高精度业务映射词典
DOMAIN_PARAM_RULES = [
    (r"生产企业|集团|子公司", ["表5#1 企业名称", "表6#3 底盘生产地址"]),
    (r"商标|标识|标志", ["表5#2 产品商标", "表6#1 企业简称", "表6#4 车辆前后部图形LOGO标识"]),
    (r"燃料箱加注口.*排气管|通气口.*排气管", ["表6#275 燃料箱加注口与排气管的出口端距离", "表6#276 燃料箱通气口与排气管的出口端距离"]),
    (r"排气管.*(?:数量|位置|朝向)", ["表6#372 排气管排气出口数量", "表6#373 排气管排气出口位置及朝向"]),
    (r"燃油箱|燃料箱", ["表6#271 燃油箱型号及生产企业", "表6#272 燃油箱容积(L)", "表6#273 燃油箱材料", "表6#283 燃油箱空载状态下离地间隙(mm)", "表6#864 燃油箱安装位置简图"]),
    (r"炭罐|蒸发", ["表6#284 活性炭罐型号及生产企业", "表6#285 炭罐的有效容积(mL)", "表6#290 燃油蒸发控制系统型号及生产企业"]),
    (r"呼吸阀", ["表6#277 燃油箱呼吸阀设定压力(kPa)", "表6#278 燃油箱呼吸阀型号及生产企业"]),
    (r"轮距", ["表5#23 前轮距(mm)", "表5#24 后轮距(mm)"]),
    (r"轴距", ["表5#20 轴距(mm)"]),
    (r"外廓尺寸|车辆长度|车宽|车高|车身尺寸", ["表5#5 外形尺寸(mm)：长宽高"]),
    (r"整备质量|基准质量|运行质量", ["表5#11 整备质量(kg)"]),
    (r"最大.*总质量|总质量", ["表5#9 总质量(kg)"]),
    (r"轴荷|轴载", ["表5#21 轴荷(kg)", "表6#29 转向轴满载轴荷(kg)"]),
    (r"质心高度|重心", ["表6#48 整车质心高度(空载/满载,mm)", "表6#53 总有效质量时的质心高度(mm)"]),
    (r"悬架", ["表5#18 钢板弹簧片数", "表6#316 前悬架型式", "表6#317 后悬架型式"]),
    (r"轮胎", ["表5#22 轮胎数", "表5#25 轮胎规格"]),
    (r"转向盘|转向柱|转向器|转向系|转向助力|转向", ["表5#17 转向形式", "表6#331 转向盘型号及生产企业", "表6#335 转向柱结构型式", "表6#339 转向器型式", "表6#340 转向器型号及生产企业", "表6#342 转向助力型式", "表6#871 转向系统结构布置示意图"]),
    (r"防抱制动|ABS|EBS", ["表5#33 防抱死制动系统", "表6#355 防抱死制动系统(ABS)型号及生产企业", "表6#356 电子制动系统/EBS型号及生产企业"]),
    (r"自动紧急制动|AEBS", ["表6#357 自动紧急制动系统型号(AEBS)及生产企业", "表6#739 有无自动紧急制动功能", "表6#740 AEBS运行车速范围"]),
    (r"制动衬片|制动器|制动钳|制动盘|制动鼓|制动系|制动软管|制动", ["表6#343 行车制动系型式", "表6#345 驻车制动系型式", "表6#348 制动助力器助力方式", "表6#349 制动钳型号及生产企业", "表6#350 制动盘型号", "表6#351 制动鼓型号", "表6#353 制动衬片型号", "表6#839 制动系统布置简图"]),
    (r"前照灯|远光|近光", ["表6#381 远光光束照射位置前照灯型号及生产企业", "表6#382 近光光束照射位置前照灯型号及生产企业"]),
    (r"前雾灯|后雾灯|雾灯", ["表6#383 前雾灯型号及生产企业", "表6#384 后雾灯型号及生产企业"]),
    (r"转向信号灯", ["表6#392 前转向信号灯型号及生产企业", "表6#393 后转向信号灯型号及生产企业", "表6#394 侧转向信号灯型号及生产企业"]),
    (r"位置灯|示廓灯|制动灯|倒车灯|驻车灯|侧标志灯|牌照灯|昼间行驶灯", ["表6#385 前位置灯型号", "表6#386 后位置灯型号", "表6#387 示廓灯型号", "表6#389 制动灯型号", "表6#391 倒车灯型号", "表6#395 昼间行驶灯型号"]),
    (r"回复反射器|反光标识|标志板|三角警告牌", ["表6#400 后回复反射器型号及生产企业", "表6#403 侧回复反射器型号及生产企业", "表6#405 货车及挂车车身反光标识型号及生产企业", "表6#407 三角警告牌型号及生产企业"]),
    (r"后视镜|间接视野|视野", ["表6#409 内视镜型号及生产企业", "表6#410 主外视镜型号及生产企业", "表6#411 广角外视镜型号及生产企业", "表6#412 补盲外视镜型号及生产企业"]),
    (r"刮水器|洗涤器|除霜|除雾", ["表6#416 风窗玻璃刮水器型号及生产企业", "表6#418 风窗玻璃洗涤器型号及生产企业", "表6#420 除霜除雾装置型号及生产企业"]),
    (r"安全玻璃|风窗玻璃|玻璃", ["表6#414 前风窗玻璃型号及生产企业", "表6#415 前风窗以外玻璃型号及生产企业"]),
    (r"安全带|约束系统|ISOFIX", ["表6#424 驾驶员座椅安全带固定点数量", "表6#425 驾驶员安全带型号及生产企业", "表6#487 儿童座椅类型及固定方式"]),
    (r"座椅|头枕", ["表6#8 座椅排数", "表6#458 驾驶员座椅型式", "表6#459 驾驶员座椅型号及生产企业", "表6#463 驾驶员座椅头枕型号及生产企业", "表6#841 M类车辆座椅布置简图"]),
    (r"门锁|门铰链|车门", ["表6#491 车门锁型号及生产企业", "表6#492 车门铰链型号及生产企业"]),
    (r"发动机|气缸|排量|功率|喷油|增压|中冷|EGR|催化转化器|颗粒捕集器|OBD|曲轴箱", ["表5#34 发动机型号", "表5#35 发动机生产企业", "表5#36 排量(mL)", "表5#37 功率(kW)", "表6#99 气缸数", "表6#120 催化转化器型号及生产企业", "表6#135 颗粒捕集器(DPF/GPF)型号及生产企业", "表6#151 OBD系统型号及生产企业"]),
    (r"变速器|传动比|主减速比|驱动型式", ["表6#291 变速器型号及生产企业", "表6#292 变速器型式", "表6#294 各挡传动比", "表6#296 主减速器速比"]),
    (r"动力蓄电池|蓄电池|单体|电池包|可充电储能|BMS|超级电容", ["表6#537 储能装置种类", "表6#538 储能装置单体型号及生产企业", "表6#539 储能装置总成型号及生产企业", "表6#542 储能装置总成标称电压(V)", "表6#543 储能装置总成标称容量(Ah)", "表6#544 储能装置总成总能量(kWh)", "表6#553 电池管理系统(BMS)型号及生产企业"]),
    (r"驱动电机|电机控制器|电机", ["表6#559 驱动电机类型", "表6#560 驱动电机型号及生产企业", "表6#561 驱动电机峰值功率/额定功率(kW)", "表6#565 驱动电机控制器型号及生产企业"]),
    (r"燃料电池|加氢口|储氢气瓶|车载氢系统|供氢", ["表6#573 燃料电池发动机型号及生产企业", "表6#574 燃料电池发动机额定功率(kW)", "表6#581 储氢气瓶型号及生产企业", "表6#582 储氢气瓶公称工作压力(MPa)"]),
    (r"充电接口|充电连接|充电机|EVCC|充电", ["表6#568 车载充电机型号及生产企业", "表6#596 交流充电接口型号及生产企业", "表6#597 直流充电接口型号及生产企业"]),
    (r"事件数据记录|EDR", ["表6#736 事件数据记录系统(EDR)控制器型号及生产企业", "表6#737 EDR软件版本"]),
    (r"远程服务与管理|车载终端|T-BOX", ["表6#600 车载终端型号及生产企业"]),
    (r"胎压|TPMS|气压监测", ["表6#330 胎压监测系统(TPMS)型号及生产企业"]),
    (r"限速装置|限速系统|限速", ["表6#686 限速装置型号及生产企业", "表6#687 限速功能控制方式"]),
    (r"燃气|气瓶|蒸发调压器|加气口", ["表6#243 燃气气瓶型号及生产企业", "表6#855 燃气汽车气瓶、管路、排气管整车布置简图"]),
    (r"护栏|防护装置|前下部防护|后下部防护|侧防护", ["表5#4 侧后下部防护装置照片", "表6#505 侧面防护装置材料", "表6#508 后下部防护装置材料及截面尺寸"]),
    (r"牵引连接|牵引座|牵引销|牵引杆|牵引装置", ["表5#30 准拖挂车总质量(kg)", "表5#31 半挂车鞍座最大允许承载质量(kg)", "表6#522 牵引装置型号及生产企业"]),
    (r"车速表|仪表", ["表6#676 车速表型号及生产企业"]),
    (r"喇叭", ["表6#678 喇叭型号及生产企业"]),
    (r"内饰材料|燃烧特性|阻燃", ["表6#516 座椅面料结构", "表6#517 座椅面料材料"]),
    (r"信息安全|软件升级|OTA", ["表6#741 具备OTA功能的控制器名称、数量及软件版本"]),
    (r"组合驾驶辅助|驾驶自动化|自动驾驶", ["表6#738 组合驾驶辅助系统硬件及软件版本"]),
    (r"电子稳定控制|ESC", ["表6#358 汽车电子稳定控制系统(ESC)型号及生产企业"]),
    (r"不停车收费|ETC", ["表6#734 ETC车载装置型号及生产企业"]),
    (r"起重尾板|尾板", ["表6#732 车用起重尾板型号及生产企业"]),
]


def match_gonggao_params(text: str, title: str) -> list[str]:
    combined = f"{title} {text}"
    matched = []
    for pat, params in DOMAIN_PARAM_RULES:
        if re.search(pat, combined):
            for p in params:
                if p not in matched:
                    matched.append(p)
    if not matched:
        if "4.5" in combined and "4.9" in combined:
            matched = ["部件备案参数：零部件生产企业、规格型号、结构及功能参数"]
        else:
            matched = ["专项检验报告备案技术参数（详见具体总成/系统检验报告）"]
    return matched[:6]


def classify_predicate_operator(cond_text: str) -> tuple[str, str, list[str]]:
    """
    将单条视同判定条件拆解为 (算子代码, 算子中文标签, 提取的量化阈值列表)。
    """
    thresholds = re.findall(
        r"(?:±\s*\d+(?:\.\d+)?%|\d+(?:\.\d+)?\s*%|\d+(?:\.\d+)?\s*(?:mm|kg|kPa|MPa|mL|L|kW|V|Ah|℃|K|°|倍)|\|E\|\s*\\leqslant\s*8\\%|1\.\d+)",
        cond_text,
    )
    if re.search(r"无视同|不能视同|不视同|不得视同", cond_text):
        return "NO_SHITONG_VETO", "一票否决（无视同）", thresholds
    if re.search(r"按\s*4\.5.*4\.9\s*条款", cond_text):
        return "COMPONENT_4_5", "部件级通则（企业+型号+结构功能相同）", thresholds
    if re.search(r"CCC\s*证书", cond_text):
        return "CCC_EXEMPT", "CCC证书直接备案豁免", thresholds
    if re.search(r"同一(?:产品)?型号.*检验一次", cond_text):
        return "SAME_MODEL_ONCE", "同一型号仅检验一次", thresholds
    if re.search(r"^同\s*[0-9A-Z\.]+|符合\s*GB.*同一型式判定|同.*同一型式判定|同轻型汽车", cond_text.strip()):
        return "CROSS_REF", "跨条款引用视同", thresholds
    if re.search(r"满足以下.*之一|两种情况之一", cond_text):
        return "OR_BRANCH", "多分支满足其一（OR）", thresholds
    if thresholds and re.search(r"不超过|以内|不大于|不小于|变化|之差|之比|比例|\|E\||范围", cond_text):
        return "TOLERANCE_BAND", "数值/百分比容差包络", thresholds
    if re.search(r"相同或(?:增加|增大|加宽|加强|加厚|提高|升高|增多|变大|延伸)|不低于|不少于|大于或等于", cond_text):
        return "DIRECTIONAL_INCREASE", "单向安全包络（相同或增加/加强 ≥）", thresholds
    if re.search(r"相同或(?:减少|减小|降低|减轻|缩短|变小)|不高于|不大于|小于或等于", cond_text):
        return "DIRECTIONAL_DECREASE", "单向安全包络（相同或减少/降低 ≤）", thresholds
    return "EQUAL", "完全一致（==）", thresholds


def build_fu3_structured_rules(clauses: dict, t1_rows: list[dict]) -> tuple[dict[str, dict], list[dict]]:
    # 1. 收集所有附3.5.*条款并完成父子标准号继承
    fu3_dict: dict[str, dict] = {}
    for cid, c in clauses.items():
        if not cid.startswith("附3.5."):
            continue
        lid = c["local_id"]
        raw = c["raw_text"]
        first_para = [ln.strip() for ln in raw.splitlines() if ln.strip()][0] if raw.strip() else ""
        title_clean = first_para if len(first_para) <= 55 else re.sub(r"^5\.[A-Z0-9\.]+\s*", "", c["clause_title"]).strip()

        # 提取条款内引用的标准号（含年份）
        cited_stds = []
        for m in re.finditer(
            r"((?:GB/T|GB/Z|GB|QC/T|QC|JB/T|HJ|CNCA)[\s]*[0-9]{3,5}(?:\.[0-9]+)?(?:\s*[—\-]\s*[0-9]{4})?(?:（含第[0-9]号修改单）)?|工信部节〔2012〕42\s*号)",
            raw,
        ):
            val = re.sub(r"\s+", " ", m.group(1)).strip()
            if val not in cited_stds:
                cited_stds.append(val)

        fu3_dict[lid] = {
            "clause_id": cid,
            "local_id": lid,
            "title": title_clean,
            "cited_stds": cited_stds,
            "norm_stds_exact": {norm_std_exact(s) for s in cited_stds},
            "norm_stds_base": {norm_std_base(s) for s in cited_stds},
            "raw_text": raw,
            "mapped_table1_seqs": [],
        }

    # 父子标准继承：若 5.X.Y 未写标准号，继承父级 5.X 的标准号；反之父级也汇总子级标准号
    for lid, info in list(fu3_dict.items()):
        parts = lid.split(".")
        if len(parts) >= 3:
            parent_id = ".".join(parts[:2])
            if parent_id in fu3_dict:
                if not info["cited_stds"] and fu3_dict[parent_id]["cited_stds"]:
                    info["cited_stds"] = list(fu3_dict[parent_id]["cited_stds"])
                    info["norm_stds_exact"] = set(fu3_dict[parent_id]["norm_stds_exact"])
                    info["norm_stds_base"] = set(fu3_dict[parent_id]["norm_stds_base"])
                elif info["cited_stds"]:
                    for s in info["cited_stds"]:
                        if s not in fu3_dict[parent_id]["cited_stds"]:
                            fu3_dict[parent_id]["cited_stds"].append(s)
                    fu3_dict[parent_id]["norm_stds_exact"].update(info["norm_stds_exact"])
                    fu3_dict[parent_id]["norm_stds_base"].update(info["norm_stds_base"])

    # 2. 建立 表1 (165行) <-> 附3 双向映射
    t1_mapped_rows = []
    for r in t1_rows:
        seq = r["seq"]
        std_raw = r["std_code"]
        n_exact = norm_std_exact(std_raw)
        n_base = norm_std_base(std_raw)

        matched_lids = []
        mapping_note = "标准号直接对齐"

        # 优先检查 2024 灯具/反射器整合标准映射
        if seq in LAMP_CONSOLIDATED_MAP:
            matched_lids = LAMP_CONSOLIDATED_MAP[seq]
            if std_raw not in ("GB4599", "GB5920", "GB11564"):
                mapping_note = "2024灯具新国标整合映射（表1保留旧分项标准与新国标并行，附3统一按 GB 4599/5920/11564—2024 判定）"

        # 检查特殊映射表
        elif seq in SPECIAL_SEQ_MAP:
            matched_lids, mapping_note = SPECIAL_SEQ_MAP[seq]

        else:
            # 精确标准号匹配
            for lid, info in fu3_dict.items():
                if n_exact in info["norm_stds_exact"]:
                    matched_lids.append(lid)
            # 若精确未命中，使用主标准号匹配（如 GB 20234.1 <-> GB 20234）
            if not matched_lids:
                for lid, info in fu3_dict.items():
                    if n_base in info["norm_stds_base"]:
                        matched_lids.append(lid)
                        mapping_note = "标准主号族系对齐"

        # 反向记录到 fu3_dict
        for lid in matched_lids:
            if lid in fu3_dict and seq not in fu3_dict[lid]["mapped_table1_seqs"]:
                fu3_dict[lid]["mapped_table1_seqs"].append(seq)
                # 同步给子条款
                for sub_lid, sub_info in fu3_dict.items():
                    if sub_lid.startswith(lid + ".") and seq not in sub_info["mapped_table1_seqs"]:
                        sub_info["mapped_table1_seqs"].append(seq)

        r_copy = dict(r)
        r_copy["matched_fu3_clauses"] = matched_lids
        r_copy["mapping_note"] = mapping_note
        t1_mapped_rows.append(r_copy)

    # 补充 5.J1~5.J3 甲醇汽车试点通知映射说明
    for lid in ("5.J", "5.J1", "5.J2", "5.J3", "5.J3.1", "5.J3.2"):
        if lid in fu3_dict and not fu3_dict[lid]["mapped_table1_seqs"]:
            fu3_dict[lid]["mapped_table1_seqs"].append("表1备注3(甲醇汽车试点)")

    # 3. 拆解附3全部 310 个条款的原子判定谓词与参数绑定
    for lid, info in fu3_dict.items():
        raw = info["raw_text"]
        if "已废止" in raw or raw.strip().endswith("暂无"):
            info["status"] = "ABOLISHED"
        else:
            info["status"] = "ACTIVE"

        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        predicates = []
        notes = []
        sw_exempt = False

        for ln in lines[1:]:
            # 跳过纯标准号行
            if re.match(r"^(?:GB|GB/T|QC/T|JB/T|HJ|CNCA|工信部)[/\sA-Za-z0-9\.\-—（）\(\)、，阶段]+$", ln) and len(ln) <= 65:
                continue
            if ln.startswith(("注：", "注:", "注1", "注2", "备注：")):
                notes.append(ln)
                if "无视同" in ln or "不能视同" in ln:
                    op_code, op_label, thresh = classify_predicate_operator(ln)
                    predicates.append(
                        {
                            "level": 1,
                            "text": ln,
                            "operator": op_code,
                            "operator_label": op_label,
                            "thresholds": thresh,
                        }
                    )
                continue

            level = 2 if ln.startswith("  -") else 1
            clean_ln = re.sub(r"^[\-\s•]+", "", ln).strip()
            if not clean_ln:
                continue

            op_code, op_label, thresh = classify_predicate_operator(clean_ln)
            if re.search(r"软件版本.*允许|允许.*软件版本|不影响.*版本", clean_ln):
                sw_exempt = True

            predicates.append(
                {
                    "level": level,
                    "text": clean_ln,
                    "operator": op_code,
                    "operator_label": op_label,
                    "thresholds": thresh,
                }
            )

        info["predicates"] = predicates
        info["notes"] = notes
        info["software_version_exemption"] = sw_exempt
        info["bound_gonggao_params"] = match_gonggao_params(raw, info["title"])
        info["industry_label"] = to_industry_item_label(lid)
        if lid in LEGACY_TO_LATEST_SUBITEM_MAP:
            sup_lid, old_std, new_std = LEGACY_TO_LATEST_SUBITEM_MAP[lid]
            info["version_status"] = "LEGACY_TRANSITION"
            info["version_note"] = f"🕰️ 旧版标准（{old_std}），默认优先适用最新版 {to_industry_item_label(sup_lid)}（{new_std}）"
            info["superseded_by"] = sup_lid
        elif lid in LATEST_SUBITEMS_SET:
            info["version_status"] = "LATEST_PREFERRED"
            info["version_note"] = "🌟 最新版标准（默认优先适用）"
            info["superseded_by"] = None
        else:
            info["version_status"] = "CURRENT_SINGLE"
            info["version_note"] = "✅ 现行有效标准"
            info["superseded_by"] = None
        # 清理 set 以便 JSON 序列化
        info["norm_stds_exact"] = sorted(info["norm_stds_exact"])
        info["norm_stds_base"] = sorted(info["norm_stds_base"])

    return fu3_dict, t1_mapped_rows


def write_markdown_reports(fu3_dict: dict[str, dict], t1_mapped_rows: list[dict], t5_list: list[dict], t6_list: list[dict]):
    # 保存结构化 JSON
    with open(ED_DIR / "table1_to_fu3_mapping.json", "w", encoding="utf-8") as f:
        json.dump(t1_mapped_rows, f, ensure_ascii=False, indent=2)
    with open(ED_DIR / "fu3_structured_rules.json", "w", encoding="utf-8") as f:
        json.dump(fu3_dict, f, ensure_ascii=False, indent=2)

    # =========================================================================
    # 报告 03：准入强检标准(表1)与同一型式判定(附3)双向映射总表.md
    # =========================================================================
    md3 = [
        "# 第一部分《表1：适用强检标准总表》与第二部分《附3：同一型式判定条件》双向映射总表",
        "",
        "> **工程定位**：打通《产品准入审查要求》与《同一型式判定技术条件》的核心桥梁。  ",
        f"> **覆盖规模**：第一部分表1全部 **{len(t1_mapped_rows)} 行强检标准记录（覆盖 01～06 六大类）** $\\Longleftrightarrow$ 第二部分附3全部 **310 个同一型式判定条款节点（`5.1 ~ 5.J3`）** + 附7（三轮汽车 35 项）。",
        "",
        "---",
        "",
        "## 一、跨模块映射中发现的 4 类关键法规对齐特征（工程师必读）",
        "",
        "在将第一部分《表1》的 165 行标准与第二部分《附3》的 310 个条款进行逐项比对后，我们梳理出以下 **4 个直接影响视同判定准确性的核心规律**：",
        "",
        "1. **一标对多条（综合性大标准在《附3》中按子试验拆解）**：",
        "   - 例如表1中的 `01-01 GB 7258 机动车运行安全技术条件`，在《附3》中被拆解为 **5 个独立视同判定条款**：[`5.47.4` 驻车制动坡度](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/02_同一型号与同一型式判定技术条件_2026完整还原版.md#L1265-L1275)、[`5.58.1` 侧翻稳定角](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/02_同一型号与同一型式判定技术条件_2026完整还原版.md#L1469-L1480)、[`5.59` 燃油系统及排气管](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/02_同一型号与同一型式判定技术条件_2026完整还原版.md#L1490-L1495)、[`5.60` 汽车标记](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/02_同一型号与同一型式判定技术条件_2026完整还原版.md#L1496-L1502)、[`5.88` 客车上部结构强度](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/02_同一型号与同一型式判定技术条件_2026完整还原版.md#L2043-L2057)；",
        "   - 又如 `04-01 GB 18352.6 轻型汽车污染物排放限值（中国第六阶段）`，在《附3》中对应 **`5.D0 ~ 5.D9` 共 10 个独立子试验条款**（Ⅰ型常温冷起动、Ⅱ型RDE、Ⅲ型曲轴箱、Ⅳ型蒸发、Ⅴ型尾气耐久、Ⅴ型蒸发耐久、Ⅵ型低温、Ⅶ型加油ORVR、OBD、再生因子）。",
        "2. **2024版三大灯具/反射器新国标的“多对一/一对多”整合映射（`02-01 ~ 02-15`）**：",
        "   - 表1同时保留了旧版分项灯具标准（如 `GB 21259` 气体放电前照灯、`GB 25991` LED前照灯、`GB 4660` 前雾灯、`GB 18099` 侧标志灯、`GB 19151` 三角警告牌、`GB 23254` 车身反光标识）与 2024 整合新国标（`GB 4599—2024`、`GB 5920—2024`、`GB 11564—2024`）；",
        "   - 而在《附3》中，`5.14~5.16`、`5.21~5.28`、`5.64`、`5.65`、`5.67`、`5.89`、`5.94` 已将引用标准号**全部统一切换为 `GB 4599—2024`、`GB 5920—2024`、`GB 11564—2024`**。",
        "3. **表1与附3的标准代号差异与笔误修正**：",
        "   - **电动客车安全（`05-28`）**：表1仍写作 `工信部装〔2016〕377号文`，而《附3》中的 [`5.EJ 电动客车安全要求`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/02_同一型号与同一型式判定技术条件_2026完整还原版.md#L3055-L3091) 已升级为强标 **`GB 38032—2020`**；",
        "   - **车速限制系统（`01-29`）**：表1为强标 `GB 24545`，而《附3》[`5.A5 车速限速系统`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/02_同一型号与同一型式判定技术条件_2026完整还原版.md#L2218-L2251) 原件笔误印成了 `GB/T 24545—2019`；",
        "   - **定型试验规程（`05-38 ~ 05-41`）**：定型试验不设《附3》单项视同，直接受第一部分 [`正文.3.25.1 新能源汽车可靠性`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/01_道路机动车辆产品准入审查要求_2026完整还原版.md#L2876-L2878) 管辖。",
        "4. **表1中“三轮汽车”专属标准分流至《附7》**：",
        "   - 表1第9列为“三轮汽车”，因此表1中的 `01-35~01-37`（`GB 10396`、`GB 18320`、`GB/T 19134`）和 `04-12~04-16`（`GB 18322`、`GB 19757`、`GB 18321`、`GB 20891`、`GB 21377`）仅对三轮汽车打 `√`，其视同判定条件不在《附3》，而在 **[`附7：三轮汽车产品同一型式判定技术条件`](file:///Users/cui/Documents/Projects/homologation/knowledge_base/regulations/CN/MIIT/Gonggao_Access_SameType/editions/2026/02_同一型号与同一型式判定技术条件_2026完整还原版.md#L4224-L4616)**。",
        "",
        "---",
        "",
        "## 二、正向映射总表：表1（165行强检标准） $\\longrightarrow$ 附3/附7（视同判定条款）",
        "",
        "| 类别 | 序号 | 表1标准号 | 表1标准名称 | 乘用车 | 货车 | 客车 | 挂车 | 三轮 | 对应《附3/附7》视同条款编号 | 对应《附3》检验项目名称 | 映射关系说明 |",
        "| :--- | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- | :--- |",
    ]

    for r in t1_mapped_rows:
        lids = r["matched_fu3_clauses"]
        lid_str = "、".join(f"`{x}`" for x in lids) if lids else "—"
        titles = []
        for x in lids:
            if x in fu3_dict:
                t_name = f"{x} {fu3_dict[x]['title']}"
                if t_name not in titles:
                    titles.append(t_name)
            else:
                titles.append(x)
        title_str = "<br>".join(titles[:4]) + (f"<br>等共 {len(titles)} 项" if len(titles) > 4 else "")
        md3.append(
            f"| {r['category']} | `{r['seq']}` | `{r['std_code']}` | {r['std_name']} | {r['M_passenger']} | {r['N_truck']} | {r['M_bus']} | {r['O_trailer']} | {r['three_wheeler']} | {lid_str} | {title_str} | {r['mapping_note']} |"
        )

    md3.extend(
        [
            "",
            "---",
            "",
            "## 三、反向索引总表：附3（310个条款节点） $\\longrightarrow$ 行业通称（第XX项）、表1序号与版本优先级",
            "",
            "| 行业通称 | 附3条款号 | 检验项目名称 | 附3所列标准号（含继承） | 对应《表1》强检序号 | 条款及版本状态 | 判定模式与子条件数 |",
            "| :---: | :---: | :--- | :--- | :--- | :--- | :--- |",
        ]
    )

    for lid, info in fu3_dict.items():
        if info["status"] != "ACTIVE":
            status_badge = "⚪ 已废止/暂无"
        else:
            status_badge = info["version_note"]
        std_str = " / ".join(f"`{s}`" for s in info["cited_stds"]) if info["cited_stds"] else "—"
        t1_str = "、".join(f"`{s}`" for s in info["mapped_table1_seqs"]) if info["mapped_table1_seqs"] else "历史/专项子项"
        pred_cnt = len(info["predicates"])
        sw_tag = "（含软件版本豁免）" if info["software_version_exemption"] else ""
        md3.append(f"| **{info['industry_label']}** | `{lid}` | {info['title']} | {std_str} | {t1_str} | {status_badge} | {pred_cnt} 条谓词{sw_tag} |")

    out_path_3 = ED_DIR / "03_准入强检标准(表1)与同一型式判定(附3)双向映射总表.md"
    with open(out_path_3, "w", encoding="utf-8") as f:
        f.write("\n".join(md3) + "\n")

    # =========================================================================
    # 报告 04：附3汽车同一型式判定(285项)结构化规则与参数映射法典.md
    # =========================================================================
    active_clauses = [info for info in fu3_dict.values() if info["status"] == "ACTIVE"]
    abolished_clauses = [info for info in fu3_dict.values() if info["status"] == "ABOLISHED"]

    # 统计算子分布
    op_counts: dict[str, int] = {}
    sw_exempt_clauses = []
    veto_clauses = []
    tolerance_clauses = []
    for info in active_clauses:
        if info["software_version_exemption"]:
            sw_exempt_clauses.append(info["local_id"])
        for p in info["predicates"]:
            op = p["operator_label"]
            op_counts[op] = op_counts.get(op, 0) + 1
            if p["operator"] == "NO_SHITONG_VETO" and info["local_id"] not in veto_clauses:
                veto_clauses.append(info["local_id"])
            if p["operator"] == "TOLERANCE_BAND" and info["local_id"] not in tolerance_clauses:
                tolerance_clauses.append(info["local_id"])

    md4 = [
        "# 第二部分《附3：汽车及挂车同一型式判定技术条件》结构化规则与参数映射法典",
        "",
        "> **工程定位**：将《附3》全部 **310 个条款节点（285 项现行有效 + 25 项废止/暂无）** 拆解为可执行、可检索的**“原子判定谓词 + 算子分类 + 第一部分《表5/表6》申报参数绑定”**法典。  ",
        f"> **统计总览**：共提取 **{sum(op_counts.values())} 条原子判定谓词** | **含数值/百分比容差条款**：`{len(tolerance_clauses)}` 项 | **含软件版本变更豁免条款**：`{len(sw_exempt_clauses)}` 项 | **含明确“无视同”禁区条款**：`{len(veto_clauses)}` 项。",
        "",
        "---",
        "",
        "## 一、全局统计与特殊判定速查索引",
        "",
        "### 1.1 原子判定算子分布统计",
        "",
        "| 原子判定算子类型 | 谓词出现频次 | 工程判定含义 |",
        "| :--- | :---: | :--- |",
    ]
    for op_label, cnt in sorted(op_counts.items(), key=lambda x: -x[1]):
        md4.append(f"| **{op_label}** | `{cnt}` 条 | 基础车 $B$ 与申请车 $T$ 在对应表5/表6参数上的比对关系 |")

    md4.extend(
        [
            "",
            "### 1.2 允许“软件版本号变更（附说明/证明文件即视同）”的条款清单",
            "",
            f"在智能网联与新能源控制器频繁 OTA 迭代的背景下，以下 **{len(sw_exempt_clauses)} 个条款**明确规定：**在不影响相关控制策略/安全/性能的前提下，允许软件版本号不同或变更（企业提交说明或证明文件即可免做试验）**：",
            "",
            "- " + "、".join(f"`{x}`" for x in sw_exempt_clauses),
            "",
            "### 1.3 明确规定“无视同 / 不能视同”的红线禁区条款清单",
            "",
            f"以下 **{len(veto_clauses)} 个条款**包含一票否决红线（一旦触发必须实车重测）：",
            "",
            "- " + "、".join(f"`{to_industry_item_label(x)}`" for x in veto_clauses),
            "",
            "### 1.4 行业称呼规范与“新旧版本并存实验”默认最新版优先级总表（共 23 组）",
            "",
            "- **行业标准称呼法**：去掉《附3》第5章的 `5.` 前缀，直接称呼为 **`第XX项`**（如 `5.47` 统称 **第47项制动**、`5.29` 称 **第29项后下部防护**、`5.A3` 称 **第A3项前下部防护**）；同一大项下的子项用于区分 **①不同车型及适用标准**（如第47项下 `47.1` 为商用车 `GB 12676`、`47.3` 为乘用车 `GB 21670`）、**②不同子试验维度**（如第81项下 `81.1` 为ABS电磁兼容、`81.2/81.3` 为ABS性能）、或 **③同一标准的新旧版本**。",
            "- **新旧版本默认优先级原则**：当同一项实验在《附3》中同时保留旧版标准与新版标准子项时，**默认一律以最新版标准子项为准**（见下表）：",
            "",
            "| 统称实验大项 | 实验项目名称 | 🕰️ 旧版过渡子项（非默认） | 🌟 默认优先适用最新版子项 |",
            "| :---: | :--- | :--- | :--- |",
        ]
    )
    for old_lid, (new_lid, old_std, new_std) in LEGACY_TO_LATEST_SUBITEM_MAP.items():
        root_no = re.sub(r"^5\.", "", old_lid).split(".")[0]
        t_name = fu3_dict[new_lid]["title"] if new_lid in fu3_dict else ""
        md4.append(
            f"| **第{root_no}项** | {t_name} | `{re.sub(r'^5.', '', old_lid)}`（`{old_std}`） | **`{re.sub(r'^5.', '', new_lid)}`**（**`{new_std}`**） |"
        )

    md4.extend(
        [
            "",
            "---",
            "",
            "## 二、附3现行有效条款（285项）结构化判定规则与《表5/表6》参数映射全集",
            "",
        ]
    )

    for info in active_clauses:
        lid = info["local_id"]
        ind_label = info["industry_label"]
        title = info["title"]
        stds = " / ".join(f"`{s}`" for s in info["cited_stds"]) if info["cited_stds"] else "见父条款"
        t1s = "、".join(f"`{s}`" for s in info["mapped_table1_seqs"]) if info["mapped_table1_seqs"] else "专项/子项"
        params_str = "；".join(f"`{p}`" for p in info["bound_gonggao_params"])

        md4.append(f"### {ind_label} `{lid}` {title}")
        md4.append("")
        md4.append(f"- **依据标准**：{stds} ｜ **对应《表1》序号**：{t1s} ｜ **版本状态**：{info['version_note']}")
        md4.append(f"- **绑定《表5/表6》申报参数**：{params_str}")
        if info["software_version_exemption"]:
            md4.append("- **软件版本豁免策略**：✅ 允许软件版本号在提供不影响性能/控制策略说明文件的前提下变更")

        if info["predicates"]:
            md4.append("")
            md4.append("| 层级 | 原子判定算子 | 量化容差/阈值 | 视同判定条件原文（申请车 $T$ 对比基础车 $B$） |")
            md4.append("| :---: | :--- | :---: | :--- |")
            for p in info["predicates"]:
                lvl_str = "一级条件" if p["level"] == 1 else "↳ 二级子项"
                th_str = "、".join(f"`{t}`" for t in p["thresholds"]) if p["thresholds"] else "—"
                txt_safe = p["text"].replace("|", "\\|")
                md4.append(f"| {lvl_str} | **{p['operator_label']}** | {th_str} | {txt_safe} |")
        else:
            md4.append(f"- **判定规则**：{info['raw_text']}")

        if info["notes"]:
            for n in info["notes"]:
                md4.append(f"> **{n}**")
        md4.append("")

    md4.extend(
        [
            "---",
            "",
            "## 三、附3已废止或暂缺的条款索引（共 25 项）",
            "",
            "- " + "、".join(f"`{c['local_id']}`" for c in abolished_clauses),
            "",
        ]
    )

    out_path_4 = ED_DIR / "04_附3汽车同一型式判定(285项)结构化规则与参数映射法典.md"
    with open(out_path_4, "w", encoding="utf-8") as f:
        f.write("\n".join(md4) + "\n")

    print(f"[DONE] 成功生成双向映射总表: {out_path_3.name} ({len(t1_mapped_rows)} 行表1记录 <-> 310 条附3条款)")
    print(f"[DONE] 成功生成附3结构化规则与参数映射法典: {out_path_4.name} ({len(active_clauses)} 项有效条款, {sum(op_counts.values())} 条原子谓词)")


def main():
    with open(CLAUSES_JSON, "r", encoding="utf-8") as f:
        clauses = json.load(f)
    t1_rows = parse_table1(clauses)
    t5_list, t6_list = parse_gonggao_parameters(clauses)
    fu3_dict, t1_mapped_rows = build_fu3_structured_rules(clauses, t1_rows)
    write_markdown_reports(fu3_dict, t1_mapped_rows, t5_list, t6_list)


if __name__ == "__main__":
    main()
